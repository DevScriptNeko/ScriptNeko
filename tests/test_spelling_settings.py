"""Account sharing, conditional saves and direct-local dictionary operations."""
import json
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from config import Config
from scriptneko.adapters.spelling_settings_store import SpellingSettingsStore, STATE
from scriptneko.desktop.spellcheck import Dictionary

BASE = '/api/v1/settings/spelling'


class SpellingSettingsTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = 'local'
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.service = self.runtime.spelling_settings
        self.service.windows = True
        self.service.dictionaries = Mock(return_value=(Dictionary('pl-PL', 'Polish'),))
        self.service.download = Mock()

    def command(self, values=None, client=None):
        client = client or self.client
        return dict(revision=client.get(BASE).json['revision'], operation_id=uuid4().hex,
                    values=values or dict(enabled=True, language='pl-PL'))

    def test_account_preferences_are_available_to_members_and_isolated(self):
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        before = self.client.get(BASE).json
        self.assertEqual(before['values'], dict(enabled=False, language=''))
        result = member.patch(BASE, json=self.command(client=member))
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(member.get(BASE).json['values'], dict(enabled=True, language='pl-PL'))
        self.assertEqual(self.client.get(BASE).json['values'], before['values'])
        self.assertEqual(SpellingSettingsStore(Config(self.runtime.config.path)).read(2)['values'], result.json['values'])
        self.assertEqual(self.service.native_snapshot(2)['enabled'], True)
        self.assertNotIn('project_id', result.json)

    def test_local_catalog_and_download_never_run_for_remote_or_team_connections(self):
        local = self.client.get(BASE).json['native']
        self.assertEqual(local, dict(local=True, available=True, platform='windows', reason='',
                                     dictionaries=[dict(language='pl-PL', name='Polish')]))
        self.assertEqual(self.client.post(BASE + '/dictionaries/download', json={}).status_code, 200)
        self.service.download.assert_called_once_with()
        self.service.dictionaries.reset_mock(); self.service.download.reset_mock()
        secure = self.app.test_client()
        fixture.authenticate(secure)
        for kwargs in [dict(environ_base={'REMOTE_ADDR': '192.168.1.20'}),
                       dict(headers={'X-Forwarded-For': '127.0.0.1'})]:
            with self.subTest(kwargs=kwargs):
                denied = self.client.get(BASE, **kwargs)
                self.assertEqual(denied.status_code, 403, denied.json)
                self.assertEqual(denied.json['code'], 'secure_transport_required')
                self.assertNotIn('native', denied.json)
                download = self.client.post(BASE + '/dictionaries/download', json={}, **kwargs)
                self.assertEqual(download.status_code, 403, download.json)
                self.assertEqual(download.json['code'], 'secure_transport_required')
                read = secure.get(BASE, base_url='https://localhost', **kwargs)
                self.assertEqual(read.status_code, 200, read.json)
                self.assertEqual(read.json['native'], dict(local=False, available=False, platform='windows',
                                                         reason='remote', dictionaries=[]))
                download = secure.post(BASE + '/dictionaries/download', json={},
                                       base_url='https://localhost', **kwargs)
                self.assertEqual(download.status_code, 403, download.json)
                self.assertEqual(download.json['code'], 'forbidden')
        self.assertEqual(self.client.post(BASE + '/dictionaries/download', json={}, base_url='http://evil.invalid').status_code, 403)
        self.app.config['SCRIPTNEKO_PROFILE'] = 'team'
        read = self.client.get(BASE)
        self.assertEqual(read.status_code, 200, read.json)
        self.assertEqual(read.json['native']['dictionaries'], [])
        self.assertEqual(self.client.patch(BASE, json=self.command()).status_code, 200)
        self.assertEqual(self.client.post(BASE + '/dictionaries/download', json={}).status_code, 403)
        self.service.dictionaries.assert_not_called(); self.service.download.assert_not_called()

    def test_native_settings_and_catalog_changes_invalidate_the_correct_accounts(self):
        events = self.runtime.native_events
        self.client.get(BASE)
        initial = events.version('project-a', 1)
        other = events.version('project-a', 2)
        self.client.patch(BASE, json=self.command())
        self.assertEqual(events.version('project-a', 1), initial + 1)
        self.assertEqual(events.version('project-a', 2), other)
        self.assertEqual(events.version('project-b', 1), initial + 1)
        self.service.dictionaries.return_value += (Dictionary('en-US', 'English'),)
        self.client.get(BASE)
        self.assertEqual(events.version('project-a', 1), initial + 2)
        self.assertEqual(events.version('project-b', 2), other + 1)
        self.assertEqual(self.service.native_snapshot(1)['dictionaries_generation'], 2)
        self.assertEqual(events.wait('project-a', initial, 1), (True, initial + 2))

    def test_save_receipt_conflict_retry_and_private_config_preservation(self):
        self.runtime.config.update({'PRIVATE_TEST': 'private-value'})
        first = self.command(); competitor = self.command(dict(enabled=False))
        saved = self.client.patch(BASE, json=first)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.client.patch(BASE, json=competitor).status_code, 409)
        replay = self.client.patch(BASE, json=first)
        self.assertTrue(replay.json['replayed'])
        self.assertEqual(saved.json['revision'], replay.json['revision'])
        self.assertEqual(self.runtime.config.get('PRIVATE_TEST'), 'private-value')
        self.assertNotIn('private-value', json.dumps(saved.json))
        altered = {**first, 'values': dict(enabled=False)}
        self.assertEqual(self.client.patch(BASE, json=altered).status_code, 409)
        second = self.command(dict(enabled=False))
        self.client.patch(BASE, json=second)
        self.assertEqual(self.client.patch(BASE, json=first).status_code, 409)

    def test_revoked_sessions_and_guests_cannot_read_save_or_open_settings(self):
        command = self.command()
        guest = self.app.test_client()
        for client in (guest, self.client):
            if client is self.client:
                self.client.post('/api/v1/session/logout', json={})
            self.assertEqual(client.get(BASE).status_code, 401)
            self.assertEqual(client.patch(BASE, json=command).status_code, 401)
            self.assertEqual(client.post(BASE + '/dictionaries/download', json={}).status_code, 401)
        self.service.download.assert_not_called()

    def test_validation_origin_csrf_and_body_limits(self):
        for values in [dict(enabled=1), dict(language=None), dict(language='pl_PL'), dict(language='x;launch'),
                       dict(language='pl\0PL'), dict(language='en-' + 'a' * 70), dict(extra=True), {}]:
            command = self.command(); command['values'] = values
            self.assertEqual(self.client.patch(BASE, json=command).status_code, 400)
        for headers in [{'X-CSRF-Token': ''}, {'Origin': 'https://elsewhere.invalid'}, {'Sec-Fetch-Site': 'cross-site'}]:
            self.assertEqual(self.client.patch(BASE, json=self.command(), headers=headers).status_code, 403)
            self.assertEqual(self.client.post(BASE + '/dictionaries/download', json={}, headers=headers).status_code, 403)
        self.assertEqual(self.client.get(BASE + '?actor_id=2').status_code, 400)
        self.assertEqual(self.client.patch(BASE, json={}).status_code, 400)
        self.assertEqual(self.client.post(BASE + '/dictionaries/download', json={'uri': 'bad'}).status_code, 400)
        self.assertEqual(self.client.patch(BASE, data='x'*8193, content_type='application/json').status_code, 413)

    def test_os_failure_is_graceful_and_does_not_replace_preferences(self):
        self.service.dictionaries.side_effect = OSError('private-message')
        read = self.client.get(BASE)
        self.assertEqual(read.status_code, 200, read.json)
        self.assertEqual(read.json['native']['reason'], 'unavailable')
        self.assertNotIn('private-message', read.text)
        self.service.download.side_effect = OSError('private-message')
        opened = self.client.post(BASE + '/dictionaries/download', json={})
        self.assertEqual(opened.status_code, 503)
        self.assertNotIn('private-message', opened.text)
        self.service.windows = False
        self.assertEqual(self.client.get(BASE).json['native']['reason'], 'platform')

    def test_atomic_failure_and_lost_save_ack_are_retryable(self):
        command = self.command()
        before = Path(self.runtime.config.path).read_bytes()
        with patch('config.os.replace', side_effect=OSError('private-message')):
            self.assertEqual(self.client.patch(BASE, json=command).status_code, 503)
        self.assertEqual(Path(self.runtime.config.path).read_bytes(), before)
        original = self.runtime.config.update
        def lost(values):
            original(values)
            raise OSError('private-message')
        with patch.object(self.runtime.config, 'update', side_effect=lost):
            self.assertEqual(self.client.patch(BASE, json=command).status_code, 503)
        self.assertTrue(self.client.patch(BASE, json=command).json['replayed'])

    def test_malformed_account_state_fails_closed(self):
        for invalid in [None, {'values': {'enabled': True}, 'receipt': {}, 'nonce': 'x'}]:
            self.runtime.config.update({STATE: {'1': invalid}})
            before = Path(self.runtime.config.path).read_bytes()
            self.assertEqual(self.client.get(BASE).status_code, 503)
            self.assertEqual(Path(self.runtime.config.path).read_bytes(), before)

    def test_openapi_matches_public_responses(self):
        spec = json.loads((fixture.ROOT / 'schemas/spelling-settings.openapi.json').read_text(encoding='utf-8'))
        for name, response in [('Snapshot', self.client.get(BASE)),
                               ('Saved', self.client.patch(BASE, json=self.command())),
                               ('Failure', self.client.patch(BASE, json={}))]:
            Draft202012Validator({'$ref': '#/components/schemas/' + name, 'components': spec['components']}).validate(response.json)
