"""Atomic, offline installation upgrade; no production data or network."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from config import Config
from plugin_manager import PluginManager
from scriptneko.bootstrap.configuration import VERSION_KEY, upgrade
from scriptneko.bootstrap.locking import DataDirectoryLock, DataDirectoryBusy
from scriptneko import create_app
from test_plugins import MemoryConfig
import test_plugins as fixtures


class ConfigurationUpgradeTests(unittest.TestCase):
    def test_v2_discards_folder_generations_once_and_keeps_project_generations_on_restart(self):
        original = self.write({VERSION_KEY:1, 'SECRET_KEY':'unchanged',
                              'LOCAL_DEVICE_GENERATIONS':{'old-folder-hash':'old-revocation'}})
        with patch('config.os.replace', side_effect=OSError('Interrupted publication')):
            with self.assertRaises(RuntimeError):
                Config(self.path)
        self.assertEqual(self.path.read_bytes(), original)
        current = Config(self.path)
        self.assertEqual(current.get(VERSION_KEY), 3)
        self.assertEqual(current.get('SECRET_KEY'), 'unchanged')
        self.assertNotIn('LOCAL_DEVICE_GENERATIONS', current.get_all())
        generations = {'a'*64:'new-project-generation'}
        current.update({'LOCAL_DEVICE_GENERATIONS':generations})
        self.assertEqual(Config(self.path).get('LOCAL_DEVICE_GENERATIONS'), generations)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'config.json'

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding='utf-8')
        return self.path.read_bytes()

    def test_complete_migration_restart_and_existing_values_win(self):
        values = dict(SECRET_KEY='persistent-secret', ADMIN_USERNAME='old-owner', ADMIN_PASSWORD='retired',
            DEEPSEEK_API_KEY=' first\n\nsecond ', ENABLE_KEY_ROTATION=False,
            GEMINI_API_KEY='obsolete-gemini', OPENAI_API_KEY='openai-secret',
            DISCORD_WEBHOOK_URL='obsolete-webhook', CLOUDFLARE_SITE_KEY='site', CLOUDFLARE_SECRET_KEY='turnstile-secret',
            PLUGINS={'gemini': {'enabled':False, 'settings':{'api_key':''}},
                     'discord': {'enabled':False, 'settings':{'webhook_url':''}},
                     'custom': {'settings_version':3, 'settings':{'owned':'keep'}}},
            PLUGIN_ADMIN_STATE={'deepseek': {'opaque':'preserve receipt'}},
            UI_TEMPLATE='neko', DEFAULT_TRANSLATION_PROVIDER='openai', LOCAL_DEVICE_GENERATIONS={'keep':'generation'})
        self.write(values)
        config = Config(self.path)
        result = config.get_all()
        self.assertEqual(result[VERSION_KEY], 3)
        self.assertEqual(result['SECRET_KEY'], values['SECRET_KEY'])
        self.assertEqual(result['PLUGINS']['deepseek']['settings'], {'api_key':['first','second'], 'rotate_keys':False})
        self.assertEqual(result['PLUGINS']['openai']['settings'], {'api_key':'openai-secret'})
        self.assertEqual(result['PLUGINS']['cloudflare_turnstile']['settings'], {'site_key':'site', 'secret_key':'turnstile-secret'})
        for pid in ('gemini','discord','custom'):
            self.assertEqual(result['PLUGINS'][pid], values['PLUGINS'][pid])
        for key in ('PLUGIN_ADMIN_STATE','UI_TEMPLATE','DEFAULT_TRANSLATION_PROVIDER'):
            self.assertEqual(result[key], values[key])
        self.assertNotIn('enabled', result['PLUGINS']['cloudflare_turnstile'])
        self.assertNotIn('ADMIN_PASSWORD', result)
        self.assertFalse(any(key.endswith('_API_KEY') for key in result))
        before = self.path.read_bytes()
        with patch.object(Config, 'save', side_effect=AssertionError('Restart must not rewrite')):
            self.assertEqual(Config(self.path).get_all(), result)
        self.assertEqual(self.path.read_bytes(), before)

    def test_empty_list_beats_old_key_and_namespaced_string_is_converted_once(self):
        for value, expected in [([], []), ('', []), (' one\n two ', ['one','two'])]:
            self.write({'DEEPSEEK_API_KEY':['old'], 'PLUGINS':{'deepseek':{'enabled':False,'settings':{'api_key':value}}}})
            result = Config(self.path).get_all()
            self.assertEqual(result['PLUGINS']['deepseek']['settings']['api_key'], expected)
            self.assertFalse(result['PLUGINS']['deepseek']['enabled'])

    def test_failed_atomic_publication_keeps_original_and_retry_migrates(self):
        before = self.write({'SECRET_KEY':'keep', 'DEEPSEEK_API_KEY':['private-key'], 'ADMIN_PASSWORD':'old'})
        with patch('config.os.replace', side_effect=OSError('synthetic failure')):
            with self.assertRaisesRegex(RuntimeError, 'configuration upgrade'):
                Config(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.glob('.config-*.tmp')), [])
        self.assertEqual(Config(self.path).get('PLUGINS')['deepseek']['settings']['api_key'], ['private-key'])

    def test_save_diagnostics_identify_failed_operation_without_exception_message(self):
        config = Config(self.path)
        original = self.path.read_bytes()
        for target, operation in [('config.json.dump', 'serialize'), ('config.os.fsync', 'fsync'),
                                  ('config.os.replace', 'replace')]:
            with self.subTest(operation=operation), patch(target, side_effect=PermissionError(13, 'private-key')):
                with self.assertLogs('config', level='WARNING') as messages:
                    self.assertFalse(config.save(config.get_all()))
                output = '\n'.join(messages.output)
                self.assertIn('operation=' + operation, output)
                self.assertIn('exception=PermissionError errno=13', output)
                self.assertNotIn('private-key', output)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertEqual(list(self.root.glob('.config-*.tmp')), [])

    def test_cleanup_error_does_not_hide_publication_failure(self):
        config = Config(self.path)
        original = self.path.read_bytes()
        with patch('config.os.replace', side_effect=PermissionError(13, 'private-key')), \
             patch('config.os.unlink', side_effect=PermissionError(13, 'private-path')):
            with self.assertLogs('config', level='WARNING') as messages:
                self.assertFalse(config.save(config.get_all()))
        output = '\n'.join(messages.output)
        self.assertIn('operation=replace', output)
        self.assertIn('operation=cleanup', output)
        self.assertNotIn('private-', output)
        self.assertEqual(self.path.read_bytes(), original)

    def test_invalid_or_future_data_is_never_rewritten(self):
        for data in ({VERSION_KEY:4}, {VERSION_KEY:True}, {VERSION_KEY:None}, {VERSION_KEY:-1},
                     {VERSION_KEY:1, 'GEMINI_API_KEY':'private'},
                     {'PLUGINS':{'deepseek':{'settings':None}}},
                     {'DEEPSEEK_API_KEY':[42]}, {'ENABLE_KEY_ROTATION':'false'},
                     {'CLOUDFLARE_SECRET_KEY':['private']}, {'BATCH_SIZE':0, 'GEMINI_API_KEY':'private'}):
            with self.subTest(keys=list(data)):
                before = self.write(data)
                with self.assertRaises(ValueError) as caught:
                    Config(self.path)
                self.assertNotIn('private', str(caught.exception))
                self.assertEqual(self.path.read_bytes(), before)
        for raw in ('{"PLUGINS":{},"PLUGINS":{}}', '{"value":NaN}'):
            self.path.write_text(raw)
            with self.assertRaises(RuntimeError): Config(self.path)
            self.assertEqual(self.path.read_text(), raw)

    def test_current_writes_cannot_restore_retired_fields_or_downgrade(self):
        config = Config(self.path)
        before = self.path.read_bytes()
        for data in ({'ADMIN_PASSWORD':''}, {'GEMINI_API_KEY':'private'}, {VERSION_KEY:0},
                     {'PLUGINS':{'unknown':{'enabled':'false'}}}):
            with self.assertRaises(ValueError): config.update(data)
            self.assertEqual(self.path.read_bytes(), before)

    def test_installation_lease_prevents_migration_by_second_server(self):
        before = self.write({'OPENAI_API_KEY':'private'})
        with DataDirectoryLock(self.root):
            with self.assertRaises(DataDirectoryBusy): create_app(self.root, environ={}, testing=True)
        self.assertEqual(self.path.read_bytes(), before)

    def test_turnstile_migration_keeps_protection_and_incomplete_config_fails_closed(self):
        for fields in ({'CLOUDFLARE_SITE_KEY':'site','CLOUDFLARE_SECRET_KEY':'private'},
                       {'CLOUDFLARE_SITE_KEY':'site'}):
            self.write(fields)
            config = Config(self.path)
            manager = PluginManager(config_getter=lambda: config)
            try:
                self.assertTrue(manager.enabled('cloudflare_turnstile'))
                self.assertFalse(manager.verify_challenges({}, '127.0.0.1'))
                html = str(manager.challenge_html())
                self.assertNotIn('private', html)
                self.assertTrue('challenge_cloudflare_turnstile' in html or 'unavailable' in html)
            finally: manager.shutdown()


class PluginSettingsUpgradeTests(unittest.TestCase):
    setUp = fixtures.RegistryTests.setUp
    plugin = fixtures.RegistryTests.plugin

    def test_manifest_rejects_legacy_mapping(self):
        self.plugin(settings={'key':{'type':'secret','legacy_key':'OLD'}})
        registry = PluginManager(self.root)
        self.assertNotIn('fixture', registry.records)
        self.assertTrue(registry.discovery_errors)

    def test_secret_list_is_strict_in_live_values_and_snapshots(self):
        self.plugin(settings={'keys':{'type':'secret_list','default':[]}})
        cfg = {'PLUGINS':{'fixture':{'settings':{'keys':'private'}}}}
        registry = PluginManager(self.root, lambda:cfg)
        for snapshot in (None, cfg):
            with self.assertRaises(ValueError) as caught: registry.settings('fixture', snapshot)
            self.assertNotIn('private', str(caught.exception))

    def test_versioned_plugin_migration_persists_once_and_snapshot_is_isolated(self):
        directory = self.plugin(settings_version=1)
        (directory/'plugin.py').write_text('''from scriptneko.sdk import TranslationResponse
calls = 0
def migrate(version, values):
    global calls
    calls += 1
    return {"api_key": values.pop("old_key", "")}
def setup(ctx):
    ctx.register_provider(lambda request, settings: TranslationResponse("a::ok"))
    ctx.migrate_settings(migrate)
''')
        config = MemoryConfig(PLUGINS={'fixture':{'settings':{'old_key':'private'}}})
        old = config.get_all()
        manager = PluginManager(self.root, lambda:config)
        self.addCleanup(manager.shutdown)
        self.assertEqual(manager.settings('fixture')['api_key'], 'private')
        after = config.get_all()
        self.assertEqual(after['PLUGINS']['fixture']['settings_version'], 1)
        callback = manager.load('fixture').settings_migration
        self.assertEqual(callback.__globals__['calls'], 1)
        spy = manager.load('fixture').settings_migration = Mock(side_effect=callback)
        self.assertEqual(manager.settings('fixture')['api_key'], 'private')
        spy.assert_not_called()
        snapshot = copy.deepcopy(old)
        self.assertEqual(manager.settings('fixture', snapshot)['api_key'], 'private')
        self.assertEqual(snapshot, old)
        self.assertEqual(config.get_all(), after)
        spy.assert_called_once()
        reopened = PluginManager(self.root, lambda:config)
        self.addCleanup(reopened.shutdown)
        self.assertEqual(reopened.settings('fixture')['api_key'], 'private')

    def test_pure_installation_upgrade_does_not_mutate_input(self):
        old = {'DEEPSEEK_API_KEY':'private', 'PLUGINS':{'deepseek':{'settings':{'model':'custom'}}}}
        before = copy.deepcopy(old)
        upgrade(old)
        self.assertEqual(old, before)
