"""Installation-local support evidence; all provider calls are fake."""
from concurrent.futures import Future
from copy import deepcopy
from functools import partial
from io import BytesIO
import json
import logging
from pathlib import Path
import socket
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import test_plugin_app as fixture
from jsonschema import Draft202012Validator
from scriptneko.adapters.persistence.support_diagnostics import SupportDiagnosticWork
from scriptneko.adapters.support_diagnostics import SupportChecks, DiagnosticCodes, redact
from scriptneko.services.support_diagnostics import SupportDiagnostics
from scriptneko.services.projects import ProjectError
from scriptneko.sdk import TranslationResponse, PluginError

BASE = '/api/v1/operations/support'


class ImmediateExecutor:
    def submit(self, function, *args):
        future = Future()
        try:
            future.set_result(function(*args))
        except BaseException as error:
            future.set_exception(error)
        return future


class DelayedExecutor:
    def __init__(self):
        self.pending = []

    def submit(self, function, *args):
        future = Future()
        self.pending.append((function, args, future))
        return future

    def run(self):
        function, args, future = self.pending.pop(0)
        try:
            future.set_result(function(*args))
        except BaseException as error:
            future.set_exception(error)
        return future


class SupportTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.now = 10000.
        self.checks = SupportChecks(self.runtime)
        self.addCleanup(self.checks.close)
        self.service = SupportDiagnostics(partial(SupportDiagnosticWork, self.runtime.paths.database),
            self.runtime.self_account, self.checks, ImmediateExecutor(), clock=lambda: self.now)
        self.runtime.support_diagnostics = self.service

    def command(self, *, translation=False, port=False, **changes):
        return dict(operation_id=uuid4().hex, checks=dict(local_port=port, translation=translation),
            provider='deepseek' if translation else '', confirm_cost=translation) | changes

    def credentials(self, client=None):
        with (client or self.client).session_transaction() as session:
            return session['user_id'], session['auth_stamp'], session['auth_session']

    def create(self, value=None):
        response = self.client.post(BASE + '/reports', json=value or self.command())
        self.assertEqual(response.status_code, 202, response.json)
        return response.json

    def read(self, result):
        response = self.client.get(BASE + '/reports/' + result['id'])
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def test_options_are_passive_and_discover_translation_plugins(self):
        with patch.object(self.runtime.plugins, 'generate') as generate, patch('socket.create_connection') as network:
            response = self.client.get(BASE)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertFalse(response.json['automatic_upload'])
            self.assertFalse(response.json['translation_default'])
            self.assertIn('deepseek', {row['id'] for row in response.json['providers']})
            generate.assert_not_called(); network.assert_not_called()

    def test_default_report_has_safe_database_checks_and_no_network(self):
        with patch.object(self.runtime.plugins, 'generate') as generate, patch('socket.create_connection') as network:
            result = self.read(self.create())
            self.assertEqual(result['state'], 'completed')
            report = result['report']
            self.assertEqual(report['checks']['database']['status'], 'passed')
            self.assertEqual(report['checks']['writable']['status'], 'passed')
            self.assertEqual(report['checks']['translation']['status'], 'skipped')
            self.assertEqual(report['checks']['external_access']['status'], 'unknown')
            generate.assert_not_called(); network.assert_not_called()
            self.assertEqual(list((self.runtime.paths.root / '.support-diagnostics').iterdir()), [])
            self.assertEqual(self.client.get(BASE).headers['Cache-Control'], 'no-store')

    def test_current_admin_precedes_body_and_query(self):
        anonymous = self.runtime.app.test_client()
        member = self.runtime.app.test_client(); fixture.authenticate(member, admin=False)
        for client, status in [(anonymous, 401), (member, 403)]:
            for path in [BASE, BASE + '/reports/' + 'a' * 32, BASE + '/reports/' + 'a' * 32 + '/download']:
                self.assertEqual(client.get(path).status_code, status)
            self.assertEqual(client.post(BASE + '/reports', data='x' * 20000, content_type='application/json').status_code, status)
        fixture.data().account_role(1, 'translator')
        self.assertEqual(self.client.get(BASE).status_code, 403)

    def test_owner_and_expired_session_cannot_read_report(self):
        result = self.create()
        fixture.data().account_role(2, 'admin')
        other = self.runtime.app.test_client(); fixture.authenticate(other, admin=False)
        self.assertEqual(other.get(BASE + '/reports/' + result['id']).status_code, 404)
        self.client.post('/api/v1/session/logout', json={})
        self.assertEqual(self.client.get(BASE + '/reports/' + result['id']).status_code, 401)

    def test_strict_shapes_cost_confirmation_and_csrf(self):
        values = [None, [], {}, self.command(checks={'local_port': True}), self.command(extra=1),
                  self.command(provider='deepseek'), self.command(confirm_cost=True),
                  self.command(translation=True, confirm_cost=False), self.command(translation=True, provider='missing')]
        with patch.object(self.runtime.plugins, 'generate') as generate:
            for value in values:
                response = self.client.post(BASE + '/reports', json=value)
                self.assertIn(response.status_code, (400, 409), response.json)
            generate.assert_not_called()
        self.assertEqual(self.client.post(BASE + '/reports', json=self.command(), headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        self.assertEqual(self.client.get(BASE + '?arbitrary=http://example.com').status_code, 400)
        self.assertEqual(self.client.post(BASE + '/reports', data='x' * 20000, content_type='application/json').status_code, 413)

    def test_synthetic_provider_uses_canonical_contract_and_no_user_content(self):
        self.runtime.config.update({'technical_prompt': 'PRIVATE_TECHNICAL_PROMPT', 'default_project_prompt': 'PRIVATE_GAME_PROMPT'})
        with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse('diagnostic_line::Cześć.', 17)) as generate:
            result = self.read(self.create(self.command(translation=True)))['report']
            self.assertEqual(result['checks']['translation']['status'], 'passed')
            self.assertEqual(result['checks']['translation']['reported_tokens'], 17)
            self.assertEqual(generate.call_count, 1)
            provider, request, config = generate.call_args.args
            self.assertEqual(provider, 'deepseek')
            self.assertEqual(request.user, 'diagnostic_line::NEUTRAL_CONTEXT::Hello.')
            self.assertEqual((request.source_locale, request.target_locale), ('en', 'pl'))
            self.assertEqual(request.timeout, 30)
            self.assertEqual(request.surface, 'support_diagnostics')
            self.assertIsNone(request.project_id)
            self.assertEqual(config['MAX_RETRIES'], 0)
            self.assertIn('HOST TRANSLATION CONTRACT', request.system)
            self.assertNotIn('PRIVATE_', request.system)
            self.assertNotIn('Cześć.', json.dumps(result))

    def test_paid_operation_receipt_survives_lost_ack_and_restart(self):
        value = self.command(translation=True)
        with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse('diagnostic_line::Cześć.')) as generate:
            first = self.create(value)
            second = self.create(value)
            self.assertEqual(first['id'], second['id'])
            restarted = SupportDiagnostics(partial(SupportDiagnosticWork, self.runtime.paths.database),
                self.runtime.self_account, self.checks, ImmediateExecutor(), clock=lambda: self.now)
            restarted.recover(); self.runtime.support_diagnostics = restarted
            self.assertEqual(self.create(value)['id'], first['id'])
            self.assertEqual(generate.call_count, 1)
            changed = deepcopy(value); changed['checks']['local_port'] = True
            self.assertEqual(self.client.post(BASE + '/reports', json=changed).status_code, 409)

    def test_expired_paid_receipt_blocks_replay_and_erases_content(self):
        value = self.command(translation=True)
        with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse('diagnostic_line::Cześć.')) as generate:
            first = self.create(value)
            self.now += 3601
            self.assertEqual(self.client.get(BASE + '/reports/' + first['id']).status_code, 404)
            self.assertEqual(self.client.post(BASE + '/reports', json=value).status_code, 410)
            self.assertEqual(generate.call_count, 1)
            with self.service.work() as work:
                row = work.diagnostics.by_operation(1, value['operation_id'])
                self.assertIsNone(row['report'])
                self.assertEqual(row['costly'], 1)

    def test_worker_capacity_and_recovery_never_repeat_paid_request(self):
        executor = DelayedExecutor(); self.service.executor = executor
        value = self.command(translation=True)
        first = self.create(value)
        self.assertEqual(self.client.post(BASE + '/reports', json=self.command()).status_code, 429)
        self.assertEqual(self.create(value)['id'], first['id'])
        with self.service.work() as work:
            row = work.diagnostics.by_operation(1, value['operation_id'])
            self.assertEqual(row['state'], 'running')
        # A new service only arises after the previous process was stopped.
        self.service.recover()
        with patch.object(self.runtime.plugins, 'generate') as generate:
            self.assertEqual(self.create(value)['state'], 'interrupted')
            generate.assert_not_called()

    def test_permission_revoked_before_dispatch_skips_provider(self):
        executor = DelayedExecutor(); self.service.executor = executor
        first = self.create(self.command(translation=True))
        fixture.data().account_role(1, 'translator')
        with patch.object(self.runtime.plugins, 'generate') as generate:
            executor.run(); generate.assert_not_called()
        fixture.data().account_role(1, 'admin')
        self.assertEqual(self.read(first)['state'], 'failed')

    def test_provider_failure_never_reflects_exception_or_retries(self):
        failure = PluginError('sk-SENSITIVE0123456789 C:\\Users\\private\\source.txt cookie=private', uncertain=True)
        with patch.object(self.runtime.plugins, 'generate', side_effect=failure) as generate:
            report = self.read(self.create(self.command(translation=True)))['report']
            self.assertEqual(report['checks']['translation']['status'], 'failed')
            self.assertEqual(report['checks']['translation']['outcome'], 'uncertain')
            self.assertNotIn('SENSITIVE', json.dumps(report))
            self.assertNotIn('private', json.dumps(report))
            self.assertEqual(generate.call_count, 1)

    def test_malformed_or_large_provider_reply_fails_without_content(self):
        for reply in ['not a row', 'diagnostic_line::' + 'PRIVATE_' * 10000]:
            with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse(reply)):
                report = self.read(self.create(self.command(translation=True)))['report']
                self.assertEqual(report['checks']['translation']['status'], 'failed')
                self.assertNotIn('PRIVATE_', json.dumps(report))

    def test_optional_local_check_only_connects_to_own_loopback_port(self):
        with patch('socket.create_connection') as connect:
            report = self.read(self.create(self.command(port=True)))['report']
            connect.assert_called_once_with(('127.0.0.1', self.runtime.settings.port), timeout=2)
            self.assertEqual(report['checks']['local_port']['status'], 'passed')
            self.assertEqual(report['checks']['external_access']['status'], 'unknown')
        with patch('socket.create_connection', side_effect=socket.timeout):
            report = self.read(self.create(self.command(port=True)))['report']
            self.assertEqual(report['checks']['local_port']['code'], 'loopback_port_unreachable')

    def test_zip_is_allowlisted_and_privacy_masks_known_secrets(self):
        self.runtime.config.update({'PRIVATE_API_KEY': 'SYNTHETIC_SECRET_VALUE'})
        self.runtime.paths.api_log.write_text('PRIVATE_RAW_LOG PRIVATE_GAME_TEXT PRIVATE_COOKIE')
        self.runtime.paths.error_log.write_text('PRIVATE_ERROR_TRACE')
        self.checks.codes.emit(logging.LogRecord('fixture', logging.ERROR, '', 0,
            '{"event":"supervisor_error","secret":"SYNTHETIC_SECRET_VALUE"}', (), None))
        result = self.create()
        response = self.client.get(BASE + '/reports/' + result['id'] + '/download')
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.data)) as archive:
            self.assertEqual(set(archive.namelist()), {'report.json', 'README.txt'})
            report = json.loads(archive.read('report.json'))
            output = archive.read('report.json').decode()
            for private in ['SYNTHETIC_SECRET_VALUE', 'PRIVATE_RAW_LOG', 'PRIVATE_GAME_TEXT', 'PRIVATE_COOKIE', 'PRIVATE_ERROR_TRACE',
                            str(self.runtime.paths.root), 'fixture-admin', 'fixture-only-password', 'legacy-test-key']:
                self.assertNotIn(private, output)
            self.assertEqual(report['recent_error_codes'][0]['code'], 'supervisor_error')
            self.assertFalse(report['privacy']['automatic_upload'])

    def test_migration_ledger_failure_contains_no_database_labels(self):
        with self.service.work(write=True) as work:
            work.connection.execute("UPDATE schema_migrations SET name='PRIVATE_SQL_TEXT' WHERE version=1")
            work.commit()
        report = self.read(self.create())['report']
        self.assertEqual(report['checks']['database']['migration_ledger'], 'failed')
        self.assertNotIn('PRIVATE_SQL_TEXT', json.dumps(report))

    def test_write_probe_rejects_redirected_directory(self):
        directory = self.runtime.paths.root / '.support-diagnostics'
        outside = self.runtime.paths.root / 'elsewhere'; outside.mkdir()
        # Windows installations need no symlink privilege to exercise rejection
        # of the redirected-path marker; no filesystem mutation is performed.
        with patch.object(Path, 'is_symlink', autospec=True, side_effect=lambda value: value == directory):
            self.assertEqual(self.checks._writable()['code'], 'diagnostic_path_redirected')
        self.assertEqual(list(outside.iterdir()), [])

    def test_recorded_codes_are_finite_and_exclude_arbitrary_messages(self):
        codes = DiagnosticCodes(clock=lambda: 500.)
        for index in range(60):
            codes.emit(logging.LogRecord('fixture', logging.ERROR, '', 0, 'supervisor_error', (), None))
        codes.emit(logging.LogRecord('fixture', logging.ERROR, '', 0, 'PRIVATE_RAW_EXCEPTION', (), None))
        codes.emit(logging.LogRecord('fixture', logging.ERROR, '', 0, '{"event":"PRIVATE_EVENT"}', (), None))
        self.assertEqual(len(codes.snapshot()), 50)
        self.assertNotIn('PRIVATE_', json.dumps(codes.snapshot()))

    def test_masks_synthetic_keys_paths_addresses_and_known_values(self):
        result = redact({'example': 'sk-abcdef0123456789 C:\\Users\\private\\file.txt 192.168.20.1 person@example.com VALUE_TO_MASK'}, ['VALUE_TO_MASK'])
        self.assertEqual(result['example'].count('[redacted]'), 5)

    def test_unknown_length_body_has_same_finite_limit_after_authorization(self):
        response = self.client.open(BASE + '/reports', method='POST', input_stream=BytesIO(b' ' * 17000),
            content_type='application/json', environ_overrides={'CONTENT_LENGTH': '', 'wsgi.input_terminated': True})
        self.assertEqual(response.status_code, 413)

    def test_admin_revoked_during_passive_checks_prevents_paid_dispatch(self):
        original = self.checks._database
        def revoke():
            result = original()
            fixture.data().account_role(1, 'translator')
            return result
        with patch.object(self.checks, '_database', side_effect=revoke), patch.object(self.runtime.plugins, 'generate') as generate:
            first = self.create(self.command(translation=True))
            generate.assert_not_called()
        fixture.data().account_role(1, 'admin')
        self.assertEqual(self.read(first)['report']['checks']['translation']['code'], 'authorization_changed')

    def test_shutdown_before_paid_dispatch_prevents_call_and_handler_closes(self):
        original = self.checks._database
        def stopping():
            result = original(); self.runtime.closing.set(); return result
        with patch.object(self.checks, '_database', side_effect=stopping), patch.object(self.runtime.plugins, 'generate') as generate:
            first = self.create(self.command(translation=True))
            generate.assert_not_called()
        self.runtime.closing.clear()
        self.assertEqual(self.read(first)['report']['checks']['translation']['code'], 'cancelled')
        self.service.close()
        self.assertNotIn(self.checks.codes, self.runtime.error_logger.handlers)

    def test_openapi_success_responses_match_the_canonical_contract(self):
        specification = json.loads((fixture.ROOT / 'schemas/support-diagnostics.openapi.json').read_text())
        def check(name, result):
            schema = {'$ref': '#/components/schemas/' + name, 'components': specification['components']}
            self.assertEqual(list(Draft202012Validator(schema).iter_errors(result)), [])
        check('Options', self.client.get(BASE).json)
        created = self.create()
        check('Receipt', created)
        check('Receipt', self.read(created))

    def test_ai_module_metadata_and_fixed_worker_error_codes_reveal_no_chat_content(self):
        self.runtime.config.update({'AI_CHAT_ENABLED': True})
        for code in ('ai_team_worker_error', 'ai_assistant_worker_error'):
            self.runtime.error_logger.error(json.dumps({'event': code, 'private': 'PRIVATE_CHAT_AND_GAME_TEXT'}))
        report = self.read(self.create())['report']
        self.assertTrue(report['deployment']['ai_chat_enabled'])
        self.assertEqual(report['modules'], {'ai_team_worker_available': True, 'ai_assistant_worker_available': True, 'image_edit_worker_available': True, 'graphics': {'status': 'passed', 'assets': 0, 'versions': 0, 'retained_bytes': 0, 'enabled_projects': 0}})
        self.assertEqual({row['code'] for row in report['recent_error_codes']}, {'ai_team_worker_error', 'ai_assistant_worker_error'})
        self.assertNotIn('PRIVATE_CHAT_AND_GAME_TEXT', json.dumps(report))
