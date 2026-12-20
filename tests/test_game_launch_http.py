"""Local process boundary tests use inert service ports, never dialogs or EXEs."""
import json
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import Mock
from uuid import uuid4

from jsonschema import Draft202012Validator, ValidationError

import test_plugin_app as host
from scriptneko.services.projects import ProjectError


class GameLaunchHTTPTests(host.AppTestCase):
    def setUp(self):
        self.runtime = host.application._get_current_object()
        self.client = self.runtime.app.test_client()
        host.authenticate(self.client)
        self.project_id = host.project_id()
        self.url = f'/api/v1/projects/{self.project_id}/game-installation'
        self.identity = uuid4().hex
        self.revision = "a" * 64
        self.headers = {'Origin': 'http://localhost', 'Sec-Fetch-Site': 'same-origin'}
        self.current = {'success': True, 'available': True, 'directory': {'name': 'My game'},
                        'executable': {'filename': 'game.exe'}, 'revision': self.revision}
        self.receipt = {'success': True, 'operation_id': self.identity, 'kind': 'selection',
                        'state': 'selecting', 'revision': 1, 'binding': None, 'error': None}
        self.owner = Mock()
        self.owner.location.return_value = self.current
        def clear(*_):
            self.owner.location.return_value = self.current | {'executable': None}
        self.owner.clear.side_effect = clear
        self.owner.clear.return_value = self.current | {'executable': None}
        self.owner.select.return_value = self.receipt
        self.owner.select_directory.return_value = self.receipt | {'kind': 'folder'}
        self.owner.launch.return_value = self.receipt | {'kind': 'launch', 'state': 'launching'}
        self.owner.status.return_value = self.receipt
        self.owner.events.side_effect = lambda *args: iter((None, self.receipt | {'state': 'selected', 'revision': 2,
                                                                                'binding': {'filename': 'game.exe'}}))
        original = self.runtime.game_launcher
        self.runtime.game_launcher = self.owner
        self.addCleanup(setattr, self.runtime, 'game_launcher', original)
        self.application = {'success': True, 'operation_id': self.identity, 'kind': 'apply',
                            'state': 'preparing', 'revision': 1, 'progress': {'phase': 'exporting'},
                            'result': None, 'error': None, 'launch_game': False, 'include_images': True, 'launch': None, 'cancellation_requested': False}
        self.applications = Mock()
        self.applications.latest.return_value = None
        self.applications.begin.return_value = self.application
        self.applications.status.return_value = self.application
        self.applications.events.side_effect = lambda *args: iter((None, self.application | {
            'state': 'completed', 'revision': 2, 'progress': {'phase': 'completed', 'done': 1, 'total': 1},
            'result': {'status': 'completed', 'operationId': self.identity, 'changed': 1, 'backup': True}}))
        original_applications = self.runtime.game_applications
        self.runtime.game_applications = self.applications
        self.addCleanup(setattr, self.runtime, 'game_applications', original_applications)

    def check(self, name, value):
        path = Path(__file__).resolve().parents[1] / 'schemas/game-launch.openapi.json'
        contract = json.loads(path.read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/' + name,
                             'components': contract['components']}).validate(value)

    def command(self, suffix, values=None, **kwargs):
        if values is None:
            values = {'operation_id': self.identity}
            if suffix in {'/launches', '/applications', '/recoveries'}:
                values['location_revision'] = self.revision
        return self.client.post(self.url + suffix, json=values,
                                headers=kwargs.pop('headers', self.headers), **kwargs)

    def test_local_current_and_explicit_selection_launch_and_clear_conform(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        self.check('Location', response.json)
        self.assertEqual(response.json['executable'], {'filename': 'game.exe'})
        selected = self.command('/executable-selections')
        self.assertEqual(selected.status_code, 202, selected.json)
        self.check('Operation', selected.json)
        self.owner.select.assert_called_once_with(1, self.project_id, self.identity)
        self.owner.launch.assert_not_called()
        directory = self.command('/directory-selections')
        self.assertEqual(directory.status_code, 202, directory.json)
        self.check('Operation', directory.json)
        self.assertEqual(directory.json['kind'], 'folder')
        self.owner.select_directory.assert_called_once_with(1, self.project_id, self.identity)
        launched = self.command('/launches')
        self.assertEqual(launched.status_code, 202, launched.json)
        self.check('Operation', launched.json)
        self.owner.launch.assert_called_once_with(1, self.project_id, self.identity, expected_revision=self.revision)
        cleared = self.client.delete(self.url + '/executable', json={}, headers=self.headers)
        self.assertEqual(cleared.status_code, 200, cleared.json)
        self.check('Location', cleared.json)
        self.assertIsNone(cleared.json['executable'])
        self.owner.clear.assert_called_once_with(1, self.project_id)

    def test_remote_capability_probe_is_redacted_without_private_binding_reads_and_commands_are_forbidden(self):
        for extra in ({'environ_overrides': {'REMOTE_ADDR': '203.0.113.8'}},
                      {'headers': {'X-Forwarded-For': '203.0.113.8'}},
                      {'headers': {'CF-Connecting-IP': '203.0.113.8'}}):
            with self.subTest(extra=extra):
                response = self.client.get(self.url, base_url='https://localhost', **extra)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json, {'success': True, 'available': False, 'directory': None,
                                                 'executable': None, 'application': None, 'revision': None})
                self.check('Location', response.json)
        self.owner.location.assert_not_called()
        for method, suffix, body in (('POST', '/executable-selections', {'operation_id': self.identity}),
                                    ('POST', '/directory-selections', {'operation_id': self.identity}),
                                    ('POST', '/launches', {'operation_id': self.identity}), ('DELETE', '/executable', {}),
                                    ('GET', '/operations/' + self.identity, None),
                                    ('GET', '/operations/' + self.identity + '/events', None),
                                    ('POST', '/applications', {'operation_id': self.identity, 'backup': True, 'launch_game': False, 'include_images': True, 'location_revision': self.revision}),
                                    ('POST', '/recoveries', {'operation_id': self.identity}),
                                    ('GET', '/applications/' + self.identity, None),
                                    ('POST', '/applications/' + self.identity + '/cancel', {}),
                                    ('GET', '/applications/' + self.identity + '/events', None)):
            response = self.client.open(self.url + suffix, method=method, base_url='https://localhost',
                headers={'Origin': 'https://localhost'}, json=body,
                environ_overrides={'REMOTE_ADDR': '203.0.113.8'})
            self.assertEqual(response.status_code, 403, response.json)
        self.owner.select.assert_not_called()
        self.owner.select_directory.assert_not_called()
        self.owner.launch.assert_not_called()
        self.owner.clear.assert_not_called()
        self.owner.status.assert_not_called()
        self.applications.begin.assert_not_called()
        self.applications.status.assert_not_called()
        self.applications.latest.assert_not_called()
        self.applications.cancel.assert_not_called()

    def test_session_active_admin_and_project_authority_precede_body_or_service_access(self):
        anonymous = self.runtime.app.test_client()
        self.assertEqual(anonymous.get(self.url).status_code, 401)
        member = self.runtime.app.test_client()
        host.authenticate(member, admin=False)
        self.assertEqual(member.get(self.url).status_code, 403)
        self.assertEqual(member.post(self.url + '/launches', data=b'not json',
                                    content_type='application/json', headers=self.headers).status_code, 403)
        for suffix in ('/directory-selections', '/applications', '/recoveries', '/applications/' + self.identity + '/cancel'):
            self.assertEqual(member.post(self.url + suffix, data=b'not json',
                                        content_type='application/json', headers=self.headers).status_code, 403)
        missing = self.client.get(f'/api/v1/projects/{uuid4().hex}/game-installation')
        self.assertEqual(missing.status_code, 404, missing.json)
        with self.runtime.project_work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
            work.commit()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.owner.location.assert_not_called()
        self.owner.launch.assert_not_called()
        self.applications.begin.assert_not_called()

    def test_commands_require_origin_fetch_metadata_and_csrf(self):
        for headers in ({}, {'Origin': 'http://localhost:9'}, {'Origin': 'http://evil.example'},
                        self.headers | {'Sec-Fetch-Site': 'same-site'},
                        self.headers | {'Sec-Fetch-Site': 'cross-site'},
                        self.headers | {'Sec-Fetch-Site': 'none'},
                        self.headers | {'X-CSRF-Token': 'invalid'}):
            with self.subTest(headers=headers):
                response = self.command('/launches', headers=headers)
                self.assertEqual(response.status_code, 403, response.json)
        cross_read = self.client.get(self.url, headers={'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(cross_read.status_code, 403, cross_read.json)
        other_read = self.client.get(self.url, headers={'Origin': 'http://localhost:123'})
        self.assertEqual(other_read.status_code, 403, other_read.json)
        self.owner.launch.assert_not_called()
        self.owner.location.assert_not_called()

    def test_strict_bounded_commands_reject_paths_arguments_noncanonical_ids_and_queries(self):
        for body in ({}, {'operation_id': self.identity, 'path': 'C:/game.exe'},
                     {'operation_id': self.identity, 'args': ['anything']},
                     {'operation_id': self.identity, 'cwd': 'C:/'},
                     {'operation_id': self.identity, 'shell': True}, [], None,
                     *({'operation_id': item} for item in (1, {}, '', 'a'*32+'\n', 'A'*32))):
            with self.subTest(body=body):
                response = self.client.post(self.url + '/executable-selections', data=json.dumps(body),
                    content_type='application/json', headers=self.headers)
                self.assertEqual(response.status_code, 400, response.json)
        raw = json.dumps({'operation_id': self.identity}).encode()
        oversized = self.client.post(self.url + '/launches', data=raw + b' ' * (1025-len(raw)),
            content_type='application/json', headers=self.headers)
        self.assertEqual(oversized.status_code, 413, oversized.json)
        nonjson = self.client.post(self.url + '/executable-selections', data=raw, content_type='text/plain', headers=self.headers)
        self.assertEqual(nonjson.status_code, 400, nonjson.json)
        for suffix in ('', '/operations/' + self.identity, '/operations/' + self.identity + '/events'):
            response = self.client.get(self.url + suffix + '?path=bad')
            self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.client.get(self.url + '/operations/' + 'A'*32).status_code, 400)
        self.assertEqual(self.client.get(self.url, data=b'bad').status_code, 400)
        self.assertEqual(self.client.delete(self.url + '/executable', json={'path': 'bad'}, headers=self.headers).status_code, 400)
        self.owner.select.assert_not_called()
        self.owner.launch.assert_not_called()

    def test_status_replay_and_uncertain_terminal_use_the_same_owned_operation(self):
        receipt = self.receipt | {'kind': 'launch', 'state': 'uncertain', 'revision': 2,
                                  'error': {'code': 'launch_uncertain', 'message': 'Execution cannot be confirmed'}}
        self.owner.status.return_value = receipt
        self.owner.launch.return_value = receipt
        for _ in range(2):
            response = self.client.get(self.url + '/operations/' + self.identity)
            self.assertEqual(response.status_code, 200, response.json)
            self.check('Operation', response.json)
            self.assertEqual(response.json, receipt)
        replay = self.command('/launches')
        self.assertEqual(replay.status_code, 200, replay.json)
        self.check('Operation', replay.json)
        self.owner.status.assert_called_with(1, self.project_id, self.identity)
        self.owner.launch.assert_called_once_with(1, self.project_id, self.identity, expected_revision=self.revision)

    def test_sse_progress_heartbeat_and_revocation_do_not_poll_or_trigger_native_actions(self):
        response = self.client.get(self.url + '/operations/' + self.identity + '/events')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.mimetype, 'text/event-stream')
        value = response.get_data(as_text=True)
        response.close()
        self.assertIn(': heartbeat\n\n', value)
        payloads = [json.loads(line[6:]) for line in value.splitlines() if line.startswith('data: ')]
        self.assertEqual(len(payloads), 1)
        self.check('Operation', payloads[0])
        self.assertEqual(payloads[0]['state'], 'selected')
        self.assertIn('no-store', response.headers['Cache-Control'])
        def revoked(*args):
            raise ProjectError('forbidden', 'Revoked')
            yield
        self.owner.events.side_effect = revoked
        denied = self.client.get(self.url + '/operations/' + self.identity + '/events')
        self.assertIn('event: revoked', denied.get_data(as_text=True))
        denied.close()
        self.owner.select.assert_not_called()
        self.owner.launch.assert_not_called()

    def test_foreign_operation_and_storage_errors_do_not_expose_executable_paths(self):
        self.owner.status.side_effect = ProjectError('not_found', 'Local operation not found')
        missing = self.client.get(self.url + '/operations/' + self.identity)
        self.assertEqual(missing.status_code, 404, missing.json)
        self.check('Failure', missing.json)
        self.owner.select.side_effect = OSError('C:/very/private/game.exe')
        rejected = self.command('/executable-selections')
        self.assertEqual(rejected.status_code, 503, rejected.json)
        self.check('Failure', rejected.json)
        self.assertNotIn('private', json.dumps(rejected.json))

    def test_application_recovery_live_receipts_and_reload_resume_use_owned_resources(self):
        self.applications.latest.return_value = self.application
        location = self.client.get(self.url)
        self.assertEqual(location.status_code, 200, location.json)
        self.check('Location', location.json)
        self.assertEqual(location.json['application'], self.application)
        self.applications.latest.assert_called_once_with(1, self.project_id)
        self.applications.begin.assert_not_called()
        started = self.command('/applications', {'operation_id': self.identity, 'backup': False, 'launch_game': False, 'include_images': True, 'location_revision': self.revision})
        self.assertEqual(started.status_code, 202, started.json)
        self.check('Application', started.json)
        self.applications.begin.assert_called_once_with(1, self.project_id, self.identity, backup=False, launch_game=False, include_images=True, location_revision=self.revision)
        status = self.client.get(self.url + '/applications/' + self.identity)
        self.assertEqual(status.status_code, 200, status.json)
        self.check('Application', status.json)
        self.applications.status.assert_called_with(1, self.project_id, self.identity)
        response = self.client.get(self.url + '/applications/' + self.identity + '/events')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'text/event-stream')
        stream = response.get_data(as_text=True)
        response.close()
        self.assertIn(': heartbeat\n\n', stream)
        self.assertIn('no-store', response.headers['Cache-Control'])
        payloads = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith('data: ')]
        self.assertEqual(len(payloads), 1)
        self.check('Application', payloads[0])
        self.assertEqual(payloads[0]['state'], 'completed')
        self.applications.begin.assert_called_once()
        self.owner.select.assert_not_called()
        self.owner.launch.assert_not_called()
        completed = payloads[0]
        self.applications.begin.return_value = completed
        replay = self.command('/applications', {'operation_id': self.identity, 'backup': False, 'launch_game': False, 'include_images': True, 'location_revision': self.revision})
        self.assertEqual(replay.status_code, 200, replay.json)
        self.check('Application', replay.json)
        self.applications.begin.reset_mock()
        recovery = self.application | {'operation_id': uuid4().hex, 'kind': 'recover',
                                       'progress': {'phase': 'validating'}}
        self.applications.begin.return_value = recovery
        resumed = self.command('/recoveries', {'operation_id': recovery['operation_id'], 'location_revision': self.revision})
        self.assertEqual(resumed.status_code, 202, resumed.json)
        self.check('Application', resumed.json)
        self.applications.begin.assert_called_once_with(1, self.project_id, recovery['operation_id'], recover=True, location_revision=self.revision)
        def revoked(*_):
            raise ProjectError('forbidden', 'Revoked')
            yield
        self.applications.events.side_effect = revoked
        denied = self.client.get(self.url + '/applications/' + self.identity + '/events')
        self.assertIn('event: revoked', denied.get_data(as_text=True))
        denied.close()
        self.applications.status.side_effect = ProjectError('not_found', 'Foreign operation')
        missing = self.client.get(self.url + '/applications/' + self.identity)
        self.assertEqual(missing.status_code, 404, missing.json)
        self.check('Failure', missing.json)

    def test_application_commands_schema_and_local_boundary_reject_implicit_or_path_based_writes(self):
        for suffix, valid in (('/applications', {'operation_id': self.identity, 'backup': True, 'launch_game': False, 'include_images': True, 'location_revision': self.revision}),
                              ('/recoveries', {'operation_id': self.identity, 'location_revision': self.revision}),
                              ('/launches', {'operation_id': self.identity, 'location_revision': self.revision}),
                              ('/directory-selections', {'operation_id': self.identity})):
            invalid = [{}, [], None, valid | {'path': 'C:/game'}, valid | {'directory': 'C:/game'},
                       valid | {'exe': 'game.exe'}, valid | {'outputs': ['game.dat']},
                       valid | {'operation_id': 'A'*32}, valid | {'operation_id': 'a'*32+'\n'}]
            if suffix == '/applications':
                invalid += [{'operation_id': self.identity},
                            {key: value for key, value in valid.items() if key != 'launch_game'},
                            {key: value for key, value in valid.items() if key != 'include_images'}, *(
                    valid | {'include_images': value} for value in (1, 0, None, 'true', [], {})), *(
                    valid | {'backup': value} for value in (1, 0, None, 'true', [], {})), *(
                    valid | {'launch_game': value} for value in (1, 0, None, 'true', [], {}))]
            else:
                invalid += [valid | {'backup': True}, valid | {'include_images': False}]
            if suffix in {'/applications', '/recoveries', '/launches'}:
                invalid += [{name: item for name, item in valid.items() if name != 'location_revision'}, *(
                    valid | {'location_revision': value} for value in (None, True, 1, {}, '', 'A'*64, 'a'*63, 'a'*64+'\n'))]
            for values in invalid:
                with self.subTest(suffix=suffix, values=values):
                    rejected = self.client.post(self.url + suffix, data=json.dumps(values),
                                                content_type='application/json', headers=self.headers)
                    self.assertEqual(rejected.status_code, 400, rejected.json)
            for headers in ({}, {'Origin': 'http://evil.example'}, self.headers | {'Sec-Fetch-Site': 'cross-site'},
                            self.headers | {'Sec-Fetch-Site': 'same-site'}, self.headers | {'X-CSRF-Token': 'invalid'}):
                with self.subTest(suffix=suffix, headers=headers):
                    self.assertEqual(self.command(suffix, valid, headers=headers).status_code, 403)
            oversized = self.client.post(self.url + suffix, data=json.dumps(valid) + ' '*1025,
                                        content_type='application/json', headers=self.headers)
            self.assertEqual(oversized.status_code, 413, oversized.json)
        for suffix in ('/applications/' + self.identity, '/applications/' + self.identity + '/events'):
            self.assertEqual(self.client.get(self.url + suffix + '?path=bad').status_code, 400)
            self.assertEqual(self.client.get(self.url + suffix, data=b'bad').status_code, 400)
            self.assertEqual(self.client.get(self.url + suffix.replace(self.identity, 'A'*32)).status_code, 400)
        self.applications.begin.assert_not_called()
        self.applications.status.assert_not_called()
        self.owner.select_directory.assert_not_called()
        self.owner.launch.assert_not_called()
        # The previous API is removed, rather than kept as a second execution path.
        legacy = f'/api/v1/projects/{self.project_id}/local-game-launch'
        for suffix, method in (('', 'GET'), ('', 'DELETE'), ('/selections', 'POST'),
                               ('/launches', 'POST'), ('/operations/' + self.identity, 'GET')):
            self.assertEqual(self.client.open(legacy + suffix, method=method,
                                             headers=self.headers, json={}).status_code, 404)
        for schema, values in (
                ('Location', {'success': True, 'available': False, 'directory': {'name': 'private'},
                              'executable': None, 'application': None, 'revision': None}),
                ('Location', {'success': True, 'available': True, 'directory': {'name': 'game', 'path': 'C:/game'},
                              'executable': None, 'application': None, 'revision': None}),
                ('Operation', self.receipt | {'kind': 'folder', 'binding': {'filename': 'game.exe'}}),
                ('Application', self.application | {'progress': {'phase': 'exporting', 'path': 'C:/private'}}),
                ('Application', self.application | {'state': 'completed'})):
            with self.subTest(schema=schema, values=values), self.assertRaises(ValidationError):
                self.check(schema, values)
        self.check('ApplicationResult', {'status': 'none'})
        self.check('ApplicationResult', {'status': 'recovered', 'operationId': self.identity})

    def test_cancel_is_an_owned_explicit_empty_command_with_authoritative_terminal_receipts(self):
        suffix = '/applications/' + self.identity + '/cancel'
        pending = self.application | {'cancellation_requested': True}
        self.applications.cancel.return_value = pending
        response = self.command(suffix, {})
        self.assertEqual(response.status_code, 202, response.json)
        self.check('Application', response.json)
        self.applications.cancel.assert_called_once_with(1, self.project_id, self.identity)
        self.applications.cancel.reset_mock()
        for values in (None, [], {'operation_id': self.identity}, {'path': 'C:/game'}, {'cancel': True}):
            response = self.client.post(self.url + suffix, data=json.dumps(values),
                                        content_type='application/json', headers=self.headers)
            self.assertEqual(response.status_code, 400, response.json)
        for headers in ({}, {'Origin': 'https://evil.example'}, self.headers | {'X-CSRF-Token': 'invalid'},
                        self.headers | {'Sec-Fetch-Site': 'same-site'}):
            self.assertEqual(self.command(suffix, {}, headers=headers).status_code, 403)
        self.assertEqual(self.client.post(self.url + suffix, data='{}' + ' '*1025,
            content_type='application/json', headers=self.headers).status_code, 413)
        self.assertEqual(self.command(suffix + '?unsafe=1', {}).status_code, 400)
        self.assertEqual(self.command(suffix.replace(self.identity, 'A'*32), {}).status_code, 400)
        self.applications.cancel.assert_not_called()
        cancelled = pending | {'state': 'cancelled', 'progress': {'phase': 'cancelled'}}
        self.applications.cancel.return_value = cancelled
        response = self.command(suffix, {})
        self.assertEqual(response.status_code, 200, response.json)
        self.check('Application', response.json)
        self.assertEqual(response.json, cancelled)
        completed = self.application | {'state': 'completed', 'progress': {'phase': 'completed'},
            'result': {'status': 'completed', 'changed': 1, 'operationId': self.identity}}
        self.applications.cancel.return_value = completed
        self.assertEqual(self.command(suffix, {}).json, completed)
        self.applications.cancel.side_effect = ProjectError('not_found', 'Unknown owned operation')
        self.assertEqual(self.command(suffix, {}).status_code, 404)
        self.applications.begin.assert_not_called()
        self.owner.launch.assert_not_called()

    def test_requested_post_application_launch_has_a_separate_terminal_outcome(self):
        result = {'status': 'completed', 'operationId': self.identity, 'changed': 1, 'backup': True}
        receipt = self.application | {'launch_game': True, 'include_images': False, 'state': 'launching', 'result': result,
                                      'progress': {'phase': 'launching'}}
        self.applications.begin.return_value = receipt
        response = self.command('/applications', {'operation_id': self.identity, 'location_revision': self.revision,
                                                   'backup': True, 'launch_game': True, 'include_images': False})
        self.assertEqual(response.status_code, 202, response.json)
        self.check('Application', response.json)
        self.applications.begin.assert_called_once_with(1, self.project_id, self.identity,
            location_revision=self.revision, backup=True, launch_game=True, include_images=False)
        completed = receipt | {'state': 'completed', 'revision': 2, 'progress': {'phase': 'completed'},
            'launch': {'operation_id': uuid4().hex, 'state': 'failed',
                       'error': {'code': 'launch_failed', 'message': 'The game could not be started.'}}}
        self.applications.status.return_value = completed
        response = self.client.get(self.url + '/applications/' + self.identity)
        self.assertEqual(response.status_code, 200, response.json)
        self.check('Application', response.json)
        self.assertIsNone(response.json['error'])
        self.assertEqual(response.json['result'], result)
        self.assertEqual(response.json['launch']['state'], 'failed')
        self.owner.launch.assert_not_called()
        denied = self.command('/recoveries', {'operation_id': uuid4().hex, 'location_revision': self.revision,
                                              'launch_game': True})
        self.assertEqual(denied.status_code, 400, denied.json)

    def test_real_service_cancelled_selection_replay_and_sse_never_open_a_dialog_or_launch(self):
        from scriptneko.adapters.local_game_launcher import LocalGameLauncher
        picker, launcher = Mock(return_value=None), Mock()
        owner = LocalGameLauncher(self.runtime.paths.root / 'http-local-launch-fixture', supported=True,
            authorize=self.runtime.game_asset_projects.authorize, picker=picker, launcher=launcher,
            executor=self.runtime.executor(1))
        self.runtime.game_launcher = owner
        self.addCleanup(owner.stop)
        selected = self.command('/executable-selections')
        self.assertIn(selected.status_code, (200, 202), selected.json)
        deadline = monotonic() + 5
        while monotonic() < deadline:
            status = self.client.get(self.url + '/operations/' + self.identity)
            self.check('Operation', status.json)
            if status.json['state'] == 'cancelled':
                break
            sleep(.01)
        self.assertEqual(status.json['state'], 'cancelled', status.json)
        replay = self.command('/executable-selections')
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json, status.json)
        picker.assert_called_once_with(initial_directory=None, context=picker.capture_context.return_value)
        launcher.assert_not_called()
        events = self.client.get(self.url + '/operations/' + self.identity + '/events')
        data = events.get_data(as_text=True)
        events.close()
        self.assertIn('"state": "cancelled"', data)
        clear = self.client.delete(self.url + '/executable', json={}, headers=self.headers)
        self.assertEqual(clear.status_code, 200, clear.json)
        self.check('Location', clear.json)
        self.assertIsNone(clear.json['executable'])
