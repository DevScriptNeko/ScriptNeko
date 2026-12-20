"""Migration transactions, version compatibility and trusted setup rollback."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from scriptneko.adapters.plugin_state import PluginState
from scriptneko.sdk import PluginError, PluginContext, TranslationRequest
from scriptneko.sdk.testing import exercise
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from test_plugins import MemoryConfig


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_concurrent_updates_are_not_lost_and_namespaces_do_not_overlap(self):
        state = PluginState(self.root / 'one')
        other = PluginState(self.root / 'two')
        state.initialize(1, lambda old, data: {'count': 0} | data)
        other.initialize(0, None)
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda _: state.transact('project:a', lambda data: {'count': data['count'] + 1}), range(30)))
        self.assertEqual(state.transact('project:a')['count'], 30)
        self.assertEqual(state.transact('project:b')['count'], 0)
        self.assertEqual(other.transact('project:a'), {})

    def test_all_project_migrations_rollback_and_can_resume_after_failure(self):
        state = PluginState(self.root)
        state.initialize(0, None)
        for key in ('a', 'b'):
            state.transact(key, lambda data, key=key: {'key': key})
        def fail(old, data):
            if data.get('key') == 'b':
                raise ValueError('synthetic migration failure')
            return data | {'new': True}
        with self.assertRaises(ValueError):
            state.initialize(1, fail)
        with closing(sqlite3.connect(self.root / 'state.sqlite3')) as conn:
            self.assertEqual({r[0] for r in conn.execute('SELECT version FROM state')}, {0})
        state.initialize(1, lambda old, data: data | {'new': True})
        self.assertTrue(state.transact('a')['new'])
        with self.assertRaises(PluginError):
            PluginState(self.root).initialize(0, None)

    def plugin(self, extra=None, source='def setup(context): pass'):
        directory = self.root / 'plugins/fixture'
        directory.mkdir(parents=True)
        manifest = {'id': 'fixture', 'name': 'Fixture', 'api_version': 2, 'version': '1.0.0', 'capabilities': [], **(extra or {})}
        (directory / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (directory / 'plugin.py').write_text(source, encoding='utf-8')
        return manifest

    def test_setup_failure_does_not_migrate_and_missing_dependency_is_actionable(self):
        self.plugin({'data_version': 1}, 'def setup(c):\n c.migrate_data(lambda old, data: {"migrated": True})\n raise ValueError("private")')
        registry = PluginManager(self.root / 'plugins', data_root=self.root / 'state')
        with self.assertRaises(PluginError):
            registry.load('fixture')
        self.assertFalse((self.root / 'state/fixture/state.sqlite3').exists())
        manifest = registry.records['fixture']['manifest']
        for patch in ({'min_sdk': '2.99.0'}, {'formats': ['other:format'], 'capabilities': ['formats']}):
            with self.assertRaises(ValueError):
                validate_manifest(manifest | patch)

    def test_settings_migrate_once_and_preserve_other_plugin_configuration(self):
        self.plugin({'settings_version': 1, 'settings': {'new': {'type': 'string', 'default': ''}}},
                    'def setup(c):\n c.migrate_settings(lambda old, data: {"new": data.get("old", "")})')
        config = MemoryConfig(PLUGINS={'fixture': {'settings': {'old': 'value'}}, 'other': {'enabled': False}})
        registry = PluginManager(self.root / 'plugins', lambda: config, self.root / 'state')
        registry.load('fixture')
        self.assertEqual(registry.settings('fixture'), {'new': 'value'})
        self.assertEqual(config['PLUGINS']['other'], {'enabled': False})
        self.assertEqual(config['PLUGINS']['fixture']['settings_version'], 1)
        registry.load('fixture').settings_migration = Mock(side_effect=AssertionError('Repeated migration'))
        registry.shutdown('fixture')
        registry.load('fixture')

    def test_json_integer_settings_version_survives_repeat_reads_and_restart(self):
        self.plugin({'enabled_by_default': True, 'settings_version': 1.0},
                    'def setup(c):\n c.migrate_settings(lambda old, data: data)')
        config = MemoryConfig()
        registry = PluginManager(self.root / 'plugins', lambda: config)
        self.addCleanup(registry.shutdown)
        self.assertEqual(registry.settings('fixture'), {})
        self.assertEqual(registry.settings('fixture'), {})
        entry = config['PLUGINS']['fixture']
        self.assertIs(type(entry['settings_version']), int)
        entry['settings_version'] = 1.0  # Previously published by migration.
        reopened = PluginManager(self.root / 'plugins', lambda: config)
        self.addCleanup(reopened.shutdown)
        reopened.load('fixture')
        self.assertEqual(reopened.settings('fixture'), {})
        for invalid in (True, -1, 0.5, 2):
            with self.subTest(version=invalid), self.assertRaises(PluginError):
                reopened.settings('fixture', {'PLUGINS': {'fixture': {'settings_version': invalid}}})

    def test_public_harness_blocks_network(self):
        import socket
        context = PluginContext('fixture')
        context.register_provider(lambda *args: socket.create_connection(('example.invalid', 443)))
        with self.assertRaisesRegex(AssertionError, 'Network disabled'):
            exercise(context, request=TranslationRequest('', '', '', '', ''))

    def test_start_is_lazy_and_repeated_after_disable_with_cleanup_after_last_call(self):
        self.plugin({'enabled_by_default': True})
        registry = PluginManager(self.root / 'plugins')
        context = registry.load('fixture')
        context.startup, context.shutdown = Mock(), Mock()
        context.startup.assert_not_called()
        for count in (1, 2):
            with registry.operation('fixture'):
                self.assertEqual(context.startup.call_count, count)
                registry.shutdown('fixture')
                self.assertEqual(context.shutdown.call_count, count - 1)
            self.assertEqual(context.shutdown.call_count, count)

    def test_missing_dependency_reports_package_without_executing_setup(self):
        self.plugin({'dependencies': {'scriptneko-nonexistent-fixture': '1.0.0'}}, 'raise AssertionError("must not import")')
        registry = PluginManager(self.root / 'plugins')
        with self.assertRaisesRegex(PluginError, 'scriptneko-nonexistent-fixture==1.0.0'):
            registry.load('fixture')

    def test_lifecycle_does_not_borrow_actor_and_failed_restart_is_cleaned_once(self):
        from scriptneko.sdk import Invocation
        from scriptneko.sdk._scope import current, invocation_scope
        self.plugin({'enabled_by_default': True})
        registry = PluginManager(self.root / 'plugins')
        context = registry.load('fixture')
        scopes = []
        context.startup = lambda: scopes.append(current.get())
        context.shutdown = Mock()
        with invocation_scope(Invocation(project_id='a'*32, actor_id=1)):
            with registry.operation('fixture'):
                pass
            registry.shutdown('fixture')
            context.startup = Mock(side_effect=ValueError('private startup failure'))
            with self.assertRaises(PluginError):
                with registry.operation('fixture'):
                    pass
            with self.assertRaises(PluginError):
                registry.load('fixture')
        self.assertEqual(scopes, [None])
        self.assertEqual(context.shutdown.call_count, 2)
        context.startup.assert_called_once()
