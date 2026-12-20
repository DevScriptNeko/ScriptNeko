"""Explicit portable plugin content, detached validation and replay-safe scopes."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest.mock import Mock

from plugin_manager import PluginManager
from scriptneko.adapters.plugin_host import PluginHost
from scriptneko.adapters.plugin_state import PluginState
from scriptneko.sdk import Invocation, PluginContext, PluginError, ProjectTransferContext
from scriptneko.sdk._scope import current, invocation_scope
from scriptneko.sdk.project_transfer import project_json, validate_project_extension


SOURCE = '''
def export(state, context):
    return {'bookmarks': [dict(document_id=mark['document_id'], entry_id=mark['entry_id'], note=mark['note'])
                          for mark in state.get('marks', [])]}
def validate(version, data, context):
    key = 'marks' if version == 1 else 'bookmarks'
    if version not in (1, 2) or set(data) != {key} or type(data[key]) is not list:
        raise ValueError('private schema information')
    for mark in data[key]:
        if set(mark) != {'document_id', 'entry_id', 'note'} or type(mark['entry_id']) is not int:
            raise ValueError('private schema information')
def import_data(version, data, context):
    return {'marks': data['marks' if version == 1 else 'bookmarks'], 'imported': True}
def remap(state, context):
    for mark in state['marks']:
        mark['document_id'] = context.document_ids[mark['document_id']]
        mark['entry_id'] = context.entry_ids[mark['entry_id']]
    return state
def setup(context):
    context.migrate_data(lambda old, state: {'marks': []} | state)
    context.register_project_transfer(data_version=2, export=export, validate=validate,
                                      import_data=import_data, remap=remap)
'''


class ProjectTransferTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        directory = self.root / 'plugins/fixture'
        directory.mkdir(parents=True)
        self.manifest = {'id': 'fixture', 'name': 'Fixture', 'api_version': 2, 'min_sdk': '2.5.0',
                         'version': '1.0.0', 'capabilities': [], 'enabled_by_default': True, 'data_version': 1}
        (directory / 'plugin.json').write_text(json.dumps(self.manifest), encoding='utf-8')
        (directory / 'plugin.py').write_text(SOURCE, encoding='utf-8')
        # This writable fixture directory is the install_root, where code stays
        # disabled until explicitly enabled, regardless of enabled_by_default.
        self.manager = PluginManager(self.root / 'plugins', data_root=self.root / 'state',
            config_getter=lambda: {'PLUGINS': {'fixture': {'enabled': True}}})
        self.assertTrue(self.manager.records['fixture']['installed'])
        self.assertTrue(self.manager.enabled('fixture'))
        self.context = self.manager.load('fixture')
        self.state = self.manager.records['fixture']['state']
        self.source, self.target = 'a' * 32, 'b' * 32
        self.mark = {'document_id': 'old-document', 'entry_id': 11, 'note': 'old-document and 11 are literal text'}
        self.mapping = ProjectTransferContext(self.source, self.target,
            document_ids={'old-document': 'new-document'}, entry_ids={11: 22},
            character_ids={'old-character': 'new-character'},
            row_ids={'translator_comments': {3: 4}, 'translator_tasks': {7: 8}})

    def envelope(self, version=2):
        key = 'marks' if version == 1 else 'bookmarks'
        return {'plugin_id': 'fixture', 'plugin_version': '0.9.0', 'data_version': version,
                'data': {key: [dict(self.mark)]}}

    def test_explicit_content_excludes_installation_and_local_cache_without_guessing_keys(self):
        self.state.transact('installation', lambda _: {'api_key': 'installation-secret', 'marks': [dict(self.mark)]})
        self.state.transact('project:' + self.source, lambda _: {'marks': [dict(self.mark)],
                             'harmless_name': 'local-private-token', 'cache': {'access': 'private'}})
        result = self.manager.project_extensions(self.source)
        self.assertEqual(result, [self.envelope() | {'plugin_version': '1.0.0'}])
        self.assertNotIn('secret', json.dumps(result))
        self.assertNotIn('local-private-token', json.dumps(result))
        # A project text field is content even if its name/text resembles a credential.
        self.state.transact('project:' + self.source, lambda _: {'marks': [self.mark | {'note': 'api_key in story'}]})
        self.assertEqual(self.manager.project_extensions(self.source)[0]['data']['bookmarks'][0]['note'], 'api_key in story')

    def test_old_version_migrates_and_remaps_only_references_without_writing_preview(self):
        source = self.envelope(1)
        self.context.startup, self.context.shutdown = Mock(), Mock()
        self.context.actions['example'] = Mock()
        self.context.hooks['editor.after_save'] = [Mock()]
        scopes = []
        registration = self.context.project_transfer
        from dataclasses import replace
        def import_data(version, data, context):
            scopes.append((current.get(), context.source_plugin_version, context.target_plugin_version))
            return registration.import_data(version, data, context)
        self.context.project_transfer = replace(registration, import_data=import_data)
        with invocation_scope(Invocation(project_id=self.source, actor_id=1, surface='action', readonly=False)):
            plan = self.manager.prepare_project_extensions([source], self.mapping)
        self.assertEqual(scopes, [(None, '0.9.0', '1.0.0')])
        self.assertIsNone(self.state.project_snapshot(self.target))
        self.assertEqual(source, self.envelope(1))
        self.assertEqual(plan[0]['state']['marks'][0], self.mark | {'document_id': 'new-document', 'entry_id': 22})
        self.assertEqual(plan[0]['target_data_version'], 1)
        self.context.startup.assert_not_called()
        self.context.shutdown.assert_not_called()
        self.context.actions['example'].assert_not_called()
        self.context.hooks['editor.after_save'][0].assert_not_called()

    def test_new_scope_publication_is_exactly_repeatable_and_cannot_replace_live_state(self):
        plan = self.manager.prepare_project_extensions([self.envelope()], self.mapping)
        self.assertEqual(self.manager.publish_project_extensions(plan, self.target), ['fixture'])
        self.assertEqual(self.manager.publish_project_extensions(plan, self.target), ['fixture'])
        snapshot = self.state.project_snapshot(self.target)
        self.assertEqual(snapshot, {'version': 1, 'data': plan[0]['state']})
        self.state.transact('project:' + self.target, lambda state: state | {'new_local_work': True})
        with self.assertRaises(PluginError) as rejected:
            self.manager.publish_project_extensions(plan, self.target)
        self.assertEqual(rejected.exception.code, 'portable_extension_conflict')
        self.assertTrue(self.state.project_snapshot(self.target)['data']['new_local_work'])

    def test_missing_disabled_unloaded_and_newer_data_are_preserved_inactive_without_code_execution(self):
        self.manager.load = Mock(side_effect=AssertionError('package must not load code'))
        envelope = self.envelope()
        conditions = [(envelope | {'plugin_id': 'absent'}, 'plugin_missing'),
                      (envelope | {'data_version': 3}, 'plugin_data_version_newer')]
        for payload, code in conditions:
            plan = self.manager.prepare_project_extensions([payload], self.mapping)[0]
            self.assertEqual(plan['envelope'], payload)
            self.assertIsNone(plan['state'])
            self.assertEqual(plan['status'], 'inactive')
            self.assertEqual(plan['warnings'][0]['code'], code)
        self.manager.records['fixture']['context'] = None
        self.assertEqual(self.manager.prepare_project_extensions([envelope], self.mapping)[0]['warnings'][0]['code'], 'plugin_handler_unavailable')
        self.manager.records['fixture']['context'] = self.context
        self.manager.config_getter = lambda: {'PLUGINS': {'fixture': {'enabled': False}}}
        self.assertEqual(self.manager.prepare_project_extensions([envelope], self.mapping)[0]['warnings'][0]['code'], 'plugin_disabled')
        self.manager.load.assert_not_called()
        self.assertIsNone(self.state.project_snapshot(self.target))

    def test_nonempty_state_without_handler_or_orphan_plugin_is_an_explicit_export_error(self):
        self.state.transact('project:' + self.source, lambda _: {'unhandled': 'content'})
        self.context.project_transfer = None
        with self.assertRaises(PluginError) as rejected:
            self.manager.project_extensions(self.source)
        self.assertEqual(rejected.exception.code, 'portable_content_unhandled')
        self.state.transact('project:' + self.source, lambda _: {})
        orphan = PluginState(self.root / 'state/missing', boundary=self.manager.state_boundary)
        orphan.transact('project:' + self.source, lambda _: {'unhandled': 'content'})
        with self.assertRaises(PluginError) as rejected:
            self.manager.project_extensions(self.source)
        self.assertEqual(rejected.exception.code, 'portable_content_unhandled')

    def test_transfer_callbacks_cannot_borrow_active_host_storage_services(self):
        host = PluginHost(None, 'fixture', ['storage'], self.state)
        from dataclasses import replace
        self.context.project_transfer = replace(self.context.project_transfer,
            export=lambda state, context: host.storage.read())
        with invocation_scope(Invocation(project_id=self.source, actor_id=1, surface='action', readonly=False)):
            with self.assertRaises(PluginError) as rejected:
                self.manager.project_extensions(self.source)
        self.assertEqual(rejected.exception.code, 'portable_extension_invalid')
        self.assertIsNone(self.state.project_snapshot(self.source))

    def test_invalid_payload_async_callbacks_and_duplicate_registration_are_rejected(self):
        context = PluginContext('external')
        callbacks = dict(data_version=0, export=lambda state, ctx: {}, validate=lambda version, data, ctx: None,
                         import_data=lambda version, data, ctx: {}, remap=lambda state, ctx: state)
        async def asynchronous(*args):
            return {}
        with self.assertRaises(ValueError):
            context.register_project_transfer(**(callbacks | {'export': asynchronous}))
        context.register_project_transfer(**callbacks)
        with self.assertRaises(ValueError):
            context.register_project_transfer(**callbacks)
        for value in ({'x': float('nan')}, {'x': b'code'}, {1: 'not a string key'}, {'x': ('tuple',)}):
            with self.subTest(value=value), self.assertRaises(PluginError):
                project_json(value)
        with self.assertRaises(PluginError):
            validate_project_extension(self.envelope() | {'code': 'pass'})
        with self.assertRaises(PluginError):
            self.manager.prepare_project_extensions([self.envelope(), self.envelope()], self.mapping)
        with self.assertRaises(PluginError) as rejected:
            self.manager.prepare_project_extensions([self.envelope() | {'data': {'secret': 'private'}}], self.mapping)
        self.assertNotIn('private', str(rejected.exception))
        self.assertIsNone(self.state.project_snapshot(self.target))

    def test_maps_are_detached_immutable_and_all_core_row_categories_are_available(self):
        mappings = {'translator_comments': {3: 4}}
        context = ProjectTransferContext(self.source, self.target, row_ids=mappings)
        mappings['translator_comments'][3] = 99
        self.assertEqual(context.row_ids['translator_comments'][3], 4)
        with self.assertRaises(TypeError):
            context.row_ids['translator_comments'][3] = 5
        with self.assertRaises(TypeError):
            self.mapping.document_ids['old-document'] = 'changed'
        with self.assertRaises(ValueError):
            ProjectTransferContext(self.source, entry_ids={True: 1})

    def test_store_read_has_no_creation_and_boundaries_are_installation_scoped(self):
        untouched = PluginState(self.root / 'untouched')
        self.assertIsNone(untouched.project_snapshot(self.source))
        self.assertFalse(untouched.directory.exists())
        same = PluginManager(self.root / 'plugins', data_root=self.root / 'state')
        other = PluginManager(self.root / 'plugins', data_root=self.root / 'other-state')
        self.assertIs(same.state_boundary, self.manager.state_boundary)
        self.assertIsNot(other.state_boundary, self.manager.state_boundary)
        admitted, finished = threading.Event(), threading.Event()
        def update():
            admitted.set()
            same.records['fixture']['state'].transact('project:' + self.source, lambda _: {'later': True})
            finished.set()
        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.manager.project_transfer_boundary():
                future = executor.submit(update)
                self.assertTrue(admitted.wait(2))
                self.assertFalse(finished.wait(.05))
                self.assertIsNone(self.state.project_snapshot(self.source))
            future.result(timeout=2)
        self.assertTrue(finished.is_set())

    def test_changed_target_version_keeps_durable_plan_pending(self):
        plan = self.manager.prepare_project_extensions([self.envelope()], self.mapping)
        self.manager.records['fixture']['manifest']['version'] = '2.0.0'
        self.assertEqual(self.manager.publish_project_extensions(plan, self.target), [])
        self.assertIsNone(self.state.project_snapshot(self.target))

    def test_portable_registration_requires_declared_sdk_and_does_not_initialize_data_on_failure(self):
        directory = self.root / 'plugins/fixture'
        (directory / 'plugin.json').write_text(json.dumps(self.manifest | {'min_sdk': '2.4.0'}), encoding='utf-8')
        manager = PluginManager(self.root / 'plugins', data_root=self.root / 'other-state')
        with self.assertRaises(PluginError):
            manager.load('fixture')
        self.assertFalse((self.root / 'other-state/fixture/state.sqlite3').exists())


if __name__ == '__main__':
    unittest.main()
