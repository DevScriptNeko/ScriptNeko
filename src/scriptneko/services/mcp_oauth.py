"""Account/project OAuth consent and opaque tokens. No HTTP, SDK or SQL here.

Configuration changes and OAuth writes share the installation writer boundary:
read configuration only *inside* an established unit of work, never hold its
config lock while entering a write transaction. Publication checks the epoch
again. Every grant is one refresh family; token replay revokes it atomically.
"""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from .sessions import valid_session

SCOPE = 'scriptneko:read'
WRITE_SCOPE = 'scriptneko:write'
SUPPORTED_SCOPES = (SCOPE, WRITE_SCOPE)
MAX_PROJECTS = 100
REQUEST_TTL = 600
CODE_TTL = 120
ACCESS_TTL = 900
GRANT_TTL = 30 * 24 * 3600
CLIENT_CACHE_TTL = 3600
CAPABILITY = re.compile(r'^[A-Za-z0-9_-]{43}$')
VERIFIER = re.compile(r'^[A-Za-z0-9._~-]{43,128}$')
PROJECT_ID = re.compile(r'^[0-9a-f]{32}$')


class OAuthError(ValueError):
    def __init__(self, code, description='OAuth request rejected', *, status=400):
        super().__init__(description)
        self.code, self.description, self.status = code, description, status


@dataclass(frozen=True)
class Principal:
    user_id: int
    client_id: str
    grant_id: str
    project_ids: tuple[str, ...]
    expires_at: float
    resource: str
    scopes: tuple[str, ...] = (SCOPE,)


def parse_scopes(value, *, code='invalid_scope'):
    """Canonical, bounded OAuth scope set; every connection needs read."""
    if (not isinstance(value, str) or not 1 <= len(value) <= 100
            or value != value.strip() or any(character.isspace() and character != ' ' for character in value)):
        raise OAuthError(code, 'Unsupported MCP scope')
    scopes = value.split(' ')
    if (SCOPE not in scopes or len(set(scopes)) != len(scopes)
            or any(scope not in SUPPORTED_SCOPES for scope in scopes)):
        raise OAuthError(code, 'MCP requires read, optionally with explicit write access')
    return tuple(scope for scope in SUPPORTED_SCOPES if scope in scopes)


def digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()


def account_stamp(user):
    return hashlib.sha256(user['password_hash'].encode()).hexdigest()


def bounded_text(value, maximum, *, nonempty=True):
    if not isinstance(value, str) or len(value) > maximum or (nonempty and not value):
        raise OAuthError('invalid_request', 'Invalid OAuth parameter')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise OAuthError('invalid_request', 'Invalid Unicode') from None
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise OAuthError('invalid_request', 'Invalid OAuth parameter')
    return value


def canonical_origin(value):
    bounded_text(value, 2048)
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path not in {'', '/'} or parsed.query or parsed.fragment
                or '\\' in value or parsed.hostname != parsed.hostname.lower()):
            raise ValueError()
        port = parsed.port
        host = parsed.hostname.encode('idna').decode('ascii').lower()
        if ':' in host:
            host = '[' + host + ']'
        canonical = 'https://' + host + (':' + str(port) if port and port != 443 else '')
        if value.rstrip('/') != canonical:
            raise ValueError()
        return canonical
    except (ValueError, UnicodeError):
        raise OAuthError('temporarily_unavailable', 'MCP public HTTPS origin is not configured', status=503) from None


class McpOAuthService:
    def __init__(self, work_factory, settings_getter, client_metadata_fetcher=None, clock=time.time):
        self.work, self.settings_getter = work_factory, settings_getter
        self.client_metadata_fetcher, self.clock = client_metadata_fetcher, clock

    def configuration(self):
        config = self.settings_getter()
        if not isinstance(config, dict) or config.get('enabled') is not True:
            raise OAuthError('temporarily_unavailable', 'MCP is disabled', status=503)
        origin = canonical_origin(config.get('public_url'))
        epoch = bounded_text(config.get('epoch'), 256)
        return {**config, 'issuer': origin, 'resource': origin + '/mcp', 'epoch': epoch}

    def _same_config(self, previous):
        current = self.configuration()
        if (current['epoch'], current['issuer']) != (previous['epoch'], previous['issuer']):
            raise OAuthError('invalid_grant', 'MCP configuration changed; authorize again')

    def metadata(self, protected=False):
        config = self.configuration()
        issuer = config['issuer']
        if protected:
            return dict(resource=config['resource'], authorization_servers=[issuer],
                        scopes_supported=list(SUPPORTED_SCOPES), bearer_methods_supported=['header'], resource_name='ScriptNeko')
        return dict(issuer=issuer, authorization_endpoint=issuer + '/oauth/authorize',
                    token_endpoint=issuer + '/oauth/token', revocation_endpoint=issuer + '/oauth/revoke',
                    response_types_supported=['code'], response_modes_supported=['query'],
                    grant_types_supported=['authorization_code', 'refresh_token'],
                    token_endpoint_auth_methods_supported=['none'], revocation_endpoint_auth_methods_supported=['none'],
                    scopes_supported=list(SUPPORTED_SCOPES), code_challenge_methods_supported=['S256'],
                    client_id_metadata_document_supported=self.client_metadata_fetcher is not None,
                    authorization_response_iss_parameter_supported=True)

    @staticmethod
    def _active_user(work, user_id, stamp=None):
        user = work.credentials.get(user_id) if type(user_id) is int and 0 < user_id < 2**63 else None
        if (not user or not user['is_active'] or user['role'] not in {'admin', 'translator'}
                or (stamp is not None and (not isinstance(stamp, str) or not stamp.isascii()
                                          or not hmac.compare_digest(stamp, account_stamp(user))))):
            raise OAuthError('invalid_grant', 'Account authorization expired')
        return user

    def _browser(self, work, credentials):
        if not isinstance(credentials.get('auth_stamp'), str) or not credentials['auth_stamp'].isascii():
            raise OAuthError('access_denied', 'Sign in again', status=401)
        user = self._active_user(work, credentials.get('user_id'), credentials.get('auth_stamp'))
        token = credentials.get('auth_session')
        if (not isinstance(token, str) or not CAPABILITY.fullmatch(token)
                or not valid_session(work.sessions.get(digest(token)), user['id'], credentials.get('auth_stamp'), self.clock())):
            raise OAuthError('access_denied', 'Sign in again', status=401)
        return user, digest(token)

    @staticmethod
    def _can_read(work, user, project_id):
        project = work.projects.get(project_id)
        return bool(project and (user['role'] == 'admin' or work.projects.has_access(user['id'], project_id)))

    def _client(self, client_id, config):
        bounded_text(client_id, 2048)
        allowed = config.get('allowed_client_metadata_urls', [])
        if client_id not in allowed:
            raise OAuthError('invalid_client', 'Client is not approved')
        with self.work() as work:
            cached = work.oauth.client(client_id)
        if cached and cached[1] + CLIENT_CACHE_TTL > self.clock():
            return self._validate_client(client_id, cached[0], config)
        if self.client_metadata_fetcher is None:
            raise OAuthError('temporarily_unavailable', 'Client metadata resolver is unavailable', status=503)
        try:
            metadata = self.client_metadata_fetcher(client_id)
        except Exception:
            raise OAuthError('temporarily_unavailable', 'Client metadata could not be verified', status=503) from None
        client = self._validate_client(client_id, metadata, config)
        with self.work(write=True) as work:
            self._same_config(config)
            work.oauth.cache_client(client_id, client, self.clock())
            work.commit()
        return client

    @staticmethod
    def _validate_client(client_id, data, config):
        if not isinstance(data, dict) or data.get('client_id') != client_id:
            raise OAuthError('invalid_client', 'Invalid client metadata')
        redirects = data.get('redirect_uris')
        if (not isinstance(redirects, list) or not 1 <= len(redirects) <= 20
                or any(not isinstance(uri, str) or len(uri) > 2048 for uri in redirects)):
            raise OAuthError('invalid_client', 'Invalid client redirects')
        methods = data.get('token_endpoint_auth_methods_supported')
        if methods is None:
            methods = [data.get('token_endpoint_auth_method', 'none')]
        if not isinstance(methods, list) or 'none' not in methods:
            raise OAuthError('invalid_client', 'PKCE public client is required')
        grants = data.get('grant_types', ['authorization_code'])
        responses = data.get('response_types', ['code'])
        if (not isinstance(grants, list) or any(not isinstance(item, str) for item in grants) or 'authorization_code' not in grants
                or set(grants) - {'authorization_code', 'refresh_token'}
                or not isinstance(responses, list) or any(not isinstance(item, str) for item in responses) or set(responses) != {'code'}):
            raise OAuthError('invalid_client', 'Unsupported client grants')
        name = bounded_text(data.get('client_name', 'ChatGPT'), 200)
        return {'client_id': client_id, 'client_name': name, 'redirect_uris': redirects,
                'token_endpoint_auth_method': 'none', 'grant_types': grants, 'response_types': responses}

    def validate_authorization(self, parameters):
        allowed = {'response_type', 'client_id', 'redirect_uri', 'resource', 'scope', 'state',
                   'code_challenge', 'code_challenge_method'}
        if (not isinstance(parameters, dict) or set(parameters) - allowed
                or not (allowed - {'state', 'scope'}) <= set(parameters)):
            raise OAuthError('invalid_request', 'Unsupported authorization parameters')
        config = self.configuration()
        client = self._client(parameters.get('client_id'), config)
        redirect_uri = bounded_text(parameters.get('redirect_uri'), 2048)
        if (redirect_uri not in client['redirect_uris']
                or redirect_uri not in config.get('allowed_redirect_uris', [])):
            raise OAuthError('invalid_request', 'Redirect URI is not approved')
        # No authorization error redirects before exact client/redirect approval.
        if parameters.get('response_type') != 'code':
            raise OAuthError('unsupported_response_type', 'Only authorization code is supported')
        if parameters.get('resource') != config['resource']:
            raise OAuthError('invalid_target', 'Resource must match this MCP server')
        scopes = parse_scopes(parameters.get('scope', SCOPE))
        challenge = parameters.get('code_challenge')
        if parameters.get('code_challenge_method') != 'S256' or not isinstance(challenge, str) or not CAPABILITY.fullmatch(challenge):
            raise OAuthError('invalid_request', 'S256 PKCE challenge is required')
        state = bounded_text(parameters.get('state', ''), 2048, nonempty=False)
        return dict(parameters, scope=' '.join(scopes), state=state, issuer=config['issuer'], epoch=config['epoch'], client_name=client['client_name'])

    def prepare_consent(self, parameters, credentials):
        approved = self.validate_authorization(parameters)
        with self.work(write=True) as work:
            config = self.configuration()
            result = self._prepare(work, approved, credentials, config)
            self._same_config(config)
            work.commit()
        return result

    def _prepare(self, work, approved, credentials, config):
        if approved['epoch'] != config['epoch'] or approved['issuer'] != config['issuer']:
            raise OAuthError('invalid_grant', 'MCP configuration changed')
        if (approved['client_id'] not in config.get('allowed_client_metadata_urls', [])
                or approved['redirect_uri'] not in config.get('allowed_redirect_uris', [])):
            raise OAuthError('invalid_grant', 'Client policy changed')
        user, session_hash = self._browser(work, credentials)
        projects, total = work.oauth.available_projects(user, 50, 0, '')
        work.oauth.prune(self.clock(), config['epoch'])
        counts = work.oauth.counts(user['id'], self.clock())
        if counts['requests'] >= 2000 or counts['user_requests'] >= 20:
            raise OAuthError('temporarily_unavailable', 'Too many pending authorizations; try again later', status=429)
        raw = secrets.token_urlsafe(32)
        work.oauth.create_request((digest(raw), approved['client_id'], approved['client_name'], approved['redirect_uri'],
            approved['resource'], approved['issuer'], approved['epoch'], approved['state'], approved['code_challenge'],
            user['id'], account_stamp(user), session_hash, self.clock() + REQUEST_TTL, approved['scope']))
        return dict(request_id=raw, client_name=approved['client_name'], projects=projects, scope=approved['scope'],
                    requested_write=WRITE_SCOPE in parse_scopes(approved['scope']),
                    projects_total=total, username=user['username'])

    def defer_authorization(self, parameters):
        """Short login continuation preserves bounded long state/redirect URLs.

        This is no account authority or consent: it stores only already-approved
        public-client parameters. A current browser must prepare fresh consent.
        """
        approved = self.validate_authorization(parameters)
        raw = secrets.token_urlsafe(32)
        with self.work(write=True) as work:
            config = self.configuration()
            if approved['epoch'] != config['epoch'] or approved['issuer'] != config['issuer']:
                raise OAuthError('invalid_grant', 'MCP configuration changed')
            work.oauth.prune(self.clock(), config['epoch'])
            if work.oauth.login_request_count(self.clock()) >= 2000:
                raise OAuthError('temporarily_unavailable', 'Too many pending login requests', status=429)
            work.oauth.create_login_request(digest(raw), approved, config['epoch'], self.clock() + REQUEST_TTL)
            self._same_config(config)
            work.commit()
        return '/oauth/authorize?' + urlencode({'request_id': raw})

    def resume_consent(self, request_id, credentials):
        if not isinstance(request_id, str) or not CAPABILITY.fullmatch(request_id):
            raise OAuthError('invalid_request', 'Invalid login continuation')
        with self.work(write=True) as work:
            config = self.configuration()
            self._browser(work, credentials)  # A continuation cannot create authority.
            record = work.oauth.login_request(digest(request_id))
            if (not record or record['consumed'] or record['expires_at'] <= self.clock()
                    or record['epoch'] != config['epoch']):
                raise OAuthError('invalid_request', 'Login continuation expired or already used')
            result = self._prepare(work, record['parameters'], credentials, config)
            if not work.oauth.consume_login_request(record['request_hash']):
                raise OAuthError('invalid_request', 'Login continuation already used')
            self._same_config(config)
            work.commit()
        return result

    def consent_projects(self, request_id, credentials, *, offset=0, query=''):
        if (not isinstance(request_id, str) or not CAPABILITY.fullmatch(request_id)
                or type(offset) is not int or not 0 <= offset <= 2147483647):
            raise OAuthError('invalid_request', 'Invalid consent pagination')
        bounded_text(query, 200, nonempty=False)
        with self.work() as work:
            config = self.configuration()
            user, session_hash = self._browser(work, credentials)
            record = work.oauth.request(digest(request_id))
            if (not record or record['consumed'] or record['expires_at'] <= self.clock()
                    or record['epoch'] != config['epoch'] or record['user_id'] != user['id']
                    or record['stamp'] != account_stamp(user) or record['session_hash'] != session_hash):
                raise OAuthError('invalid_request', 'Consent expired; restart authorization')
            projects, total = work.oauth.available_projects(user, 50, offset, query)
            self._same_config(config)
            return dict(items=projects, total=total, offset=offset, limit=50)

    @staticmethod
    def _redirect(record, **values):
        uri = urlsplit(record['redirect_uri'])
        values = {'iss': record['issuer'], **values}
        if record['state']:
            values['state'] = record['state']
        query = parse_qsl(uri.query, keep_blank_values=True) + list(values.items())
        return urlunsplit((uri.scheme, uri.netloc, uri.path, urlencode(query), uri.fragment))

    def consent(self, request_id, project_ids, credentials, *, approve=True, allow_write=False):
        if not isinstance(request_id, str) or not CAPABILITY.fullmatch(request_id):
            raise OAuthError('invalid_request', 'Invalid consent request')
        if (type(approve) is not bool or type(allow_write) is not bool
                or not isinstance(project_ids, list) or len(project_ids) > MAX_PROJECTS
                or any(not isinstance(project_id, str) or not PROJECT_ID.fullmatch(project_id) for project_id in project_ids)
                or len(set(project_ids)) != len(project_ids)):
            raise OAuthError('invalid_request', 'Select at most 100 distinct projects')
        raw_code = secrets.token_urlsafe(32)
        grant_id = secrets.token_hex(16)
        with self.work(write=True) as work:
            config = self.configuration()
            user, session_hash = self._browser(work, credentials)
            record = work.oauth.request(digest(request_id))
            if (not record or record['consumed'] or record['expires_at'] <= self.clock()
                    or record['epoch'] != config['epoch'] or record['issuer'] != config['issuer']
                    or record['user_id'] != user['id'] or record['stamp'] != account_stamp(user)
                    or not hmac.compare_digest(record['session_hash'], session_hash)):
                raise OAuthError('invalid_request', 'Consent expired; restart authorization')
            requested_scopes = parse_scopes(record['scope'], code='invalid_grant')
            if allow_write and WRITE_SCOPE not in requested_scopes:
                raise OAuthError('invalid_scope', 'Write access was not requested by this client')
            consented_scopes = SUPPORTED_SCOPES if allow_write else (SCOPE,)
            if approve and (not project_ids or any(not self._can_read(work, user, pid) for pid in project_ids)):
                raise OAuthError('access_denied', 'Select projects you can currently access', status=403)
            if not work.oauth.consume_request(record['request_hash']):
                raise OAuthError('invalid_request', 'Consent already used')
            if approve:
                now = self.clock()
                counts = work.oauth.counts(user['id'], now)
                if counts['grants'] >= 5000 or counts['user_grants'] >= 100:
                    raise OAuthError('temporarily_unavailable', 'Connection capacity reached; revoke unused connections', status=429)
                work.oauth.create_grant((grant_id, user['id'], record['client_id'], record['client_name'],
                    record['issuer'], record['resource'], record['epoch'], record['stamp'], now, now + GRANT_TTL,
                    ' '.join(consented_scopes)), sorted(project_ids))
                work.oauth.create_code(digest(raw_code), grant_id, record['redirect_uri'], record['challenge'], now + CODE_TTL)
                result = self._redirect(record, code=raw_code)
            else:
                result = self._redirect(record, error='access_denied', error_description='The user declined access')
            self._same_config(config)
            work.commit()
        return result

    def _grant(self, work, grant_id, config):
        grant = work.oauth.grant(grant_id)
        if (not grant or grant['revoked'] or grant['expires_at'] <= self.clock()
                or grant['epoch'] != config['epoch'] or grant['issuer'] != config['issuer']
                or grant['resource'] != config['resource']
                or grant['client_id'] not in config.get('allowed_client_metadata_urls', [])):
            raise OAuthError('invalid_grant', 'Authorization expired')
        user = self._active_user(work, grant['user_id'], grant['stamp'])
        parse_scopes(grant['scope'], code='invalid_grant')
        projects = tuple(pid for pid in work.oauth.projects(grant_id) if self._can_read(work, user, pid))
        if not projects:
            raise OAuthError('invalid_grant', 'No authorized projects remain')
        return grant, projects

    def _issue(self, work, grant, scopes=None):
        granted = parse_scopes(grant['scope'], code='invalid_grant')
        scopes = granted if scopes is None else scopes
        if not set(scopes) <= set(granted):
            raise OAuthError('invalid_scope', 'Scope cannot be expanded')
        serialized_scope = ' '.join(scopes)
        work.oauth.prune_access(self.clock())
        total, local = work.oauth.token_counts(grant['id'])
        if total > 250000 - 2 or local > 10000 - 2:
            raise OAuthError('temporarily_unavailable', 'Token capacity reached; authorize a new connection', status=429)
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expires = min(self.clock() + ACCESS_TTL, grant['expires_at'])
        work.oauth.create_token(digest(access), grant['id'], 'access', expires, serialized_scope)
        work.oauth.create_token(digest(refresh), grant['id'], 'refresh', grant['expires_at'], serialized_scope)
        return dict(access_token=access, refresh_token=refresh, token_type='Bearer',
                    expires_in=max(0, int(expires - self.clock())), scope=serialized_scope)

    def exchange_code(self, code, client_id, redirect_uri, resource, code_verifier):
        if (not isinstance(code, str) or not CAPABILITY.fullmatch(code)
                or not isinstance(code_verifier, str) or not VERIFIER.fullmatch(code_verifier)):
            raise OAuthError('invalid_grant', 'Invalid authorization code or PKCE verifier')
        challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode('ascii')).digest()).decode('ascii').rstrip('=')
        with self.work(write=True) as work:
            config = self.configuration()
            record = work.oauth.code(digest(code))
            if not record or record['consumed'] or record['expires_at'] <= self.clock():
                raise OAuthError('invalid_grant', 'Authorization code expired or already used')
            grant, _ = self._grant(work, record['grant_id'], config)
            if (client_id != grant['client_id'] or redirect_uri != record['redirect_uri']
                    or resource != grant['resource'] or not hmac.compare_digest(challenge, record['challenge'])
                    or redirect_uri not in config.get('allowed_redirect_uris', [])):
                raise OAuthError('invalid_grant', 'Authorization code binding does not match')
            if not work.oauth.consume_code(record['code_hash']):
                raise OAuthError('invalid_grant', 'Authorization code already used')
            result = self._issue(work, grant)
            self._same_config(config)
            work.commit()
        return result

    def refresh(self, token, client_id, resource, scope=None):
        if not isinstance(token, str) or not CAPABILITY.fullmatch(token):
            raise OAuthError('invalid_grant', 'Invalid refresh token')
        requested_scopes = None if scope is None else parse_scopes(scope)
        replay = False
        with self.work(write=True) as work:
            config = self.configuration()
            record = work.oauth.token(digest(token))
            if not record or record['kind'] != 'refresh':
                raise OAuthError('invalid_grant', 'Invalid refresh token')
            grant, _ = self._grant(work, record['grant_id'], config)
            if client_id != grant['client_id'] or resource != grant['resource']:
                raise OAuthError('invalid_grant', 'Refresh token binding does not match')
            previous_scopes = parse_scopes(record['scope'], code='invalid_grant')
            current_scopes = previous_scopes if requested_scopes is None else requested_scopes
            if (not set(current_scopes) <= set(previous_scopes)
                    or not set(current_scopes) <= set(parse_scopes(grant['scope'], code='invalid_grant'))):
                raise OAuthError('invalid_scope', 'Scope cannot be expanded')
            if record['consumed']:
                work.oauth.revoke(grant['id'])
                self._same_config(config)
                work.commit()  # Persist revocation BEFORE reporting replay.
                replay = True
            else:
                if record['expires_at'] <= self.clock() or not work.oauth.consume_refresh(record['token_hash']):
                    raise OAuthError('invalid_grant', 'Refresh token expired or already used')
                result = self._issue(work, grant, current_scopes)
                self._same_config(config)
                work.commit()
        if replay:
            raise OAuthError('invalid_grant', 'Refresh token replay revoked this authorization')
        return result

    def verify_token(self, raw):
        if not isinstance(raw, str) or not CAPABILITY.fullmatch(raw):
            return None
        try:
            with self.work() as work:
                config = self.configuration()
                record = work.oauth.token(digest(raw))
                if not record or record['kind'] != 'access' or record['expires_at'] <= self.clock():
                    return None
                grant, projects = self._grant(work, record['grant_id'], config)
                scopes = parse_scopes(record['scope'], code='invalid_grant')
                if not set(scopes) <= set(parse_scopes(grant['scope'], code='invalid_grant')):
                    return None
                self._same_config(config)
                return Principal(grant['user_id'], grant['client_id'], grant['id'], projects, record['expires_at'], grant['resource'], scopes)
        except OAuthError:
            return None

    def revalidate(self, principal):
        if not isinstance(principal, Principal) or principal.expires_at <= self.clock():
            return None
        try:
            with self.work() as work:
                config = self.configuration()
                principal = self._validate_principal(work, principal, config)
                self._same_config(config)
                return principal
        except OAuthError:
            return None

    def _validate_principal(self, work, principal, config):
        if not isinstance(principal, Principal) or principal.expires_at <= self.clock():
            raise OAuthError('invalid_grant', 'Access token expired', status=401)
        grant, projects = self._grant(work, principal.grant_id, config)
        if (grant['user_id'], grant['client_id'], grant['resource']) != (principal.user_id, principal.client_id, principal.resource):
            raise OAuthError('invalid_grant', 'Access token binding changed', status=401)
        scopes = parse_scopes(' '.join(principal.scopes), code='invalid_grant')
        if not set(scopes) <= set(parse_scopes(grant['scope'], code='invalid_grant')):
            raise OAuthError('invalid_grant', 'Access token scope changed', status=401)
        projects = tuple(project for project in projects if project in principal.project_ids)
        if not projects:
            raise OAuthError('invalid_grant', 'No authorized projects remain', status=401)
        return Principal(grant['user_id'], grant['client_id'], grant['id'], projects,
                         principal.expires_at, grant['resource'], scopes)

    def authorize_in_work(self, work, principal, project_id, required_scope=WRITE_SCOPE):
        """Recheck authority in the caller's canonical mutation transaction.

        The adapter attaches OAuth, account and project repositories to the same
        writer work. Call at entry and immediately before commit. This method
        never opens another transaction and never commits the caller's work.
        """
        if getattr(work, 'write', False) is not True:
            raise RuntimeError('MCP mutation authorization requires an active writer work')
        if required_scope not in SUPPORTED_SCOPES:
            raise RuntimeError('Unsupported internal MCP authorization scope')
        config = self.configuration()
        validated = self._validate_principal(work, principal, config)
        if required_scope not in validated.scopes:
            raise OAuthError('access_denied', 'This connection has no permission to edit', status=403)
        if project_id not in validated.project_ids:
            raise OAuthError('access_denied', 'Project is outside this connection', status=403)
        self._same_config(config)
        return validated

    def revoke_token(self, token, client_id):
        bounded_text(client_id, 2048)
        if not isinstance(token, str) or not CAPABILITY.fullmatch(token):
            return  # RFC 7009 does not disclose unknown or already revoked tokens.
        with self.work(write=True) as work:
            config = self.configuration()
            record = work.oauth.token(digest(token))
            grant = work.oauth.grant(record['grant_id']) if record else None
            if grant and grant['client_id'] == client_id:
                work.oauth.revoke(grant['id'])
            self._same_config(config)
            work.commit()

    def connections(self, credentials):
        with self.work() as work:
            user, _ = self._browser(work, credentials)
            try:
                config = self.configuration()
            except OAuthError:
                return {'items': []}
            rows = work.oauth.connections(user['id'], self.clock())
            items = []
            for row in rows:
                try:
                    grant, projects = self._grant(work, row['id'], config)
                except OAuthError:
                    continue
                items.append({key: grant[key] for key in ('id', 'client_id', 'client_name', 'created_at', 'expires_at')}
                             | {'project_ids': list(projects), 'scopes': list(parse_scopes(grant['scope'], code='invalid_grant'))})
            self._same_config(config)
            return {'items': items}

    def revoke_connection(self, grant_id, credentials):
        if not isinstance(grant_id, str) or not PROJECT_ID.fullmatch(grant_id):
            raise OAuthError('invalid_request', 'Invalid connection ID')
        with self.work(write=True) as work:
            user, _ = self._browser(work, credentials)
            grant = work.oauth.grant(grant_id)
            if not grant or grant['user_id'] != user['id']:
                raise OAuthError('not_found', 'Connection not found', status=404)
            work.oauth.revoke(grant_id)
            work.commit()
        return {'success': True}
