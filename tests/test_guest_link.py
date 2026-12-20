"""Capability lifecycle and exchange on isolated local/team apps, no network."""

from hashlib import sha256
import json
import re
import time
from unittest.mock import patch
from flask.testing import FlaskClient
from itsdangerous.timed import TimestampSigner
import test_plugin_app as fixture
from scriptneko.services.guest_entry import guest_grant_key


class Scenarios:
    def setUp(self):
        # These cases test link expiry through guest_policy._clock, not signed
        # cookie age. The original Linux signer rejected a cookie issued ~1s
        # ahead of verification; keep only the independent signer clock stable.
        # The link-expiry clock, rate limits, real sessions and revocation stay.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.guest = self.app.test_client(), self.app.test_client()
        fixture.authenticate(self.admin)
        self.project = fixture.project_id()
        self.url = f'/api/v1/projects/{self.project}/guest-link'
        self.exchange_url = fixture.guest_entry_url()
        fixture.set_guest_policy('Fixture', allow_guest_edit=False, password='')

    def create(self, days=30, revision=None):
        before = self.admin.get(self.url).json
        return self.admin.post(self.url, json={'revision': revision or before['revision'], 'expires_in_days': days})

    def exchange(self, token, client=None, **options):
        return (client or self.guest).post(self.exchange_url, json={'token': token}, **options)

    def metadata(self):
        with self.runtime.project_work() as work:
            return work.projects.get(self.project).metadata

    def test_one_time_secret_hash_only_canonical_status_and_entry(self):
        before = self.admin.get(self.url)
        self.assertEqual(set(before.json), {'success', 'project_id', 'enabled', 'expires_at', 'revision'})
        self.assertFalse(before.json['enabled'])
        result = self.create()
        self.assertEqual(result.status_code, 200, result.json)
        body = result.json
        self.assertRegex(body['token'], r'\A[A-Za-z0-9_-]{43}\Z')
        self.assertTrue(body['enabled'])
        self.assertRegex(body['expires_at'], r'\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z')
        self.assertEqual(body['entry_path'], f'/editor/Fixture/access?project_id={self.project}')
        self.assertNotIn(body['token'], json.dumps(self.metadata()))
        self.assertEqual(self.metadata()['_guest_link']['token_hash'], sha256(body['token'].encode()).hexdigest())
        after = self.admin.get(self.url)
        self.assertEqual(after.json, {key:body[key] for key in before.json})
        self.assertNotIn('token', after.json)
        self.assertIn('no-store', result.headers['Cache-Control'])
        self.assertNotIn(body['token'], result.headers.get('Set-Cookie', ''))
        self.assertFalse(self.metadata().get('allow_guest_edit', False))
        from jsonschema import Draft202012Validator
        schemas = json.loads((fixture.ROOT/'schemas/guest-link.openapi.json').read_text(encoding='utf-8'))['components']['schemas']
        for schema in schemas.values():
            Draft202012Validator.check_schema(schema)
        Draft202012Validator(schemas['Status']).validate(after.json)
        Draft202012Validator(schemas['Created']).validate(body)

    def test_exchange_rotation_revoke_and_aba_stale_write(self):
        original_revision = self.admin.get(self.url).json['revision']
        first = self.create().json
        self.assertEqual(self.exchange(first['token']).status_code, 200)
        self.assertEqual(self.guest.get(fixture.file_catalog_url('Fixture')).status_code, 200)
        with self.guest.session_transaction() as session:
            old_stamp = session[guest_grant_key(self.project)]
            self.assertEqual(old_stamp, 'link:' + self.metadata()['_guest_link']['generation'])
            self.assertNotIn(first['token'], json.dumps(dict(session)))
        rotated = self.create().json
        self.assertNotEqual(first['token'], rotated['token'])
        self.assertEqual(self.guest.get(fixture.file_catalog_url('Fixture')).status_code, 401)
        self.assertEqual(self.exchange(first['token']).status_code, 401)
        self.assertEqual(self.exchange(rotated['token']).status_code, 200)
        revoked = self.admin.delete(self.url, json={'revision': rotated['revision']})
        self.assertEqual(revoked.status_code, 200)
        self.assertFalse(revoked.json['enabled'])
        self.assertIsNone(revoked.json['expires_at'])
        self.assertNotEqual(revoked.json['revision'], original_revision)
        self.assertEqual(self.guest.get(fixture.file_catalog_url('Fixture')).status_code, 401)
        self.assertEqual(self.exchange(rotated['token']).status_code, 403)
        self.assertEqual(self.create(revision=original_revision).status_code, 409)
        self.assertEqual(self.admin.delete(self.url, json={'revision': rotated['revision']}).status_code, 409)

    def test_expiry_bound_and_late_revoke_after_verification(self):
        created = self.create(7).json
        expiry = self.metadata()['_guest_link']['expires_at']
        with patch('scriptneko.services.guest_policy._clock', return_value=expiry - .001):
            self.assertEqual(self.exchange(created['token']).status_code, 200)
        with patch('scriptneko.services.guest_policy._clock', return_value=expiry):
            status = self.admin.get(self.url).json
            self.assertFalse(status['enabled'])
            self.assertEqual(status['expires_at'], created['expires_at'])
            self.assertEqual(self.exchange(created['token']).status_code, 403)
            self.assertEqual(self.guest.get(fixture.file_catalog_url('Fixture')).status_code, 401)
        original = self.runtime.guest_entry.unlock
        def revoke(*args, **kwargs):
            grant = original(*args, **kwargs)
            self.admin.delete(self.url, json={'revision': created['revision']})
            return grant
        with patch.object(self.runtime.guest_entry, 'unlock', side_effect=revoke):
            self.assertEqual(self.exchange(created['token']).status_code, 200)
        self.assertEqual(self.guest.get(fixture.file_catalog_url('Fixture')).status_code, 401)

    def test_policy_password_and_open_changes_reset_but_download_changes_preserve(self):
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        created = self.create().json
        self.assertFalse(self.metadata()['allow_guest_edit'])
        self.assertEqual(self.exchange(created['token']).status_code, 200)
        fixture.patch_guest_policy(self.admin, 'Fixture', download_allow_guest=True)
        self.assertTrue(self.admin.get(self.url).json['enabled'])
        self.assertEqual(self.exchange(created['token']).status_code, 200)
        fixture.patch_guest_policy(self.admin, 'Fixture', password='different-password')
        self.assertFalse(self.admin.get(self.url).json['enabled'])
        self.assertEqual(self.guest.get(fixture.file_catalog_url('Fixture')).status_code, 401)
        second = self.create().json
        fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=False)
        self.assertEqual(self.exchange(second['token']).status_code, 403)

    def test_administrator_authority_current_not_cookie_and_draft_gate(self):
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        for client, code in [(self.guest, 401), (member, 403)]:
            self.assertEqual(client.get(self.url).status_code, code)
            self.assertEqual(client.post(self.url, json={'revision':'a'*64, 'expires_in_days':30}).status_code, code)
            self.assertEqual(client.delete(self.url, json={'revision':'a'*64}).status_code, code)
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(self.project, {'status':'draft'})
            work.commit()
        self.assertEqual(self.create().status_code, 409)
        self.assertEqual(self.admin.get(self.url).status_code, 200)
        self.assertEqual(self.admin.get('/api/v1/projects/missing/guest-link').status_code, 404)

    def test_strict_ttl_fields_revision_query_and_token_redaction(self):
        before = self.admin.get(self.url).json
        for days in [True, False, 1, 0, 365, 30.0, '30', None]:
            self.assertEqual(self.create(days).status_code, 400)
        for body in [{}, {'revision':'x', 'expires_in_days':30}, {'revision':before['revision'], 'expires_in_days':30, 'token':'secret'}]:
            self.assertEqual(self.admin.post(self.url, json=body).status_code, 400)
        self.assertEqual(self.admin.get(self.url+'?token=secret').status_code, 400)
        created = self.create(90).json
        for body in [{'token':'bad'}, {'token':created['token'], 'password':'x'}, {'token':created['token'], 'challenge_tokens':{}}]:
            response = self.guest.post(self.exchange_url, json=body)
            self.assertEqual(response.status_code, 400)
            self.assertNotIn(created['token'], response.get_data(as_text=True))
        self.assertEqual(self.guest.post(self.exchange_url+'?token='+created['token'], json={'token':created['token']}).status_code, 400)

    def test_origin_csrf_rate_limit_and_bounded_json_before_parse(self):
        token = self.create().json['token']
        raw = FlaskClient(self.app)
        self.assertEqual(raw.post(self.exchange_url, json={'token':token}).status_code, 403)
        self.assertEqual(self.exchange(token, headers={'Origin':'https://outside.invalid'}).status_code, 403)
        for _ in range(20):
            self.assertEqual(self.exchange('a'*43).status_code, 401)
        self.assertEqual(self.exchange(token).status_code, 429)
        with patch.object(self.runtime.guest_entry, 'unlock') as unlock:
            oversized = '{"token":"' + 'x' * 327680 + '"}'
            # A throttled peer is rejected before the JSON reader. Exercise
            # the independent body cap from another direct-loopback peer.
            blocked = self.guest.post(self.exchange_url, data=oversized, content_type='application/json')
            self.assertEqual(blocked.status_code, 429)
            unlock.assert_not_called()
            result = self.guest.post(self.exchange_url, data=oversized, content_type='application/json',
                                     environ_overrides={'REMOTE_ADDR': '127.0.0.2'})
            self.assertEqual(result.status_code, 413)
            unlock.assert_not_called()
            self.assertEqual(self.exchange(token).status_code, 429)
        self.assertEqual(self.admin.post(self.url, data='{"x":"'+'x'*4096+'"}', content_type='application/json').status_code, 413)

    def test_external_http_fails_closed_trusted_https_cookie_secure(self):
        token = self.create().json['token']
        self.assertEqual(self.exchange(token, base_url='http://workspace.test', environ_overrides={'REMOTE_ADDR':'203.0.113.3'}).status_code, 403)
        self.assertEqual(self.exchange(token, base_url='http://workspace.test', environ_overrides={'REMOTE_ADDR':'203.0.113.3'}, headers={'X-Forwarded-Proto':'https'}).status_code, 403)
        self.assertEqual(self.exchange(token, headers={'X-Forwarded-For':'203.0.113.3'}).status_code, 403)
        # Seed anonymous CSRF on the HTTPS origin exactly as a browser would.
        page = self.guest.get('/editor/Fixture/access', base_url='https://workspace.test', environ_overrides={'REMOTE_ADDR':'203.0.113.3'})
        self.assertIn('Secure', page.headers.get('Set-Cookie',''))
        csrf = re.search(r'<meta name="csrf-token" content="([^"]+)"', page.get_data(as_text=True))[1]
        result = self.exchange(token, base_url='https://workspace.test', environ_overrides={'REMOTE_ADDR':'203.0.113.3'}, headers={'X-CSRF-Token':csrf})
        self.assertEqual(result.status_code, 200, result.json)
        self.assertIn('Secure', result.headers['Set-Cookie'])
        self.assertIn('HttpOnly', result.headers['Set-Cookie'])

    def test_access_landing_never_redirects_member_or_unlocked_and_strip_script_first(self):
        created = self.create().json
        self.assertEqual(self.exchange(created['token']).status_code, 200)
        for client in [self.admin, self.guest, self.app.test_client()]:
            page = client.get(created['entry_path'])
            self.assertEqual(page.status_code, 200)
            self.assertNotIn('Location', page.headers)
            self.assertEqual(page.headers['Referrer-Policy'], 'no-referrer')
            html = page.get_data(as_text=True)
            self.assertNotIn(created['token'], html)
            self.assertNotIn(self.metadata()['_guest_link']['token_hash'], html)
            scripts = re.findall(r'<script[^>]*src="([^"]+)"', html)
            self.assertEqual(scripts[0], '/static/editor-access.js')
        self.assertEqual(self.app.test_client().get('/editor/Fixture/').status_code, 302)
        self.assertEqual(self.app.test_client().get(fixture.file_catalog_url('Fixture')).status_code, 401)

    def test_link_and_remote_account_pages_never_disclose_native_host_paths(self):
        created = self.create().json
        self.assertEqual(self.exchange(created['token']).status_code, 200)
        for client in [self.guest, self.admin]:
            # All credential-bearing remote pages require protected transport,
            # including an already granted guest and an administrator.
            insecure = client.get('/editor/Fixture/', environ_overrides={'REMOTE_ADDR':'203.0.113.3'})
            self.assertEqual(insecure.status_code, 403)
            self.assertEqual(insecure.json['code'], 'secure_transport_required')
            self.assertNotIn(str(self.runtime.paths.root), insecure.get_data(as_text=True))
            page = client.get('/editor/Fixture/', base_url='https://localhost',
                              environ_overrides={'REMOTE_ADDR':'203.0.113.3'})
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            self.assertNotIn(str(self.runtime.paths.root), html)
            self.assertNotIn(str(self.runtime.paths.root).replace('\\','\\\\'), html)
            bootstrap = json.loads(re.search(r'<script type="application/json" id="scriptneko-editor-bootstrap">(.*?)</script>', html, re.S)[1])
            self.assertFalse(bootstrap['LOCAL_OVERLAY_ALLOWED'])
            for key in ['SERVER_PYTHON','SERVER_APPDIR','SERVER_DATADIR']:
                self.assertEqual(bootstrap[key], '')


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
