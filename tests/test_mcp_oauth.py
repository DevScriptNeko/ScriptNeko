"""Synthetic OAuth grants and browser flows; never contacts external services."""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import closing
from urllib.parse import parse_qs, urlencode, urlsplit
from unittest.mock import Mock, patch
from werkzeug.datastructures import MultiDict
import test_plugin_app as fixture
from scriptneko.services.mcp_oauth import OAuthError, Principal, digest, account_stamp, ACCESS_TTL, CODE_TTL, SCOPE, WRITE_SCOPE
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate

CLIENT = 'https://chatgpt.com/oauth/client.json'
REDIRECT = 'https://chatgpt.com/connector_platform_oauth_redirect'
ORIGIN = 'https://mcp.example.test'
CLIENT_DOCUMENT = dict(client_id=CLIENT, client_name='ChatGPT', redirect_uris=[REDIRECT],
    token_endpoint_auth_method='private_key_jwt', token_endpoint_auth_methods_supported=['none', 'private_key_jwt'],
    grant_types=['authorization_code', 'refresh_token'], response_types=['code'])


class McpOAuthTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.oauth = self.runtime.mcp_oauth
        self.config = dict(enabled=True, public_url=ORIGIN, epoch='fixture-epoch',
                           allowed_redirect_uris=[REDIRECT], allowed_client_metadata_urls=[CLIENT])
        self.oauth.settings_getter = lambda: dict(self.config)
        self.fetcher = Mock(return_value=dict(CLIENT_DOCUMENT))
        self.oauth.client_metadata_fetcher = self.fetcher
        self.now = [time.time()]
        self.oauth.clock = lambda: self.now[0]
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        with self.client.session_transaction() as browser:
            self.browser = dict(browser)
        self.project = fixture.project_id()
        self.verifier = 'a' * 43
        self.parameters = dict(response_type='code', client_id=CLIENT, redirect_uri=REDIRECT,
            resource=ORIGIN + '/mcp', scope='scriptneko:read', state='client-state',
            code_challenge=base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip('='),
            code_challenge_method='S256')

    def request_code(self, browser=None, projects=None, *, allow_write=False):
        browser = self.browser if browser is None else browser
        prepared = self.oauth.prepare_consent(self.parameters, browser)
        location = self.oauth.consent(prepared['request_id'], [self.project] if projects is None else projects,
                                      browser, allow_write=allow_write)
        values = parse_qs(urlsplit(location).query)
        self.assertEqual(values['iss'], [ORIGIN])
        self.assertEqual(values['state'], ['client-state'])
        return values['code'][0]

    def exchange(self, code, **changes):
        values = dict(code=code, client_id=CLIENT, redirect_uri=REDIRECT, resource=ORIGIN + '/mcp', code_verifier=self.verifier)
        return self.oauth.exchange_code(**(values | changes))

    def pair(self):
        return self.exchange(self.request_code())

    def test_complete_flow_hash_only_and_cimd_cache(self):
        pair = self.pair()
        principal = self.oauth.verify_token(pair['access_token'])
        self.assertIsInstance(principal, Principal)
        self.assertEqual(principal.project_ids, (self.project,))
        self.assertEqual(principal.user_id, 1)
        self.assertIsNone(self.oauth.verify_token(pair['refresh_token']))
        self.assertEqual(self.oauth.revalidate(principal), principal)
        self.oauth.prepare_consent(self.parameters, self.browser)
        self.assertEqual(self.fetcher.call_count, 1)
        with self.oauth.work() as work:
            dumped = '\n'.join(work.connection.iterdump())
            for raw in pair.values():
                if isinstance(raw, str) and len(raw) == 43:
                    self.assertNotIn(raw, dumped)
            self.assertIn(digest(pair['access_token']), dumped)
            self.assertEqual(work.connection.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_write_requires_explicit_requested_scope_and_separate_consent(self):
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        self.assertFalse(prepared['requested_write'])
        with self.assertRaises(OAuthError):
            self.oauth.consent(prepared['request_id'], [self.project], self.browser, allow_write=True)
        self.parameters['scope'] = f'{WRITE_SCOPE} {SCOPE}'
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        self.assertTrue(prepared['requested_write'])
        self.assertEqual(prepared['scope'], f'{SCOPE} {WRITE_SCOPE}')
        read = self.exchange(self.request_code())
        self.assertEqual(read['scope'], SCOPE)
        readonly_principal = self.oauth.verify_token(read['access_token'])
        self.assertEqual(readonly_principal.scopes, (SCOPE,))
        write = self.exchange(self.request_code(allow_write=True))
        principal = self.oauth.verify_token(write['access_token'])
        self.assertEqual(principal.scopes, (SCOPE, WRITE_SCOPE))
        self.assertEqual(self.oauth.revalidate(principal).scopes, (SCOPE, WRITE_SCOPE))
        connections = self.oauth.connections(self.browser)['items']
        by_grant = {connection['id']: connection for connection in connections}
        self.assertEqual(set(by_grant), {readonly_principal.grant_id, principal.grant_id})
        self.assertEqual(by_grant[readonly_principal.grant_id]['created_at'], by_grant[principal.grant_id]['created_at'])
        self.assertEqual(by_grant[principal.grant_id]['scopes'], [SCOPE, WRITE_SCOPE])
        self.assertTrue(all(connection['scopes'] == [SCOPE] for connection in connections
                            if connection['id'] != principal.grant_id))
        with self.oauth.work() as work:
            self.assertEqual(work.oauth.grant(principal.grant_id)['scope'], f'{SCOPE} {WRITE_SCOPE}')

    def test_refresh_scope_narrowing_is_durable_and_cannot_be_elevated(self):
        read = self.pair()
        with self.assertRaises(OAuthError):
            self.oauth.refresh(read['refresh_token'], CLIENT, ORIGIN + '/mcp', f'{SCOPE} {WRITE_SCOPE}')
        self.assertIsNotNone(self.oauth.verify_token(read['access_token']))
        self.parameters['scope'] = f'{SCOPE} {WRITE_SCOPE}'
        write = self.exchange(self.request_code(allow_write=True))
        read = self.oauth.refresh(write['refresh_token'], CLIENT, ORIGIN + '/mcp', SCOPE)
        principal = self.oauth.verify_token(read['access_token'])
        self.assertEqual(principal.scopes, (SCOPE,))
        self.assertEqual(self.oauth.revalidate(principal).scopes, (SCOPE,))
        with self.oauth.work() as work:
            self.assertEqual(work.oauth.token(digest(read['access_token']))['scope'], SCOPE)
            self.assertEqual(work.oauth.token(digest(read['refresh_token']))['scope'], SCOPE)
        with self.assertRaises(OAuthError):
            self.oauth.refresh(read['refresh_token'], CLIENT, ORIGIN + '/mcp', f'{SCOPE} {WRITE_SCOPE}')
        replacement = self.oauth.refresh(read['refresh_token'], CLIENT, ORIGIN + '/mcp')
        self.assertEqual(replacement['scope'], SCOPE)
        self.assertEqual(self.oauth.verify_token(replacement['access_token']).scopes, (SCOPE,))

    def test_scope_parser_rejects_unknown_duplicate_and_write_only_scopes(self):
        for scope in (WRITE_SCOPE, 'write', '', f'{SCOPE} {SCOPE}', f'{SCOPE}  {WRITE_SCOPE}',
                      f' {SCOPE}', f'{SCOPE}\t{WRITE_SCOPE}', f'{SCOPE} admin', None, ['scriptneko:read']):
            with self.subTest(scope=scope), self.assertRaises(OAuthError):
                self.oauth.validate_authorization(self.parameters | {'scope': scope})
        self.assertEqual(self.oauth.metadata()['scopes_supported'], [SCOPE, WRITE_SCOPE])
        self.assertEqual(self.oauth.metadata(protected=True)['scopes_supported'], [SCOPE, WRITE_SCOPE])

    def test_writer_authorization_uses_callers_transaction_and_rolls_back_revocation(self):
        readonly = self.oauth.verify_token(self.pair()['access_token'])
        with self.oauth.work(write=True) as work, self.assertRaises(OAuthError) as error:
            self.oauth.authorize_in_work(work, readonly, self.project)
        self.assertEqual(error.exception.status, 403)
        self.parameters['scope'] = f'{SCOPE} {WRITE_SCOPE}'
        principal = self.oauth.verify_token(self.exchange(self.request_code(allow_write=True))['access_token'])
        with self.oauth.work() as work, self.assertRaises(RuntimeError):
            self.oauth.authorize_in_work(work, principal, self.project)
        original_factory = self.oauth.work
        with patch.object(self.oauth, 'work', side_effect=AssertionError('No nested transaction')):
            with original_factory(write=True) as work:
                current = self.oauth.authorize_in_work(work, principal, self.project)
                self.assertEqual(current, principal)
                work.projects.patch(self.project, {'name': 'Canonical mutation'})
                self.oauth.authorize_in_work(work, principal, self.project)
                work.commit()
            with original_factory(write=True) as work, self.assertRaises(OAuthError):
                self.oauth.authorize_in_work(work, principal, self.project)
                work.projects.patch(self.project, {'name': 'Must roll back'})
                work.oauth.revoke(principal.grant_id)
                self.oauth.authorize_in_work(work, principal, self.project)
        with original_factory() as work:
            self.assertEqual(work.projects.get(self.project).metadata['name'], 'Canonical mutation')
            self.assertEqual(work.oauth.grant(principal.grant_id)['revoked'], 0)

    def test_writer_authorization_rechecks_project_account_and_configuration(self):
        self.parameters['scope'] = f'{SCOPE} {WRITE_SCOPE}'
        principal = self.oauth.verify_token(self.exchange(self.request_code(allow_write=True))['access_token'])
        with self.oauth.work(write=True) as work, self.assertRaises(OAuthError):
            self.oauth.authorize_in_work(work, principal, '0' * 32)
        for mutation in ('password', 'disabled', 'epoch', 'grant_scope'):
            with self.subTest(mutation=mutation):
                with self.oauth.work(write=True) as work, self.assertRaises(OAuthError):
                    self.oauth.authorize_in_work(work, principal, self.project)
                    if mutation == 'password':
                        work.connection.execute("UPDATE translator_users SET password_hash='changed' WHERE id=1")
                    elif mutation == 'disabled': self.config['enabled'] = False
                    elif mutation == 'epoch': self.config['epoch'] = 'changed'
                    else:
                        work.connection.execute('UPDATE mcp_oauth_grants SET scope=? WHERE id=?', (SCOPE, principal.grant_id))
                    self.oauth.authorize_in_work(work, principal, self.project)
                self.config.update(enabled=True, epoch='fixture-epoch')

    def test_writer_authorization_rechecks_membership_and_expiry_before_commit(self):
        with self.oauth.work(write=True) as work:
            work.projects.grant(self.project, 2, 1); work.commit()
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        with member.session_transaction() as session: browser = dict(session)
        self.parameters['scope'] = f'{SCOPE} {WRITE_SCOPE}'
        principal = self.oauth.verify_token(self.exchange(self.request_code(browser, allow_write=True))['access_token'])
        with self.oauth.work(write=True) as work, self.assertRaises(OAuthError):
            self.oauth.authorize_in_work(work, principal, self.project)
            work.projects.revoke(self.project, 2)
            self.oauth.authorize_in_work(work, principal, self.project)
        with self.oauth.work() as work:
            self.assertTrue(work.projects.has_access(2, self.project))
        with self.oauth.work(write=True) as work, self.assertRaises(OAuthError):
            self.oauth.authorize_in_work(work, principal, self.project)
            self.now[0] += ACCESS_TTL + 1
            self.oauth.authorize_in_work(work, principal, self.project)

    def test_http_write_checkbox_is_unchecked_strict_and_optional(self):
        self.parameters['scope'] = f'{SCOPE} {WRITE_SCOPE}'
        page = self.client.get('/oauth/authorize?' + urlencode(self.parameters), base_url='https://localhost')
        html = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn('name="allow_write" value="true" autocomplete="off"', html)
        self.assertNotIn('name="allow_write" value="true" checked', html)
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        form = dict(request_id=prepared['request_id'], decision='allow', project_ids=self.project)
        for value in ('false', 'yes', '1'):
            response = self.client.post('/oauth/consent', base_url='https://localhost', data=form | {'allow_write': value})
            self.assertEqual(response.status_code, 400)
        response = self.client.post('/oauth/consent', base_url='https://localhost', data=MultiDict([
            *form.items(), ('allow_write', 'true'), ('allow_write', 'true')]))
        self.assertEqual(response.status_code, 400)
        response = self.client.post('/oauth/consent', base_url='https://localhost', data=form | {'allow_write': 'true'})
        self.assertEqual(response.status_code, 303)
        pair = self.exchange(parse_qs(urlsplit(response.location).query)['code'][0])
        self.assertEqual(pair['scope'], f'{SCOPE} {WRITE_SCOPE}')

    def test_token_exact_pkce_redirect_client_resource_and_single_use(self):
        code = self.request_code()
        for changes in (dict(code_verifier='b' * 43), dict(client_id='other'), dict(redirect_uri=REDIRECT + '/'),
                        dict(resource=ORIGIN + '/other'), dict(code_verifier='short')):
            with self.subTest(changes=changes), self.assertRaises(OAuthError):
                self.exchange(code, **changes)
        pair = self.exchange(code)
        self.assertIsNotNone(self.oauth.verify_token(pair['access_token']))
        with self.assertRaises(OAuthError):
            self.exchange(code)

    def test_racing_code_exchanges_have_one_winner(self):
        code = self.request_code()
        def exchange():
            try:
                return self.exchange(code)
            except OAuthError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: exchange(), range(2)))
        self.assertEqual(sum(isinstance(value, dict) for value in results), 1)
        self.assertIn('invalid_grant', results)

    def test_refresh_rotation_reuse_revokes_committed_family(self):
        pair = self.pair()
        replacement = self.oauth.refresh(pair['refresh_token'], CLIENT, ORIGIN + '/mcp')
        self.assertNotEqual(replacement['refresh_token'], pair['refresh_token'])
        self.assertIsNotNone(self.oauth.verify_token(replacement['access_token']))
        with self.assertRaises(OAuthError):
            self.oauth.refresh(pair['refresh_token'], CLIENT, ORIGIN + '/mcp')
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))
        self.assertIsNone(self.oauth.verify_token(replacement['access_token']))
        with self.assertRaises(OAuthError):
            self.oauth.refresh(replacement['refresh_token'], CLIENT, ORIGIN + '/mcp')
        with self.oauth.work() as work:
            self.assertEqual(work.connection.execute('SELECT revoked FROM mcp_oauth_grants').fetchone()[0], 1)

    def test_refresh_wrong_binding_does_not_revoke_valid_grant(self):
        pair = self.pair()
        for client, resource, scope in [('other', ORIGIN + '/mcp', None), (CLIENT, 'https://other/mcp', None),
                                        (CLIENT, ORIGIN + '/mcp', 'write')]:
            with self.assertRaises(OAuthError):
                self.oauth.refresh(pair['refresh_token'], client, resource, scope)
        self.assertIsNotNone(self.oauth.verify_token(pair['access_token']))

    def test_consent_requires_current_account_session_stamp_and_explicit_projects(self):
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        for projects in ([], [self.project, self.project], ['0' * 32], [{}], [self.project] * 101):
            with self.subTest(projects=projects), self.assertRaises(OAuthError):
                self.oauth.consent(prepared['request_id'], projects, self.browser)
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        with member.session_transaction() as browser:
            with self.assertRaises(OAuthError):
                self.oauth.consent(prepared['request_id'], [self.project], dict(browser))
        for changed in ({'auth_stamp': 'wrong'}, {'auth_session': secrets.token_urlsafe(32)}, {'auth_stamp': None}):
            with self.assertRaises(OAuthError):
                self.oauth.consent(prepared['request_id'], [self.project], self.browser | changed)
        self.oauth.consent(prepared['request_id'], [self.project], self.browser)
        with self.assertRaises(OAuthError):
            self.oauth.consent(prepared['request_id'], [self.project], self.browser)

    def test_consent_cancel_includes_state_and_issuer_without_code(self):
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        location = self.oauth.consent(prepared['request_id'], [], self.browser, approve=False)
        values = parse_qs(urlsplit(location).query)
        self.assertEqual(values['error'], ['access_denied'])
        self.assertEqual(values['iss'], [ORIGIN])
        self.assertEqual(values['state'], ['client-state'])
        self.assertNotIn('code', values)

    def test_expiry_codes_tokens_and_refresh(self):
        code = self.request_code()
        self.now[0] += CODE_TTL + 1
        with self.assertRaises(OAuthError):
            self.exchange(code)
        pair = self.pair()
        self.now[0] += ACCESS_TTL + 1
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))
        fresh = self.oauth.refresh(pair['refresh_token'], CLIENT, ORIGIN + '/mcp')
        self.assertIsNotNone(self.oauth.verify_token(fresh['access_token']))
        self.now[0] += 31 * 86400
        with self.assertRaises(OAuthError):
            self.oauth.refresh(fresh['refresh_token'], CLIENT, ORIGIN + '/mcp')

    def test_epoch_disable_and_password_rotation_invalidate_every_stage(self):
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        code = self.request_code()
        pair = self.pair()
        principal = self.oauth.verify_token(pair['access_token'])
        self.config['epoch'] = 'new-epoch'
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))
        self.assertIsNone(self.oauth.revalidate(principal))
        with self.assertRaises(OAuthError): self.exchange(code)
        with self.assertRaises(OAuthError): self.oauth.refresh(pair['refresh_token'], CLIENT, ORIGIN + '/mcp')
        with self.assertRaises(OAuthError): self.oauth.consent(prepared['request_id'], [self.project], self.browser)
        self.config['epoch'] = 'fixture-epoch'
        self.config['enabled'] = False
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))
        self.config['enabled'] = True
        with self.oauth.work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET password_hash='changed' WHERE id=1")
            work.commit()
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))
        with self.assertRaises(OAuthError): self.exchange(code)

    def test_inactive_deleted_and_membership_revoked_accounts_are_rechecked(self):
        with self.oauth.work(write=True) as work:
            work.projects.grant(self.project, 2, 1)
            work.commit()
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        with member.session_transaction() as session:
            browser = dict(session)
        pair = self.exchange(self.request_code(browser))
        principal = self.oauth.verify_token(pair['access_token'])
        with self.oauth.work(write=True) as work:
            work.projects.revoke(self.project, 2); work.commit()
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))
        self.assertIsNone(self.oauth.revalidate(principal))
        with self.assertRaises(OAuthError): self.oauth.refresh(pair['refresh_token'], CLIENT, ORIGIN + '/mcp')
        with self.oauth.work(write=True) as work:
            work.projects.grant(self.project, 2, 1)
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=2'); work.commit()
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))

    def test_grant_projects_only_shrink_on_current_acl_never_expand(self):
        with self.oauth.work(write=True) as work:
            second = work.projects.create(dict(folder='Second', name='Second', templates=[]))
            third = work.projects.create(dict(folder='Third', name='Third', templates=[]))
            for project in (self.project, second.id, third.id): work.projects.grant(project, 2, 1)
            work.commit()
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        with member.session_transaction() as session: browser = dict(session)
        pair = self.exchange(self.request_code(browser, [self.project, second.id]))
        principal = self.oauth.verify_token(pair['access_token'])
        self.assertNotIn(third.id, principal.project_ids)
        with self.oauth.work(write=True) as work: work.projects.revoke(self.project, 2); work.commit()
        self.assertEqual(self.oauth.revalidate(principal).project_ids, (second.id,))

    def test_connections_are_owner_only_and_revoke_current_family(self):
        pair = self.pair()
        items = self.oauth.connections(self.browser)['items']
        self.assertEqual(len(items), 1)
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        with member.session_transaction() as session: browser = dict(session)
        self.assertEqual(self.oauth.connections(browser), {'items': []})
        with self.assertRaises(OAuthError) as error: self.oauth.revoke_connection(items[0]['id'], browser)
        self.assertEqual(error.exception.status, 404)
        self.oauth.revoke_connection(items[0]['id'], self.browser)
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))
        self.assertEqual(self.oauth.connections(self.browser), {'items': []})

    def test_revocation_unknown_token_is_idempotent_and_client_bound(self):
        pair = self.pair()
        self.oauth.revoke_token(pair['access_token'], 'other')
        self.assertIsNotNone(self.oauth.verify_token(pair['access_token']))
        self.oauth.revoke_token('unknown', CLIENT)
        self.oauth.revoke_token(pair['refresh_token'], CLIENT)
        self.oauth.revoke_token(pair['refresh_token'], CLIENT)
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))

    def test_client_allowlist_invalid_metadata_and_strict_authorization(self):
        for values in ({'redirect_uri': REDIRECT + '/'}, {'resource': ORIGIN + '/mcp/'}, {'scope': 'write'},
                       {'client_id': 'https://evil.test/client.json'}, {'code_challenge_method': 'plain'},
                       {'code_challenge': 'short'}, {'response_type': 'token'}, {'unknown': 'x'}):
            with self.subTest(values=values), self.assertRaises(OAuthError):
                self.oauth.validate_authorization(self.parameters | values)
        for document in ({'client_id': 'wrong'}, {'grant_types': [{}]}, {'response_types': [{}]},
                         {'token_endpoint_auth_methods_supported': ['private_key_jwt']}, {'redirect_uris': []}):
            with self.subTest(document=document), self.assertRaises(OAuthError):
                self.oauth._validate_client(CLIENT, CLIENT_DOCUMENT | document, self.config)

    def test_epoch_publication_fence_rolls_back_tokens(self):
        code = self.request_code()
        original_issue = self.oauth._issue
        def issue(*args):
            result = original_issue(*args)
            self.config['epoch'] = 'changed-before-publication'
            return result
        with patch.object(self.oauth, '_issue', side_effect=issue), self.assertRaises(OAuthError):
            self.exchange(code)
        with self.oauth.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM mcp_oauth_tokens').fetchone()[0], 0)
            self.assertEqual(work.oauth.code(digest(code))['consumed'], 0)

    def test_pending_request_and_token_capacity_roll_back_without_consuming(self):
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        with patch('scriptneko.adapters.persistence.mcp_oauth.McpOAuthRepository.counts', return_value={'requests': 20, 'user_requests': 20}):
            with self.assertRaises(OAuthError) as error: self.oauth.prepare_consent(self.parameters, self.browser)
            self.assertEqual(error.exception.status, 429)
        code = parse_qs(urlsplit(self.oauth.consent(prepared['request_id'], [self.project], self.browser)).query)['code'][0]
        with patch('scriptneko.adapters.persistence.mcp_oauth.McpOAuthRepository.token_counts', return_value=(250000, 10000)):
            with self.assertRaises(OAuthError): self.exchange(code)
        self.assertIsNotNone(self.oauth.verify_token(self.exchange(code)['access_token']))

    def test_consent_pagination_search_and_request_binding(self):
        with self.oauth.work(write=True) as work:
            for index in range(105):
                work.projects.create(dict(folder=f'Project-{index:03}', name=f'Project {index:03}', templates=[]))
            work.commit()
        prepared = self.oauth.prepare_consent(self.parameters, self.browser)
        self.assertEqual(len(prepared['projects']), 50)
        page = self.oauth.consent_projects(prepared['request_id'], self.browser, offset=100)
        self.assertEqual(page['total'], 106)
        self.assertEqual(len(page['items']), 6)
        self.assertEqual(len(self.oauth.consent_projects(prepared['request_id'], self.browser, query='Project 104')['items']), 1)
        self.assertEqual(self.oauth.consent_projects(prepared['request_id'], self.browser, query='%')['items'], [])
        chosen = page['items'][-1]['id']
        location = self.oauth.consent(prepared['request_id'], [chosen], self.browser)
        pair = self.exchange(parse_qs(urlsplit(location).query)['code'][0])
        self.assertEqual(self.oauth.verify_token(pair['access_token']).project_ids, (chosen,))
        with self.assertRaises(OAuthError): self.oauth.consent_projects(prepared['request_id'], self.browser)

    def test_http_discovery_https_protocol_and_cookie_independence(self):
        metadata = self.client.get('/.well-known/oauth-authorization-server', base_url='https://localhost')
        self.assertEqual(metadata.status_code, 200)
        self.assertEqual(metadata.json['issuer'], ORIGIN)
        self.assertEqual(metadata.json['token_endpoint_auth_methods_supported'], ['none'])
        self.assertTrue(metadata.json['client_id_metadata_document_supported'])
        self.assertEqual(metadata.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.client.get('/.well-known/oauth-protected-resource/mcp').status_code, 403)
        for path in ('/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'):
            self.assertEqual(self.client.get(path, base_url='https://localhost').json['resource'], ORIGIN + '/mcp')
        anon = self.app.test_client()
        code = self.request_code()
        response = anon.post('/oauth/token', base_url='https://localhost', data=dict(grant_type='authorization_code',
            client_id=CLIENT, code=code, redirect_uri=REDIRECT, resource=ORIGIN + '/mcp', code_verifier=self.verifier),
            headers={'X-CSRF-Token': 'irrelevant', 'Origin': 'https://chatgpt.com'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertIsNotNone(self.oauth.verify_token(response.json['access_token']))

    def test_http_authorize_and_consent_browser_csrf_with_safe_rendering(self):
        with self.oauth.work(write=True) as work:
            work.projects.patch(self.project, {'name': '<script>alert(1)</script>'}); work.commit()
        page = self.client.get('/oauth/authorize?' + urlencode(self.parameters), base_url='https://localhost')
        self.assertEqual(page.status_code, 200, page.get_data(as_text=True)[:200])
        self.assertEqual(page.headers['Referrer-Policy'], 'same-origin')
        self.assertNotIn('<script>alert(1)</script>', page.get_data(as_text=True))
        self.assertIn('&lt;script&gt;', page.get_data(as_text=True))
        import re
        request_id = re.search(r'name="request_id" value="([^"]+)"', page.get_data(as_text=True))[1]
        form = dict(request_id=request_id, decision='allow', project_ids=self.project)
        rejected = self.client.post('/oauth/consent', base_url='https://localhost', data=form, headers={'X-CSRF-Token': 'wrong'})
        self.assertEqual(rejected.status_code, 403)
        for origin in ('null', 'https://other.example.test'):
            rejected = self.client.post('/oauth/consent', base_url='https://localhost', data=form,
                                        headers={'Origin': origin})
            self.assertEqual(rejected.status_code, 403)
            self.assertNotIn('Location', rejected.headers)
        accepted = self.client.post('/oauth/consent', base_url='https://localhost', data=form,
                                    headers={'Origin': 'https://localhost'})
        self.assertEqual(accepted.status_code, 303, accepted.get_data(as_text=True))
        self.assertEqual(accepted.headers['Referrer-Policy'], 'no-referrer')
        self.assertEqual(urlsplit(accepted.location).netloc, 'chatgpt.com')

    def test_denial_and_invalid_redirect_never_forward_the_authorization_url(self):
        import re
        denied = self.client.get('/oauth/authorize?' + urlencode(
            self.parameters | {'redirect_uri':'https://other.example.test/return'}), base_url='https://localhost')
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.headers['Referrer-Policy'], 'no-referrer')
        self.assertNotIn('Location', denied.headers)
        page = self.client.get('/oauth/authorize?' + urlencode(self.parameters), base_url='https://localhost')
        request_id = re.search(r'name="request_id" value="([^"]+)"', page.get_data(as_text=True))[1]
        result = self.client.post('/oauth/consent', base_url='https://localhost',
                                  data=dict(request_id=request_id, decision='deny'), headers={'Origin': 'https://localhost'})
        self.assertEqual(result.status_code, 303)
        self.assertEqual(result.headers['Referrer-Policy'], 'no-referrer')
        query = parse_qs(urlsplit(result.location).query)
        self.assertEqual(query['error'], ['access_denied'])
        self.assertNotIn('code', query)

    def test_http_duplicate_parameters_unknown_fields_json_and_huge_form(self):
        for path in ('/oauth/token', '/oauth/revoke'):
            for body in ('client_id=x&client_id=y', 'unknown=z', 'grant_type=authorization_code&resource=a&resource=b'):
                response = self.client.post(path, base_url='https://localhost', data=body, content_type='application/x-www-form-urlencoded')
                self.assertEqual(response.status_code, 400)
            response = self.client.post(path, base_url='https://localhost', json={})
            self.assertEqual(response.status_code, 400)
            response = self.client.post(path, base_url='https://localhost', data='x=' + 'a' * 32768,
                                        content_type='application/x-www-form-urlencoded')
            self.assertEqual(response.status_code, 413)
        response = self.client.get('/oauth/authorize?' + urlencode(self.parameters) + '&client_id=other', base_url='https://localhost')
        self.assertEqual(response.status_code, 400)
        response = self.client.get('/oauth/authorize?' + urlencode(self.parameters | {'redirect_uri': 'https://evil.test'}), base_url='https://localhost')
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('Location', response.headers)

    def test_http_connections_require_session_csrf_and_exact_owner(self):
        pair = self.pair()
        item = self.client.get('/api/v1/self/mcp-connections', base_url='https://localhost')
        self.assertEqual(item.status_code, 200, item.get_data(as_text=True))
        grant = item.json['items'][0]['id']
        path = '/api/v1/self/mcp-connections/' + grant
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        self.assertEqual(member.delete(path, base_url='https://localhost').status_code, 404)
        self.assertEqual(self.client.delete(path, base_url='https://localhost', headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        self.assertEqual(self.client.delete(path, base_url='https://localhost').status_code, 200)
        self.assertIsNone(self.oauth.verify_token(pair['access_token']))

    def test_http_anonymous_authorize_redirects_to_existing_login_and_bad_next_never_used(self):
        anon = self.app.test_client()
        response = anon.get('/oauth/authorize?' + urlencode(self.parameters), base_url='https://localhost')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.startswith('/login?next=%2Foauth%2Fauthorize'))
        response = anon.get('/oauth/authorize?' + urlencode(self.parameters | {'redirect_uri': '//evil.test'}), base_url='https://localhost')
        self.assertEqual(response.status_code, 400)

    def test_long_state_preserved_across_real_login_using_short_continuation(self):
        anon = self.app.test_client()
        parameters = self.parameters | {'state': 'long-state-' + 'x' * 1800}
        original = '/oauth/authorize?' + urlencode(parameters)
        self.assertGreater(len(original), 2048)
        response = anon.get(original, base_url='https://localhost')
        self.assertEqual(response.status_code, 302)
        target = parse_qs(urlsplit(response.location).query)['next'][0]
        self.assertLess(len(target), 128)
        self.assertEqual(anon.get(response.location, base_url='https://localhost').status_code, 200)
        login = anon.post('/api/v1/session/login', base_url='https://localhost', json={
            'username': 'fixture-admin', 'password': 'fixture-only-password', 'challenges': {}, 'next': target})
        self.assertEqual(login.status_code, 200, login.get_data(as_text=True))
        self.assertEqual(login.json['redirect'], target)
        page = anon.get(target, base_url='https://localhost')
        self.assertEqual(page.status_code, 200, page.get_data(as_text=True)[:120])
        import re
        request_id = re.search(r'name="request_id" value="([^"]+)"', page.get_data(as_text=True))[1]
        consent = anon.post('/oauth/consent', base_url='https://localhost', data=dict(
            request_id=request_id, decision='allow', project_ids=self.project))
        self.assertEqual(consent.status_code, 303)
        self.assertEqual(parse_qs(urlsplit(consent.location).query)['state'][0], parameters['state'])
        self.assertEqual(anon.get(target, base_url='https://localhost').status_code, 400)

    def test_continuation_hash_only_expiry_epoch_invalid_and_authenticated_race(self):
        target = self.oauth.defer_authorization(self.parameters)
        raw = parse_qs(urlsplit(target).query)['request_id'][0]
        with self.oauth.work() as work:
            record = work.oauth.login_request(digest(raw))
            self.assertEqual(record['parameters']['state'], 'client-state')
            self.assertNotIn(raw, '\n'.join(work.connection.iterdump()))
        for invalid in ('short', 'x' * 43):
            with self.assertRaises(OAuthError): self.oauth.resume_consent(invalid, self.browser)
        self.config['epoch'] = 'wrong'
        with self.assertRaises(OAuthError): self.oauth.resume_consent(raw, self.browser)
        self.config['epoch'] = 'fixture-epoch'
        def resume(_):
            try: return self.oauth.resume_consent(raw, self.browser)
            except OAuthError as error: return error.code
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(resume, range(2)))
        self.assertEqual(sum(isinstance(value, dict) for value in results), 1)
        self.assertIn('invalid_request', results)
        target = self.oauth.defer_authorization(self.parameters)
        raw = parse_qs(urlsplit(target).query)['request_id'][0]
        self.now[0] += 601
        with self.assertRaises(OAuthError): self.oauth.resume_consent(raw, self.browser)

    def test_continuation_quota_and_mutated_parameters_cannot_create_consent(self):
        with patch('scriptneko.adapters.persistence.mcp_oauth.McpOAuthRepository.login_request_count', return_value=2000):
            with self.assertRaises(OAuthError) as error: self.oauth.defer_authorization(self.parameters)
            self.assertEqual(error.exception.status, 429)
        for change in ({'redirect_uri': 'https://evil.test/'}, {'resource': 'https://evil.test/mcp'}, {'code_challenge_method': 'plain'}):
            with self.assertRaises(OAuthError): self.oauth.defer_authorization(self.parameters | change)
        target = self.oauth.defer_authorization(self.parameters)
        raw = parse_qs(urlsplit(target).query)['request_id'][0]
        with self.assertRaises(OAuthError): self.oauth.resume_consent(raw, {})
        response = self.client.get(target + '&redirect_uri=https://evil.test', base_url='https://localhost')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get('/oauth/authorize?request_id=short', base_url='https://localhost').status_code, 400)
        self.assertIn('request_id', self.oauth.resume_consent(raw, self.browser))

    def test_migration47_atomic_append_idempotent_and_foreign_keys(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'test.db'
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:46]), 46)
            original = MIGRATIONS[46]
            def fail(conn, projects):
                original.apply(conn, projects)
                raise ValueError('fixture failure')
            with self.assertRaises(ValueError):
                migrate(database, migrations=(*MIGRATIONS[:46], replace(original, apply=fail)))
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 46)
                self.assertFalse(conn.execute("SELECT 1 FROM sqlite_master WHERE name='mcp_oauth_tokens'").fetchone())
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:47]), 1)
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 47)
                self.assertTrue(conn.execute("SELECT 1 FROM sqlite_master WHERE name='mcp_oauth_tokens'").fetchone())
                self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:48]), 1)
            self.assertEqual(migrate(database), len(MIGRATIONS) - 48)
            self.assertEqual(migrate(database), 0)
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute('SELECT version,name FROM schema_migrations ORDER BY version').fetchall(),
                                 [(migration.version, migration.name) for migration in MIGRATIONS])

    def test_migration48_preserves_old_read_grants_tokens_requests_and_is_atomic(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'test.db'
            migrate(database, migrations=MIGRATIONS[:47])
            with closing(sqlite3.connect(database)) as conn:
                conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'fixture','hash','admin')")
                conn.execute('''INSERT INTO mcp_oauth_grants
                    (id,user_id,client_id,client_name,issuer,resource,epoch,stamp,created_at,expires_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?)''', ('a' * 32, 1, CLIENT, 'ChatGPT', ORIGIN, ORIGIN + '/mcp', 'epoch', 'stamp', 1, 1000))
                conn.execute('''INSERT INTO mcp_oauth_tokens(token_hash,grant_id,kind,expires_at)
                    VALUES (?,?,?,?)''', ('b' * 64, 'a' * 32, 'refresh', 1000))
                conn.execute('''INSERT INTO mcp_oauth_requests
                    (request_hash,client_id,client_name,redirect_uri,resource,issuer,epoch,state,challenge,
                    user_id,stamp,session_hash,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    ('c' * 64, CLIENT, 'ChatGPT', REDIRECT, ORIGIN + '/mcp', ORIGIN, 'epoch', '', 'd' * 43, 1, 'stamp', 'e' * 64, 1000))
                conn.commit()
            original = MIGRATIONS[47]
            def fail(conn, projects):
                original.apply(conn, projects)
                raise ValueError('fixture failure')
            with self.assertRaises(ValueError):
                migrate(database, migrations=(*MIGRATIONS[:47], replace(original, apply=fail)))
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 47)
                self.assertNotIn('scope', [row[1] for row in conn.execute('PRAGMA table_info(mcp_oauth_grants)')])
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:48]), 1)
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:48]), 0)
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 48)
                for table in ('mcp_oauth_requests', 'mcp_oauth_grants', 'mcp_oauth_tokens'):
                    self.assertEqual(conn.execute(f'SELECT scope FROM {table}').fetchone()[0], SCOPE)
                    with self.assertRaises(sqlite3.IntegrityError):
                        conn.execute(f'UPDATE {table} SET scope=?', (WRITE_SCOPE,))
                self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(migrate(database), len(MIGRATIONS) - 48)
            self.assertEqual(migrate(database), 0)
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute('SELECT version,name FROM schema_migrations ORDER BY version').fetchall(),
                                 [(migration.version, migration.name) for migration in MIGRATIONS])
                for table in ('mcp_oauth_requests', 'mcp_oauth_grants', 'mcp_oauth_tokens'):
                    self.assertEqual(conn.execute(f'SELECT scope FROM {table}').fetchone()[0], SCOPE)
                self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
