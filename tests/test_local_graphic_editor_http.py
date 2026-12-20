"""Local image editor HTTP boundaries; inert service ports never launch programs."""
import json
from pathlib import Path
import sqlite3
from unittest.mock import Mock, patch
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as host
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectError


class LocalGraphicEditorHTTPTests(host.AppTestCase):
    def setUp(self):
        self.runtime = host.application._get_current_object()
        self.client = self.runtime.app.test_client()
        host.authenticate(self.client)
        self.project_id = host.project_id()
        host.set_project_features('Fixture', allow_graphics=True)
        self.base = f'/api/v1/projects/{self.project_id}/graphics/local-editor'
        self.operation_id, self.session_id = uuid4().hex, uuid4().hex
        self.graphic_id, self.version_id = uuid4().hex, uuid4().hex
        self.source_id = uuid4().hex
        self.headers = {'Origin': 'http://localhost', 'Sec-Fetch-Site': 'same-origin'}
        self.receipt = dict(success=True, operation_id=self.operation_id, kind='selection',
            state='selecting', revision=1, program=None, error=None, session_id=None,
            version_id=None)
        self.open_command = dict(operation_id=self.operation_id, graphic_id=self.graphic_id,
            version_id=self.version_id, expected_graphic_revision=3,
            expected_source_version_id=self.source_id)
        self.owner = Mock()
        self.owner.overview.return_value = dict(success=True, available=True,
                                                program={'filename': 'editor.exe'})
        self.owner.select.return_value = self.receipt
        self.owner.open.return_value = self.receipt | {'kind': 'open', 'state': 'opening'}
        self.owner.status.return_value = self.receipt
        self.owner.import_saved.return_value = self.receipt | {'kind': 'import', 'state': 'importing',
                                                               'session_id': self.session_id}
        self.owner.discard.return_value = self.receipt | {'kind': 'discard', 'state': 'discarding',
                                                          'session_id': self.session_id}
        self.owner.events.side_effect = lambda *_: iter((None, self.receipt | {
            'state': 'selected', 'revision': 2, 'program': {'filename': 'editor.exe'}}))
        original = self.runtime.local_graphic_editor
        self.runtime.local_graphic_editor = self.owner
        self.addCleanup(setattr, self.runtime, 'local_graphic_editor', original)

    def check(self, name, value):
        contract = json.loads((Path(__file__).resolve().parents[1] /
                              'schemas/local-graphic-editor.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/' + name,
                             'components': contract['components']}).validate(value)

    def command(self, suffix, values=None, **options):
        return self.client.post(self.base + suffix,
            json={'operation_id': self.operation_id} if values is None else values,
            headers=options.pop('headers', self.headers), **options)

    def assert_private(self, response):
        self.assertIn('no-store', response.headers.get('Cache-Control', ''))
        self.assertIn('private', response.headers.get('Cache-Control', ''))

    def test_local_overview_selection_open_and_import_have_canonical_receipts(self):
        overview = self.client.get(self.base)
        self.assertEqual(overview.status_code, 200, overview.json)
        self.check('Overview', overview.json)
        self.assertEqual(overview.json, self.owner.overview.return_value)
        self.owner.overview.assert_called_once_with(1, self.project_id)
        self.assert_private(overview)

        for suffix, body, kind in (
                ('/program-selections', {'operation_id': self.operation_id}, 'selection'),
                ('/sessions', self.open_command, 'open'),
                (f'/sessions/{self.session_id}/imports', {'operation_id': self.operation_id}, 'import'),
                (f'/sessions/{self.session_id}/discard', {'operation_id': self.operation_id}, 'discard')):
            with self.subTest(suffix=suffix):
                response = self.command(suffix, body)
                self.assertEqual(response.status_code, 202, response.json)
                self.assertEqual(response.json['kind'], kind)
                self.check('Operation', response.json)
                self.assert_private(response)
        self.owner.select.assert_called_once_with(1, self.project_id, self.operation_id)
        self.owner.open.assert_called_once_with(1, self.project_id, self.open_command)
        self.owner.import_saved.assert_called_once_with(1, self.project_id, self.session_id,
                                                       self.operation_id)
        self.owner.discard.assert_called_once_with(1, self.project_id, self.session_id,
                                                   self.operation_id)
        self.owner.status.assert_not_called()
        self.owner.events.assert_not_called()

    def test_remote_capability_is_redacted_without_private_reads_or_commands(self):
        for extra in ({'environ_overrides': {'REMOTE_ADDR': '203.0.113.8'}},
                      {'headers': {'X-Forwarded-For': '203.0.113.8'}},
                      {'headers': {'CF-Connecting-IP': '203.0.113.8'}}):
            with self.subTest(extra=extra):
                response = self.client.get(self.base, base_url='https://localhost', **extra)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json, dict(success=True, available=False, program=None))
                self.check('Overview', response.json)
                self.assert_private(response)
        self.owner.overview.assert_not_called()
        with patch.dict(self.runtime.app.config, SCRIPTNEKO_PROFILE='team'):
            response = self.client.get(self.base)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json, dict(success=True, available=False, program=None))
            denied = self.command('/program-selections')
            self.assertEqual(denied.status_code, 403, denied.json)
        for method, suffix, body in (
                ('POST', '/program-selections', {'operation_id': self.operation_id}),
                ('POST', '/sessions', self.open_command),
                ('POST', f'/sessions/{self.session_id}/imports', {'operation_id': self.operation_id}),
                ('POST', f'/sessions/{self.session_id}/discard', {'operation_id': self.operation_id}),
                ('GET', f'/operations/{self.operation_id}', None),
                ('GET', f'/operations/{self.operation_id}/events', None)):
            with self.subTest(method=method, suffix=suffix):
                response = self.client.open(self.base + suffix, method=method,
                    base_url='https://localhost', headers={'Origin': 'https://localhost'}, json=body,
                    environ_overrides={'REMOTE_ADDR': '203.0.113.8'})
                self.assertEqual(response.status_code, 403, response.json)
        self.assertEqual(self.owner.mock_calls, [])

    def test_authenticated_active_admin_and_project_policy_precede_body_access(self):
        anonymous = self.runtime.app.test_client()
        member = self.runtime.app.test_client()
        host.authenticate(member, admin=False)
        with member.session_transaction() as cookie:
            cookie['user_role'] = 'admin'
        self.assertEqual(anonymous.get(self.base).status_code, 401)
        self.assertEqual(member.get(self.base).status_code, 403)
        for suffix in ('/program-selections', '/sessions', f'/sessions/{self.session_id}/imports',
                       f'/sessions/{self.session_id}/discard'):
            response = anonymous.post(self.base + suffix, data=b'not json',
                                      content_type='application/json', headers=self.headers)
            self.assertEqual(response.status_code, 401, response.json)
            response = member.post(self.base + suffix, data=b'not json',
                                   content_type='application/json', headers=self.headers)
            self.assertEqual(response.status_code, 403, response.json)
        missing = self.client.get(self.base.replace(self.project_id, uuid4().hex))
        self.assertEqual(missing.status_code, 404, missing.json)
        with self.runtime.project_work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
            work.commit()
        self.assertEqual(self.client.get(self.base).status_code, 401)
        self.assertEqual(self.owner.mock_calls, [])

    def test_csrf_precedes_project_and_local_device_checks_without_parsing_the_body(self):
        with patch.object(self.runtime.game_asset_projects, 'authorize') as project_authority, \
                patch.object(self.runtime.project_graphics, 'authorize') as graphics_authority, \
                patch.object(self.runtime, 'direct_loopback') as local_device:
            for suffix in ('/program-selections', '/sessions', f'/sessions/{self.session_id}/imports',
                           f'/sessions/{self.session_id}/discard'):
                with self.subTest(suffix=suffix):
                    response = self.client.post(self.base + suffix, data=b'not json',
                        content_type='application/json', headers=self.headers | {'X-CSRF-Token': ''})
                    self.assertEqual(response.status_code, 403, response.json)
                    self.assertIn('CSRF', response.json['error'])
            project_authority.assert_not_called()
            graphics_authority.assert_not_called()
            local_device.assert_not_called()
        self.assertEqual(self.owner.mock_calls, [])

    def test_graphics_feature_and_edit_authority_are_checked_before_native_service(self):
        with patch.object(self.runtime.project_graphics, 'authorize',
                          side_effect=EditError('forbidden', 'No graphics editing')) as authority:
            denied = self.command('/sessions', self.open_command)
            self.assertEqual(denied.status_code, 403, denied.json)
            authority.assert_called_once_with(Actor(1), self.project_id, 'edit')
        host.set_project_features('Fixture', allow_graphics=False)
        denied = self.client.get(self.base)
        self.assertEqual(denied.status_code, 409, denied.json)
        self.assertEqual(denied.json['code'], 'disabled')
        self.assertEqual(self.owner.mock_calls, [])

    def test_origin_fetch_metadata_and_csrf_reject_browser_cross_origin_native_actions(self):
        for headers in ({}, {'Origin': 'http://localhost:9'}, {'Origin': 'http://evil.example'},
                        self.headers | {'Sec-Fetch-Site': 'same-site'},
                        self.headers | {'Sec-Fetch-Site': 'cross-site'},
                        self.headers | {'Sec-Fetch-Site': 'none'},
                        self.headers | {'X-CSRF-Token': 'invalid'}):
            with self.subTest(headers=headers):
                response = self.command('/program-selections', headers=headers)
                self.assertEqual(response.status_code, 403, response.json)
        for headers in ({'Sec-Fetch-Site': 'cross-site'}, {'Origin': 'http://localhost:9'}):
            denied = self.client.get(self.base, headers=headers)
            self.assertEqual(denied.status_code, 403, denied.json)
        self.assertEqual(self.owner.mock_calls, [])

    def test_commands_accept_identities_and_cas_but_never_paths_shell_or_arguments(self):
        commands = (('/program-selections', {'operation_id': self.operation_id}),
                    ('/sessions', self.open_command),
                    (f'/sessions/{self.session_id}/imports', {'operation_id': self.operation_id}),
                    (f'/sessions/{self.session_id}/discard', {'operation_id': self.operation_id}))
        for suffix, valid in commands:
            invalid = [{}, [], None,
                *({key: value for key, value in valid.items() if key != required} for required in valid),
                *(valid | {key: value} for key, value in (
                    ('path', 'C:/private/image.png'), ('executable', 'C:/editor.exe'),
                    ('args', ['image.png']), ('cwd', 'C:/private'), ('shell', True))),
                *(valid | {'operation_id': value} for value in (1, {}, '', 'A'*32, 'a'*32+'\n'))]
            if suffix == '/sessions':
                invalid += [*(valid | {name: value} for name in ('graphic_id', 'version_id',
                    'expected_source_version_id') for value in (None, True, '', 'A'*32, 'a'*32+'\n')),
                    *(valid | {'expected_graphic_revision': value} for value in (None, True, -1,
                                                                                 '3', 1 << 53))]
            for body in invalid:
                with self.subTest(suffix=suffix, body=body):
                    response = self.client.post(self.base + suffix, data=json.dumps(body),
                                               content_type='application/json', headers=self.headers)
                    self.assertEqual(response.status_code, 400, response.json)
        raw = json.dumps({'operation_id': self.operation_id}).encode()
        response = self.client.post(self.base + '/program-selections', data=raw,
                                   content_type='text/plain', headers=self.headers)
        self.assertEqual(response.status_code, 400, response.json)
        oversized = self.client.post(self.base + '/program-selections', data=raw + b' '*4096,
                                    content_type='application/json', headers=self.headers)
        self.assertEqual(oversized.status_code, 413, oversized.json)
        self.assertEqual(self.owner.mock_calls, [])

    def test_reads_reject_unknown_queries_request_bodies_and_noncanonical_resources(self):
        for suffix in ('', f'/operations/{self.operation_id}', f'/operations/{self.operation_id}/events'):
            with self.subTest(suffix=suffix):
                invalid_query = self.client.get(self.base + suffix + '?path=C:/private/image.png')
                self.assertEqual(invalid_query.status_code, 400, invalid_query.json)
                invalid_body = self.client.get(self.base + suffix, data=b'bad')
                self.assertEqual(invalid_body.status_code, 400, invalid_body.json)
        self.assertEqual(self.client.get(self.base + '/operations/' + 'A'*32).status_code, 400)
        self.assertEqual(self.command('/sessions/' + 'A'*32 + '/imports').status_code, 400)
        self.assertEqual(self.command('/sessions/' + 'A'*32 + '/discard').status_code, 400)
        self.assertEqual(self.owner.mock_calls, [])

    def test_status_and_terminal_replay_observe_the_owned_operation_without_reopening(self):
        terminal = self.receipt | {'kind': 'open', 'state': 'opened', 'revision': 2,
                                  'session_id': self.session_id, 'version_id': self.version_id,
                                  'program': {'filename': 'editor.exe'}}
        self.owner.status.return_value = terminal
        for _ in range(2):
            response = self.client.get(self.base + '/operations/' + self.operation_id)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json, terminal)
            self.check('Operation', response.json)
            self.assert_private(response)
        self.owner.open.assert_not_called()
        self.owner.select.assert_not_called()
        self.owner.import_saved.assert_not_called()
        self.owner.open.return_value = terminal
        replay = self.command('/sessions', self.open_command)
        self.assertEqual(replay.status_code, 200, replay.json)
        self.check('Operation', replay.json)
        self.owner.open.assert_called_once_with(1, self.project_id, self.open_command)

    def test_discard_uses_owned_session_command_and_terminal_replay_without_native_actions(self):
        endpoint = f'/sessions/{self.session_id}/discard'
        queued = self.command(endpoint)
        self.assertEqual(queued.status_code, 202, queued.json)
        self.check('Operation', queued.json)
        self.assertEqual(queued.json['kind'], 'discard')
        self.assertEqual(queued.json['state'], 'discarding')
        self.assertEqual(queued.json['session_id'], self.session_id)
        self.assert_private(queued)
        self.owner.discard.assert_called_once_with(1, self.project_id, self.session_id,
                                                   self.operation_id)
        terminal = self.owner.discard.return_value | {'state': 'discarded', 'revision': 2}
        self.owner.discard.return_value = terminal
        self.owner.status.return_value = terminal
        replay = self.command(endpoint)
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json, terminal)
        self.check('Operation', replay.json)
        self.assert_private(replay)
        observed = self.client.get(self.base + '/operations/' + self.operation_id)
        self.assertEqual(observed.status_code, 200, observed.json)
        self.assertEqual(observed.json, terminal)
        self.owner.status.assert_called_once_with(1, self.project_id, self.operation_id)
        self.owner.select.assert_not_called()
        self.owner.open.assert_not_called()
        self.owner.import_saved.assert_not_called()
        self.owner.events.assert_not_called()

    def test_sse_emits_owned_progress_and_heartbeat_without_starting_actions(self):
        response = self.client.get(self.base + f'/operations/{self.operation_id}/events')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.mimetype, 'text/event-stream')
        text = response.get_data(as_text=True)
        response.close()
        self.assertIn(': heartbeat\n\n', text)
        self.assertIn('event: progress', text)
        payloads = [json.loads(line[6:]) for line in text.splitlines() if line.startswith('data: ')]
        self.assertEqual(len(payloads), 1)
        self.check('Operation', payloads[0])
        self.assertEqual(payloads[0]['state'], 'selected')
        self.assert_private(response)
        self.assertEqual(response.headers['X-Accel-Buffering'], 'no')
        self.owner.status.assert_called_once_with(1, self.project_id, self.operation_id)
        self.owner.events.assert_called_once_with(1, self.project_id, self.operation_id)
        self.owner.select.assert_not_called()
        self.owner.open.assert_not_called()
        self.owner.import_saved.assert_not_called()

    def test_sse_rechecks_graphics_authority_before_delivering_progress(self):
        def revoke(*_):
            yield None
            host.set_project_features('Fixture', allow_graphics=False)
            yield self.receipt | {'state': 'selected', 'revision': 2}
        self.owner.events.side_effect = revoke
        response = self.client.get(self.base + f'/operations/{self.operation_id}/events')
        text = response.get_data(as_text=True)
        response.close()
        self.assertIn(': heartbeat\n\n', text)
        self.assertIn('event: revoked', text)
        self.assertNotIn('event: progress', text)
        self.owner.open.assert_not_called()

    def test_foreign_operations_conflicts_and_storage_failures_do_not_expose_local_paths(self):
        self.owner.status.side_effect = ProjectError('not_found', 'Local operation not found')
        missing = self.client.get(self.base + '/operations/' + self.operation_id)
        self.assertEqual(missing.status_code, 404, missing.json)
        self.owner.open.side_effect = EditError('conflict', 'Graphic revision changed')
        stale = self.command('/sessions', self.open_command)
        self.assertEqual(stale.status_code, 409, stale.json)
        self.owner.import_saved.assert_not_called()
        for error in (OSError('C:/very/private/editor.exe'), sqlite3.OperationalError('private database')):
            with self.subTest(error=type(error).__name__):
                self.owner.select.side_effect = error
                response = self.command('/program-selections')
                self.assertEqual(response.status_code, 503, response.json)
                self.assertNotIn('private', json.dumps(response.json))
                self.assert_private(response)


if __name__ == '__main__':
    import unittest
    unittest.main()
