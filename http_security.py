"""Session revocation, browser request protection and public settings contracts."""
import hashlib
import hmac
import ipaddress
import re
import secrets
import threading
import time
from flask import request, session, jsonify, g, current_app
from flask.sessions import SecureCookieSessionInterface
from scriptneko.services.browser_transport import (
    direct_local, has_private_authority, protected_transport,
)


class TransportSecureSessions(SecureCookieSessionInterface):
    """HTTPS cookies stay Secure when local loopback HTTP is also supported."""
    def get_cookie_secure(self, app):
        return bool(request.is_secure or super().get_cookie_secure(app))


# A cookie, CSRF token or password is not protected by a LAN address. A trusted
# TLS proxy may establish the scheme; arbitrary forwarding headers may not.
CREDENTIAL_ENDPOINTS = frozenset({
    'sessions_v1.login_page', 'sessions_v1.login', 'guest_entry_v1.unlock',
    'editor.guest_access_page',
    'self_account_v1.password', 'accounts_v1.create_account',
    'accounts_v1.change_password', 'installation_setup_v1.complete',
})


class TrustedProxyScheme:
    """Trust only the scheme from configured transport peers, never host or identity."""
    def __init__(self, app, networks):
        self.app = app
        self.networks = tuple(ipaddress.ip_network(n) for n in networks)

    def __call__(self, environ, start_response):
        try:
            peer = ipaddress.ip_address(environ.get('REMOTE_ADDR', ''))
        except ValueError:
            peer = None
        scheme = environ.get('HTTP_X_FORWARDED_PROTO')
        if peer and scheme in {'http', 'https'} and any(peer in network for network in self.networks):
            environ['wsgi.url_scheme'] = scheme
        return self.app(environ, start_response)


def session_stamp(user):
    return hashlib.sha256(user['password_hash'].encode()).hexdigest()


def refresh_identity(sessions):
    uid = session.get('user_id')
    if not uid:
        return None
    try:
        user = sessions.current(session)
    except Exception:
        return jsonify(success=False, error='Session unavailable'), 503
    if not user:
        # Request-local cleanup only. A delayed failure must not clear a newer cookie.
        token = session.get('csrf_token')
        session.clear()
        if token:
            session['csrf_token'] = token
        session.modified = False
        if request.endpoint in {'sessions_v1.login_page', 'sessions_v1.read', 'sessions_v1.login'}:
            return None
        return jsonify(success=False, error='Session expired; sign in again'), 401
    # Request-local authority comes from DB, not the cookie. Do not reissue an
    # old identity cookie from a delayed read after another tab logs in/out.
    modified = session.modified
    session['user_role'] = user['role']
    session['username'] = user['username']
    session.modified = modified
    g.auth_user = user


def csrf_token():
    if not session.get('csrf_token'):
        session['csrf_token'] = secrets.token_urlsafe(32)
    return session['csrf_token']


def direct_loopback():
    if current_app.config.get('SCRIPTNEKO_PROFILE') == 'team':
        return False
    return direct_local(peer=request.remote_addr, host=request.host_url, headers=request.headers)


def secure_capability_transport():
    """TLS or a direct loopback browser may exchange bearer capabilities."""
    return protected_transport(secure=request.is_secure, peer=request.remote_addr,
                               host=request.host_url, headers=request.headers)


def browser_has_private_authority(credentials):
    """Accounts and password/link grants require a protected browser transport."""
    return has_private_authority(credentials)


def install(app, *, sessions):
    app.session_interface = TransportSecureSessions()
    app.jinja_env.globals['csrf_token'] = csrf_token
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      SESSION_REFRESH_EACH_REQUEST=False)
    attempts = {}
    lock = threading.Lock()

    @app.before_request
    def identify_request():
        supplied = request.headers.get('X-Request-ID', '')
        g.request_id = supplied if re.fullmatch(r'[A-Za-z0-9_-]{8,64}', supplied) else secrets.token_hex(16)

    @app.before_request
    def protect_request():
        # Bound before any JSON/CSRF parser touches the stream.
        if request.endpoint == 'guest_entry_v1.unlock':
            request.max_content_length = 327680
        elif request.blueprint == 'guest_link_v1':
            request.max_content_length = 4096
        policy = getattr(current_app.view_functions.get(request.endpoint), '_access_policy', None)
        if policy == 'mcp-protocol':
            # OAuth/MCP use their own scoped bearer/PKCE authority. A browser
            # cookie must neither authenticate them nor trigger session cleanup.
            if not request.is_secure:
                return jsonify(error='HTTPS required for remote MCP'), 403
            return None
        device = policy == 'local-device'
        if ((request.endpoint in CREDENTIAL_ENDPOINTS
             or (not device and browser_has_private_authority(session)))
                and not secure_capability_transport()):
            return jsonify(success=False, code='secure_transport_required',
                           error='HTTPS or direct loopback required for credentials'), 403
        # Public application files are identical for everyone. Start their
        # read-only handler with no request-local identity rather than opening
        # a SQLite session for every script. Do not clear the browser cookie.
        if request.endpoint == 'static' and request.method in {'GET', 'HEAD'}:
            session.clear()
            session.modified = False
            return None
        result = None if device or request.endpoint == 'sessions_v1.logout' else refresh_identity(sessions)
        if result:
            return result
        if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            return None
        origin = request.headers.get('Origin')
        if request.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and origin != request.host_url.rstrip('/')):
            return jsonify(success=False, error='Cross-origin request rejected'), 403
        if device:
            return None  # Requires scoped device Authorization; never cookie authentication.
        expected = session.get('csrf_token', '')
        # JSON API credentials are in headers: never decode an untrusted body
        # before the cheap origin/session/CSRF checks. A missing server nonce
        # also cannot justify parsing a multipart body to look for its token.
        supplied = request.headers.get('X-CSRF-Token')
        form_csrf_allowed = (not request.path.startswith('/api/v1/')
                             or request.endpoint in {'sessions_v1.login', 'sessions_v1.logout', 'guest_entry_v1.unlock'})
        if expected and not supplied and not request.is_json and form_csrf_allowed:
            supplied = request.form.get('csrf_token', '')
        if not expected or not isinstance(supplied, str) or not supplied.isascii() or not hmac.compare_digest(expected, supplied):
            return jsonify(success=False, error='Invalid CSRF token; reload the page'), 403
        if request.endpoint in {'sessions_v1.login', 'guest_entry_v1.unlock', 'self_account_v1.password'}:
            key = (request.remote_addr, request.endpoint, session.get('user_id') if request.endpoint == 'self_account_v1.password' else None)
            now = time.monotonic()
            with lock:
                for old in list(attempts):
                    if now - attempts[old][0] > 60:
                        del attempts[old]
                started, count = attempts.get(key, (now, 0))
                if count >= 20 or len(attempts) >= 10000:
                    return jsonify(success=False, error='Too many authentication attempts; retry later'), 429
                attempts[key] = (started, count + 1)

    @app.after_request
    def response_headers(response):
        response.headers['X-Request-ID'] = getattr(g, 'request_id', secrets.token_hex(16))
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        # A separate CSP policy intersects any stricter policy supplied by a
        # trusted extension, without changing the application's script policy.
        response.headers.add('Content-Security-Policy', "frame-ancestors 'self'")
        response.headers['Referrer-Policy'] = 'no-referrer' if request.endpoint == 'editor.guest_access_page' else 'same-origin'
        if request.endpoint != 'static' and not request.path.startswith(('/appearance/assets/', '/plugins/assets/')):
            # Keep an explicit private scope for authenticated downloads while
            # enforcing the central no-store policy and stripping public/max-age.
            response.headers['Cache-Control'] = ('private,no-store' if response.cache_control.private else 'no-store')
        return response


def install_body_validation(app):
    """Install after the access-policy guard, before any resource adapter runs.

    Body-size callbacks still run first; this does not duplicate authentication
    or project policies. The composition root explicitly fixes the ordering.
    """
    @app.before_request
    def validate_body():
        if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'} or not request.is_json:
            return None
        view = current_app.view_functions.get(request.endpoint)
        if view is None:
            return None
        if (getattr(view, '_access_policy', None) in {'local-device', 'mcp-protocol'}
                or getattr(view, '_authorizes_before_body', False)):
            # These adapters authenticate a scoped bearer before reading JSON;
            # marked large-body adapters apply their current service authority
            # before parsing. A common callback must not preempt either policy.
            return None
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(success=False, error='Expected a JSON object'), 400
        if (request.endpoint == 'guest_access_v1.policy' and 'password' in body
                and not secure_capability_transport()):
            return jsonify(success=False, code='secure_transport_required',
                           error='HTTPS or direct loopback required for credentials'), 403
