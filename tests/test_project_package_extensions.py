"""Explicit delayed portable extension activation and post-commit recovery."""
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from plugin_manager import PluginManager
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.sdk import PluginError
import test_plugin_app as host_fixture
import test_project_package_transfers as transfer_fixture
import test_sdk_project_transfer as sdk_fixture


def portable_plugin(runtime, *, enabled=True, load=False):
    directory = runtime.paths.root / 'portable-plugins/fixture'
    directory.mkdir(parents=True, exist_ok=True)
    manifest = dict(id='fixture', name='Portable fixture', version='1.0.0', api_version=2,
                    min_sdk='2.5.0', capabilities=[], enabled_by_default=True, data_version=1)
    (directory / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
    # This marker proves discovery/restore never imports a newly installed file.
    source = "from pathlib import Path\nPath(__file__).with_name('code-imported.marker').write_bytes(b'explicit load')\n" + sdk_fixture.SOURCE
    (directory / 'plugin.py').write_text(source, encoding='utf-8')
    config = {'PLUGINS': {'fixture': {'enabled': enabled}}}
    manager = PluginManager(directory.parent, lambda: config, runtime.paths.root / 'plugin-state')
    runtime.plugins = manager
    context = manager.load('fixture') if load else None
    if context:
        context.startup, context.provider = Mock(), Mock()
        context.actions['external'] = Mock()
        context.hooks['editor.after_save'] = [Mock()]
        handler = context.project_transfer
        context.project_transfer = replace(handler,
            validate=Mock(wraps=handler.validate), import_data=Mock(wraps=handler.import_data),
            remap=Mock(wraps=handler.remap))
    manager.load = Mock(side_effect=AssertionError('Transfer must never automatically load plugin code'))
    return manager, context, config, directory


def retained_row(runtime, project_id):
    with connect(runtime.paths.database) as connection:
        row = connection.execute('SELECT * FROM package_extension_payloads WHERE project_id=?', (project_id,)).fetchone()
        return dict(row)


class ProjectPackageExtensionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = transfer_fixture.ProjectPackageTransferTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.runtime, self.executor = self.fixture.destination, self.fixture.executor
        self.service = self.runtime.project_packages
        self.envelope = dict(plugin_id='fixture', plugin_version='0.9.0', data_version=1,
            data={'marks': [dict(document_id='doc', entry_id=10, note='doc and 10 are literal text')]})
        raw = self.fixture.fixture.export(extensions=[self.envelope]).path.read_bytes()
        identity = self.fixture.uploaded(raw)
        self.service.apply(99, identity, {})
        self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        self.project = operation['result']['project_id']
        self.assertEqual(self.service.extensions(99, self.project)[0]['status'], 'inactive')

    def assert_no_execution(self, manager, context=None):
        manager.load.assert_not_called()
        if context:
            context.startup.assert_not_called()
            context.provider.assert_not_called()
            context.actions['external'].assert_not_called()
            context.hooks['editor.after_save'][0].assert_not_called()

    def test_missing_disabled_and_newly_installed_unloaded_handlers_stay_inactive_until_explicit_registration(self):
        initial = retained_row(self.runtime, self.project)
        self.runtime.plugins.load = Mock(side_effect=AssertionError('Missing code must not execute'))
        response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['items'][0]['status'], 'inactive')
        self.assertEqual(response['warnings'], [{'code': 'plugin_missing', 'plugin_id': 'fixture'}])
        self.runtime.plugins.load.assert_not_called()
        manager, _, _, directory = portable_plugin(self.runtime)
        response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['items'][0]['status'], 'inactive')
        self.assertEqual(response['warnings'][0]['code'], 'plugin_handler_unavailable')
        self.assertFalse((directory / 'code-imported.marker').exists())
        self.assert_no_execution(manager)
        manager, context, config, _ = portable_plugin(self.runtime, enabled=False, load=True)
        response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['warnings'][0]['code'], 'plugin_disabled')
        config['PLUGINS']['fixture']['enabled'] = True
        response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['items'][0]['status'], 'active')
        self.assertEqual(response['warnings'], [])
        saved = retained_row(self.runtime, self.project)
        self.assertEqual(saved['envelope'], initial['envelope'])
        self.assertEqual(saved['context'], initial['context'])
        self.assert_no_execution(manager, context)

    def test_delayed_restore_uses_original_id_maps_and_replay_preserves_subsequent_native_work(self):
        manager, context, _, _ = portable_plugin(self.runtime, load=True)
        response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['items'][0]['status'], 'active')
        state = manager.records['fixture']['state']
        native = state.project_snapshot(self.project)['data']
        with connect(self.runtime.paths.database) as connection:
            entry = connection.execute('SELECT id,document_id FROM translator_editor_entries ORDER BY id').fetchone()
        self.assertEqual(native['marks'][0], dict(document_id=entry['document_id'], entry_id=entry['id'], note='doc and 10 are literal text'))
        call = context.project_transfer.remap.call_args.args[1]
        self.assertEqual(call.source_project_id, self.fixture.fixture.project)
        self.assertEqual(call.target_project_id, self.project)
        self.assertEqual(call.document_ids['doc'], entry['document_id'])
        self.assertEqual(call.entry_ids[10], entry['id'])
        self.assertTrue(call.row_ids['translator_tasks'])
        state.transact('project:' + self.project, lambda existing: existing | {'new_local_work': 'keep'})
        replay = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(replay, response)
        self.assertEqual(state.project_snapshot(self.project)['data']['new_local_work'], 'keep')
        context.project_transfer.import_data.assert_called_once()
        context.project_transfer.remap.assert_called_once()
        self.assert_no_execution(manager, context)

    def test_existing_native_scope_is_never_overwritten_and_pending_plan_remains_durable(self):
        manager, context, _, _ = portable_plugin(self.runtime, load=True)
        state = manager.records['fixture']['state']
        original = {'marks': [], 'existing_local_work': 'keep private content'}
        state.transact('project:' + self.project, lambda _: original)
        response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['items'][0]['status'], 'pending')
        self.assertEqual(state.project_snapshot(self.project)['data'], original)
        saved = retained_row(self.runtime, self.project)
        self.assertEqual(saved['status'], 'ready')
        self.assertEqual(saved['requires_apply'], 1)
        self.service.recover()
        self.assertEqual(state.project_snapshot(self.project)['data'], original)
        self.assertEqual(retained_row(self.runtime, self.project)['requires_apply'], 1)
        context.project_transfer.import_data.assert_called_once()
        self.assert_no_execution(manager, context)

    def test_publication_failure_is_pending_then_recovery_applies_saved_plan_without_callback_reexecution(self):
        manager, context, _, _ = portable_plugin(self.runtime, load=True)
        with patch.object(manager, 'publish_project_extensions', side_effect=PluginError('safe publication failure')):
            response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['items'][0]['status'], 'pending')
        self.assertIsNone(manager.records['fixture']['state'].project_snapshot(self.project))
        stored = json.loads(retained_row(self.runtime, self.project)['state'])
        # Simulate restart with installed metadata discovered but no Python
        # module/setup loaded. The host replays its already validated plan.
        restarted = PluginManager(manager.root, manager.config_getter, manager.data_root)
        restarted.load = Mock(side_effect=AssertionError('Recovery must not execute plugin setup'))
        self.runtime.plugins = restarted
        self.service.recover()
        self.assertEqual(self.service.extensions(99, self.project)[0]['status'], 'active')
        self.assertEqual(restarted.records['fixture']['state'].project_snapshot(self.project)['data'], stored['data'])
        self.assertIsNone(restarted.records['fixture']['context'])
        restarted.load.assert_not_called()
        context.project_transfer.import_data.assert_called_once()
        context.project_transfer.remap.assert_called_once()
        self.assert_no_execution(manager, context)

    def test_missing_plugin_reexport_and_second_import_compose_original_maps_for_later_activation(self):
        identity = uuid4().hex
        self.service.export(99, self.project, {'operation_id': identity})
        self.executor.drain()
        archive = self.service.content(99, identity)[0]
        checked = self.service.engine.preview(archive)
        self.assertEqual(checked.extensions, [self.envelope])
        self.assertEqual(checked.extension_contexts[0]['source_project_id'], self.fixture.fixture.project)
        second, executor = transfer_fixture.installation(self.fixture.destination.paths.root.parent / 'second')
        service = second.project_packages
        upload = uuid4().hex
        raw = archive.read_bytes()
        service.upload(99, dict(operation_id=upload, filename='again.zip', size=len(raw)))
        service.part(99, upload, 0, raw)
        service.validate(99, upload)
        executor.drain()
        service.apply(99, upload, {})
        executor.drain()
        operation = service.get(99, upload)
        self.assertEqual(operation['status'], 'completed', operation)
        project = operation['result']['project_id']
        self.assertEqual(service.extensions(99, project)[0]['status'], 'inactive')
        manager, context, _, _ = portable_plugin(second, load=True)
        service.restore_extensions(99, project, {'plugin_ids': ['fixture']})
        with connect(second.paths.database) as connection:
            entry = connection.execute('SELECT id,document_id FROM translator_editor_entries ORDER BY id').fetchone()
        native = manager.records['fixture']['state'].project_snapshot(project)['data']
        self.assertEqual(native['marks'][0]['entry_id'], entry['id'])
        self.assertEqual(native['marks'][0]['document_id'], entry['document_id'])
        remapping = context.project_transfer.remap.call_args.args[1]
        self.assertEqual(remapping.source_project_id, self.fixture.fixture.project)
        self.assertEqual(remapping.entry_ids[10], entry['id'])
        self.assertEqual(remapping.document_ids['doc'], entry['document_id'])
        self.assert_no_execution(manager, context)

    def test_crash_after_native_publication_before_core_flag_can_export_and_clone_without_losing_maps(self):
        manager, context, _, _ = portable_plugin(self.runtime, load=True)
        original = manager.publish_project_extensions
        def lost_acknowledgement(plans, project_id):
            original(plans, project_id)
            raise OSError('synthetic crash before core flag')
        with patch.object(manager, 'publish_project_extensions', side_effect=lost_acknowledgement):
            response = self.service.restore_extensions(99, self.project, {'plugin_ids': ['fixture']})
        self.assertEqual(response['items'][0]['status'], 'pending')
        self.assertIsNotNone(manager.records['fixture']['state'].project_snapshot(self.project))
        identity = uuid4().hex
        self.service.export(99, self.project, {'operation_id': identity})
        self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        archive = self.service.content(99, identity)[0]
        checked = self.service.engine.preview(archive)
        self.assertEqual(len(checked.extensions), 1)
        third, executor = transfer_fixture.installation(self.fixture.destination.paths.root.parent / 'third')
        third_manager, third_context, _, _ = portable_plugin(third, load=True)
        third_service = third.project_packages
        upload = uuid4().hex
        raw = archive.read_bytes()
        third_service.upload(99, dict(operation_id=upload, filename='again.zip', size=len(raw)))
        third_service.part(99, upload, 0, raw, sha256(raw).hexdigest())
        third_service.validate(99, upload)
        executor.drain()
        third_service.apply(99, upload, {})
        executor.drain()
        imported = third_service.get(99, upload)
        self.assertEqual(imported['status'], 'completed', imported)
        third_project = imported['result']['project_id']
        with connect(third.paths.database) as connection:
            entry = connection.execute('SELECT id,document_id FROM translator_editor_entries ORDER BY id').fetchone()
        native = third_manager.records['fixture']['state'].project_snapshot(third_project)['data']
        self.assertEqual(native['marks'][0]['document_id'], entry['document_id'])
        self.assertEqual(native['marks'][0]['entry_id'], entry['id'])
        self.assertEqual(native['marks'][0]['note'], 'doc and 10 are literal text')
        self.assert_no_execution(manager, context)
        self.assert_no_execution(third_manager, third_context)


class ProjectPackageExtensionHTTPTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.app = self.stack.enter_context(host_fixture.application_fixture())
        self.runtime = self.app.extensions['scriptneko']
        self.project = host_fixture.project_id()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        host_fixture.authenticate(self.admin)
        host_fixture.authenticate(self.member, admin=False)
        self.runtime.projects.assign(1, self.project, 2)
        context = dict(plugin_id='fixture', source_project_id='original-source', target_project_id=self.project,
            document_ids=[['old-document', 'current-document']], entry_ids=[[10, 20]], character_ids=[],
            revision_ids=[], version_ids=[], row_ids={})
        envelope = dict(plugin_id='fixture', plugin_version='0.9.0', data_version=1,
            data={'marks': [dict(document_id='old-document', entry_id=10, note='keep literal old-document')]})
        with connect(self.runtime.paths.database) as connection:
            connection.execute('INSERT INTO package_extension_payloads(project_id,plugin_id,envelope,status,state,context,requires_apply) VALUES (?,?,?,\'inactive\',NULL,?,0)',
                               (self.project, 'fixture', json.dumps(envelope), json.dumps(context)))
            connection.commit()
        self.url = '/api/v1/projects/' + self.project + '/packages/extensions'

    def test_read_and_explicit_restore_require_admin_and_csrf_without_exposing_plugin_payload(self):
        for client, expected in ((self.member, 403), (self.guest, 401)):
            self.assertEqual(client.get(self.url).status_code, expected)
            self.assertEqual(client.post(self.url, json={'plugin_ids': ['fixture']}).status_code, expected)
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.json['items'][0]['status'], 'inactive')
        self.assertNotIn('data', response.json['items'][0])
        rejected = self.admin.post(self.url, json={'plugin_ids': ['fixture']}, headers={'X-CSRF-Token': ''})
        self.assertEqual(rejected.status_code, 403)
        missing = self.admin.post(self.url, json={'plugin_ids': ['fixture']})
        self.assertEqual(missing.status_code, 200, missing.json)
        self.assertEqual(missing.json['warnings'][0]['code'], 'plugin_missing')

    def test_restore_after_explicit_plugin_registration_uses_retained_context_and_is_idempotent(self):
        manager, context, _, directory = portable_plugin(self.runtime)
        unregistered = self.admin.post(self.url, json={'plugin_ids': ['fixture']})
        self.assertEqual(unregistered.json['items'][0]['status'], 'inactive')
        self.assertFalse((directory / 'code-imported.marker').exists())
        manager.load.assert_not_called()
        manager, context, _, _ = portable_plugin(self.runtime, load=True)
        response = self.admin.post(self.url, json={'plugin_ids': ['fixture']})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['items'][0]['status'], 'active')
        native = manager.records['fixture']['state'].project_snapshot(self.project)['data']
        self.assertEqual(native['marks'][0]['document_id'], 'current-document')
        self.assertEqual(native['marks'][0]['entry_id'], 20)
        self.assertEqual(native['marks'][0]['note'], 'keep literal old-document')
        self.assertEqual(context.project_transfer.remap.call_args.args[1].source_project_id, 'original-source')
        replay = self.admin.post(self.url, json={'plugin_ids': ['fixture']})
        self.assertEqual(replay.json, response.json)
        context.project_transfer.import_data.assert_called_once()
        manager.load.assert_not_called()
        context.provider.assert_not_called()
        for body in ({'plugin_ids': ['fixture', 'fixture']}, {'plugin_ids': []}, {'plugin_ids': ['fixture'], 'project_id': 'foreign'}):
            self.assertEqual(self.admin.post(self.url, json=body).status_code, 400)


if __name__ == '__main__':
    unittest.main()
