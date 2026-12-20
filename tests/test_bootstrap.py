"""Application construction, imports, settings and migration without private data."""
from memory_fixture import seed_memory, suggest_memory
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import threading
from unittest.mock import patch
from scriptneko import create_app
from fixture_data import current_runtime
from scriptneko.bootstrap.settings import DataPaths, InstallationSettings
from scriptneko.bootstrap.migration import migrate_data

ROOT = Path(__file__).resolve().parents[1]


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='scriptneko ż ')
        self.root = Path(self.temp.name).resolve()
        self.addCleanup(self.cleanup_directory)

    def cleanup_directory(self):
        # Windows can retain a file briefly after a terminated child exits.
        # A bounded retry tolerates that delay but still fails on leaked resources.
        import time
        deadline = time.monotonic() + 3
        while True:
            try:
                self.temp.cleanup()
                return
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)

    def app(self, name):
        app = create_app(self.root / name, testing=True, environ={})
        self.addCleanup(app.extensions['scriptneko'].close)
        return app

    def test_package_recovery_waits_for_synchronous_startup_recovery(self):
        recovered = []

        def packages(service):
            # A recovered export may reserve the writer immediately. No later
            # startup recovery should still need that same installation writer.
            self.assertEqual(recovered, ['team', 'assistant'])
            self.assertTrue(hasattr(service.runtime, 'mcp_server'))
            self.assertIn('game_assets_v1.part', service.runtime.app.view_functions)
            recovered.append('packages')

        with patch('scriptneko.services.ai_team.AiTeam.recover',
                   side_effect=lambda **_: recovered.append('team')), \
             patch('scriptneko.services.ai_assistant.AiAssistant.recover',
                   side_effect=lambda **_: recovered.append('assistant')), \
             patch('scriptneko.adapters.project_package_transfers.ProjectPackageTransfers.recover',
                   autospec=True, side_effect=packages):
            self.app('package-startup')
        self.assertEqual(recovered, ['team', 'assistant', 'packages'])

    def test_recipe_migration_failure_prevents_start_and_releases_lease_for_retry(self):
        from scriptneko.adapters.recipe_storage import VERSION_FILE
        from scriptneko.adapters.persistence.recipe_definitions import upgrade_recipe
        from scriptneko.services.recipes import RecipeError
        from test_recipe_migration import recipe

        root = self.root / 'recipe-migration'
        recipes = root / 'game_templates'
        recipes.mkdir(parents=True)
        path = recipes / 'invalid.json'
        path.write_bytes(b'{broken')
        with self.assertRaises(RecipeError):
            create_app(root, testing=True, environ={})
        self.assertFalse((recipes / VERSION_FILE).exists())
        self.assertFalse((root / 'translator.db').exists())
        path.write_text(json.dumps(recipe()), encoding='utf-8')
        runtime = self.app('recipe-migration').extensions['scriptneko']
        self.assertEqual(runtime.recipe_store.get('First')['template'], upgrade_recipe(recipe()))
        runtime.close()
        before = path.read_bytes()
        restarted = self.app('recipe-migration').extensions['scriptneko']
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(restarted.recipe_store.list()), 1)

    def test_imports_do_not_write_open_database_or_start_work(self):
        code = r'''
import sys, threading
from pathlib import Path
def deny_thread(*a, **k): raise AssertionError('Thread started during import')
threading.Thread.start = deny_thread
def audit(event, args):
    if event in {'sqlite3.connect', 'subprocess.Popen', 'os.mkdir', 'os.remove', 'os.rename'}:
        raise AssertionError('Import side effect: ' + event)
    if event == 'open':
        mode, flags = args[1:3]
        if isinstance(mode, str) and any(c in mode for c in 'wax+'):
            raise AssertionError('Write during import')
        if isinstance(flags, int) and flags & (1 | 2 | 64 | 512):
            raise AssertionError('Write descriptor during import')
sys.addaudithook(audit)
import app, editor_bp, appearance, plugin_manager
import scriptneko.adapters.project_recipes, native_overlay
import scriptneko.sdk
import scriptneko.adapters.translation_jobs, scriptneko.adapters.translation_provider
import scriptneko.bootstrap.factory, scriptneko.bootstrap.cli, scriptneko.bootstrap.migration
sys.path.insert(0, sys.argv[1])
import test_plugin_app
sys.path.insert(0, str(Path(sys.argv[1]).parent))
import plugins.cloudflare_quick_tunnel.plugin
print('inert')
'''
        result = subprocess.run([sys.executable, '-B', '-c', code, str(ROOT / 'tests')], cwd=self.root,
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('inert', result.stdout)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_two_applications_isolate_database_plugins_caches_and_workers(self):
        from fixture_data import FixtureData
        first, second = self.app('pierwsza 日本語'), self.app('druga')
        a, b = first.extensions['scriptneko'], second.extensions['scriptneko']
        with self.assertRaises(RuntimeError):
            current_runtime()
        with a.context():
            with self.assertRaisesRegex(ValueError, 'synthetic nested failure'):
                with b.context():
                    self.assertIs(current_runtime(), b)
                    raise ValueError('synthetic nested failure')
            self.assertIs(current_runtime(), a)
        with self.assertRaises(RuntimeError):
            current_runtime()
        self.assertIsNot(a.plugins.records, b.plugins.records)
        self.assertIsNot(a.appearance, b.appearance)
        for runtime, text in ((a, 'first'), (b, 'second')):
            with runtime.context():
                FixtureData(runtime.paths.database).user('fixture', 'test-only-password', 'admin', None)
                runtime.projects.create(1, {'folder': 'Same', 'name': 'Same'})
                seed_memory('Same', 'Hello there', text)
                runtime.config.update({'UI_TEMPLATE': 'neko', 'default_project_prompt': text})
                runtime.hook_lookup.load_pairs = lambda folder, text=text: [dict(id=1, file_key='a', source_text='Hello there', target_text=text)]
                self.assertEqual(runtime.hook_lookup.translate('Same', 'Hello there')['result'], text)
                with patch.object(runtime.presence, 'connected', return_value=True):
                    runtime.presence.connect(text, {'csrf_token':text})
                self.assertIn(text,runtime.presence.sessions)
                runtime.plugins.load('example_quality')
        for runtime, text in ((a, 'first'), (b, 'second')):
            with runtime.context():
                self.assertEqual(suggest_memory('Same', 'HELLO THERE')[0]['target_text'], text)
                self.assertEqual(list(runtime.presence.sessions),[text])
                self.assertEqual(runtime.hook_lookup.translate('Same', 'Hello there')['result'], text)
                self.assertEqual(runtime.hook_lookup.snapshot('Same'), ((1,), 0))
                executor = runtime.executor(1)
                result = executor.submit(lambda: (current_runtime().config.get('default_project_prompt'), current_runtime().paths.database)).result(5)
                self.assertEqual(result, (text, runtime.paths.database))
        self.assertIsNot(a.plugins.load('example_quality'), b.plugins.load('example_quality'))
        a.close()
        self.assertEqual(second.test_client().get('/login').status_code, 200)
        self.assertFalse(b.plugins.closing)

    def test_start_stop_is_idempotent_and_closes_only_owned_handlers(self):
        runtime = self.app('lifecycle').extensions['scriptneko']
        runtime.start(); runtime.start()
        self.assertEqual(len(runtime.loggers), 2)
        thread = runtime.start_background(lambda: runtime.closing.wait(5))
        runtime.api_logger.info('synthetic marker')
        handlers = [h for _, h in runtime.loggers]
        runtime.close(); runtime.close()
        self.assertFalse(thread.is_alive())
        self.assertTrue(all(h.stream is None for h in handlers))
        self.assertIn('synthetic marker', runtime.paths.api_log.read_text())
        with self.assertRaises(RuntimeError):
            runtime.executor(1)

    def test_cli_environment_and_configuration_precedence(self):
        settings = InstallationSettings.resolve({'SERVER_PORT': 1001}, environ={'SCRIPTNEKO_PORT': '1002'}, port=1003)
        self.assertEqual(settings.port, 1003)
        self.assertEqual(InstallationSettings.resolve({'SERVER_PORT': 1001}, environ={'SCRIPTNEKO_PORT': '1002'}).port, 1002)
        self.assertEqual(InstallationSettings.resolve({'SERVER_PORT': 1001}, environ={}).port, 1001)
        self.assertEqual(DataPaths.select(self.root / 'cli', environ={'SCRIPTNEKO_DATA_DIR': str(self.root / 'env')}).root, self.root / 'cli')
        for port in (True, 0, 65536, 'nonsense'):
            with self.subTest(port=port), self.assertRaises(ValueError):
                InstallationSettings.resolve({}, port=port)

    def test_corrupt_project_and_invalid_installation_do_not_fall_back(self):
        root = self.root / 'broken'; root.mkdir()
        (root / 'config.json').write_text('{"max_parallel": -5}')
        with self.assertRaises(ValueError):
            create_app(root, environ={})
        self.assertEqual((root / 'config.json').read_text(), '{"max_parallel": -5}')
        (root / 'config.json').write_text('{}')
        (root / 'projects.json').write_text('{broken')
        with self.assertRaises(RuntimeError):
            create_app(root, environ={})
        self.assertEqual((root / 'projects.json').read_text(), '{broken')

    def test_migration_preserves_wal_content_and_source_and_rejects_merge(self):
        source = self.root / 'old ż'; source.mkdir()
        (source / 'projects/Empty').mkdir(parents=True)
        (source / 'config.json').write_text('{"system_message":"synthetic"}')
        with closing(sqlite3.connect(source / 'translator.db')) as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('CREATE TABLE sample (text TEXT)')
            conn.execute("INSERT INTO sample VALUES ('synthetic')"); conn.commit()
            before = {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}
            target = self.root / 'new 日本語'
            migrate_data(source, target)
            self.assertEqual(before, {p.name: p.read_bytes() for p in source.iterdir()
                                      if p.is_file() and p.name != '.scriptneko.lock'})
        with closing(sqlite3.connect(target / 'translator.db')) as conn:
            self.assertEqual(conn.execute('SELECT text FROM sample').fetchone()[0], 'synthetic')
        self.assertTrue((target / 'projects/Empty').is_dir())
        self.assertEqual(json.loads((target / 'MIGRATION.json').read_text())['version'], 1)
        with self.assertRaises(ValueError):
            migrate_data(source, target)
        with self.assertRaises(ValueError):
            migrate_data(source, source / 'nested')

    def test_failed_migration_never_publishes_partial_destination(self):
        source = self.root / 'old'; source.mkdir()
        (source / 'config.json').write_text('{}')
        with patch('scriptneko.bootstrap.migration.shutil.copy2', side_effect=OSError('synthetic failure')):
            with self.assertRaises(OSError):
                migrate_data(source, self.root / 'new')
        self.assertFalse((self.root / 'new').exists())
        self.assertEqual((source / 'config.json').read_text(), '{}')
        self.assertEqual(list(self.root.glob('.scriptneko-migration-*')), [])

    def test_launcher_help_does_not_initialize_data(self):
        directory = self.root / 'unused'
        result = subprocess.run([sys.executable, '-S', str(ROOT / 'app.py'), '--data-dir', str(directory), '--help'],
                                cwd=self.root, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--data-dir', result.stdout)
        self.assertFalse(directory.exists())

    def test_source_launcher_serves_login_from_selected_directory(self):
        import socket
        import time
        import urllib.request
        import urllib.error
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        directory = self.root / 'cli 日本語'
        log = self.root / 'fixture-server.log'
        with log.open('w', encoding='utf-8') as output:
            process = subprocess.Popen([sys.executable, '-B', str(ROOT / 'app.py'), '--no-browser',
                                        '--data-dir', str(directory), '--port', str(port)],
                                       cwd=self.root, stdout=output, stderr=output)
            try:
                # This is listener/HTML integration, not a startup benchmark.
                # The prior startup-aa source exceeded 30s under concurrent host load.
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail('Fixture server exited: ' + log.read_text(encoding='utf-8'))
                    try:
                        with urllib.request.urlopen(f'http://127.0.0.1:{port}/login', timeout=1) as response:
                            self.assertIn(b'csrf-token', response.read())
                        break
                    except (urllib.error.URLError, TimeoutError):
                        time.sleep(0.1)
                else:
                    self.fail('Fixture server did not start within 60 seconds; startup log:\n' +
                              log.read_text(encoding='utf-8'))
                self.assertTrue((directory / 'translator.db').exists())
                self.assertIn(f'ScriptNeko data directory: {directory}', log.read_text(encoding='utf-8'))
            finally:
                process.terminate()
                process.wait(timeout=10)

    def test_stuck_worker_does_not_tear_down_live_resources(self):
        app = self.app('slow')
        runtime = app.extensions['scriptneko']
        release = threading.Event()
        entered = threading.Event()
        def work():
            entered.set()
            release.wait(5)
        worker = runtime.executor(1).submit(work)
        self.assertTrue(entered.wait(2))
        try:
            with self.assertRaises(TimeoutError):
                runtime.close(timeout=0.01)
            self.assertFalse(runtime.closed)
            self.assertFalse(runtime.plugins.closing)
            self.assertEqual(app.test_client().get('/login').status_code, 503)
        finally:
            release.set()
            worker.result(2)
        runtime.close()
        self.assertTrue(runtime.closed)

    def test_import_direction_checker_rejects_new_backdoors(self):
        from tools.check_architecture import violations
        self.assertTrue(violations('src/scriptneko/services/edits.py', 'from db_mysql import editor_save'))
        self.assertTrue(violations('src/scriptneko/settings.py', 'from .runtime import current_runtime'))
        self.assertTrue(violations('editor_bp.py', 'import app'))
        self.assertTrue(violations('plugin_web.py', 'from plugin_manager import manager'))
        self.assertTrue(violations('tests/fixture.py', 'from scriptneko.runtime import scoped'))
        self.assertTrue(violations('tests/fixture.py', 'from scriptneko.runtime import current_runtime'))
        self.assertTrue(violations('src/scriptneko/bootstrap/factory.py', 'from legacy_web import LegacyWeb'))
        self.assertTrue(violations('tests/fixture.py', 'from scriptneko.adapters.persistence.projects import LegacyProjectCatalog'))
        self.assertTrue(violations('src/scriptneko/bootstrap/factory.py', 'import db_mysql'))

    def test_device_settings_require_explicit_legacy_import_and_scope_identity(self):
        from scriptneko.desktop.preferences import Preferences
        from scriptneko.settings import DeviceSettings
        from uuid import uuid4
        settings = {'geometry': '520x300+80+80', 'font_size': 19}
        legacy = self.root / 'legacy.json'
        legacy.write_text(json.dumps(settings))
        identity = dict(server_id=str(uuid4()), project_id=str(uuid4()), actor_id=1)
        first = Preferences(identity, root=self.root)
        self.assertEqual(first.load({}), {})
        first.import_legacy(legacy)
        self.assertEqual(first.load({}), settings)
        first.save({**settings, 'font_size': 25})
        with self.assertRaises(ValueError):
            first.import_legacy(legacy)
        self.assertEqual(Preferences(identity | {'project_name':'Renamed'}, root=self.root).path, first.path)
        second = Preferences(identity | {'server_id': str(uuid4())}, root=self.root)
        self.assertNotEqual(first.path, second.path)
        self.assertEqual(second.load({}), {})
        self.assertTrue(legacy.exists())
        with self.assertRaises(ValueError):
            DeviceSettings.parse({'text_opacity': 'broken'})
