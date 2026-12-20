"""Recipe preparation cannot invert the package core/state/catalog lock order."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from plugin_manager import PluginManager
from scriptneko.adapters.project_recipes import ProjectRecipes
from scriptneko.adapters.recipe_storage import STORAGE_VERSION, atomic_write, encoded
from scriptneko.adapters.recipe_store import RecipeStore
from scriptneko.formats import FormatRegistry
from scriptneko.formats.json_format import JsonFormat
from scriptneko.services.recipes import RecipeError
import test_project_package_transfers as transfer_fixture
import test_project_packages as package_fixture


def definition(name='Prepared recipe'):
    return dict(schema_version=2, name=name, description='Prepared outside the catalog lock',
                file_extension='.json', template_type='json',
                config={'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}})


class RecipePackageSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.directory = self.root / 'recipes'
        self.directory.mkdir()
        (self.directory / '.recipe-store-version').write_bytes(f'{STORAGE_VERSION}\n'.encode('ascii'))
        self.store = RecipeStore(self.directory, FormatRegistry())
        self.authorize, self.reload = Mock(), Mock()

    def execute(self, command, prepare=None):
        return self.store.execute(command['recipe']['name'], 1, command, False,
                                  prepare or (lambda previous: deepcopy(command['recipe'])),
                                  self.authorize, self.reload)

    def command(self, recipe=None, revision=None):
        return dict(recipe=recipe or definition(), revision=revision, operation_id=uuid4().hex)

    def test_capture_completes_while_real_lazy_format_state_initialization_is_paused(self):
        fixture = package_fixture.ProjectPackagesTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        (fixture.root / 'projects').mkdir()
        fixture.folder.rename(fixture.root / 'projects' / 'Source')
        runtime, executor = transfer_fixture.installation(
            fixture.root, database=fixture.database, source_recipe=True)
        # This lock-order fixture exports a few synthetic bytes. Reserve its
        # actual bounded test capacity, keeping the real free-space guard.
        runtime.project_packages.engine.limits = replace(
            runtime.project_packages.engine.limits,
            max_bytes=64 * 1024 * 1024, max_compressed_bytes=64 * 1024 * 1024)
        plugin = fixture.root / 'plugins' / 'fixture'
        plugin.mkdir(parents=True)
        (plugin / 'plugin.json').write_text(json.dumps(dict(api_version=2, id='fixture',
            name='Fixture', version='1.0.0', min_sdk='2.5.0', enabled_by_default=True,
            capabilities=['formats'], formats=['fixture:json'])), encoding='utf-8')
        (plugin / 'plugin.py').write_text(
            'from scriptneko.formats.json_format import JsonFormat\n'
            'class Adapter(JsonFormat):\n'
            '    format_id = "fixture:json"\n'
            'def setup(context):\n'
            '    context.register_format(Adapter())\n', encoding='utf-8')
        # This disposable directory is also the writable install_root. Installed
        # code is disabled until the administrator explicitly enables it.
        runtime.plugins = PluginManager(fixture.root / 'plugins',
            data_root=fixture.root / 'plugin-state',
            config_getter=lambda: {'PLUGINS': {'fixture': {'enabled': True}}})
        self.addCleanup(runtime.plugins.shutdown)
        registry = FormatRegistry()
        registry.register(JsonFormat())
        runtime.plugins.register_formats(registry)
        runtime.recipe_store.registry = registry
        unloaded = definition('Unloaded plugin recipe') | {'template_type': 'fixture:json'}
        _, files = runtime.recipe_store.plan_package({unloaded['name']: unloaded}, uuid4().hex)
        runtime.recipe_store.publish_package(files)
        with patch.object(runtime.plugins, 'load', side_effect=AssertionError('Catalog reload loaded a lazy plugin')):
            runtime.templates = ProjectRecipes(catalog=Mock(), store=runtime.recipe_store)
            runtime.templates.load_definitions()
        self.assertIsNotNone(runtime.templates.get_template(unloaded['name']))
        self.assertTrue(runtime.plugins.records['fixture']['installed'])
        self.assertTrue(runtime.plugins.enabled('fixture'))
        self.assertIsNone(runtime.plugins.records['fixture']['context'])
        recipe = definition('Lazy plugin recipe') | {'template_type': 'fixture:json'}
        command = self.command(recipe)
        reached_initialize, release_initialize, abort_initialize = Event(), Event(), Event()
        state = runtime.plugins.records['fixture']['state']
        original_initialize = state.initialize

        def initialize(target, migrate):
            reached_initialize.set()
            if not release_initialize.wait(10) or abort_initialize.is_set():
                # Unwind the lazy loader if the regression deadlocks, so even a
                # failing test releases locks and its disposable installation.
                raise RuntimeError('Cancelled diagnostic lazy initialization')
            return original_initialize(target, migrate)

        def prepare(previous):
            registry.parse(recipe['template_type'], b'{"entries":[]}', recipe['config'])
            return recipe

        identity = uuid4().hex
        runtime.project_packages.export(1, fixture.project, dict(operation_id=identity))
        with patch.object(state, 'initialize', side_effect=initialize), ThreadPoolExecutor(max_workers=2) as pool:
            save = pool.submit(runtime.recipe_store.execute, recipe['name'], 1, command, False,
                               prepare, Mock(), runtime.templates.load_definitions)
            capture = None
            try:
                initialized = reached_initialize.wait(5)
                if not initialized and save.done():
                    save.result()  # Surface an early loader failure instead of hiding it behind the event timeout.
                self.assertTrue(initialized, 'Real format plugin did not enter state initialization')
                capture = pool.submit(executor.drain)
                capture.result(timeout=5)
                operation = runtime.project_packages.get(1, identity)
                self.assertEqual(operation['status'], 'completed', operation)
                self.assertFalse(save.done(), 'The delayed lazy loader resumed before capture completed')
                archive = runtime.project_packages.engine.preview(runtime.project_packages.content(1, identity)[0])
                self.assertEqual(set(archive.recipes), {'fixture'})
            finally:
                if capture is None or not capture.done():
                    abort_initialize.set()
                release_initialize.set()
            result = save.result(timeout=5)
        self.assertEqual(runtime.recipe_store.get(recipe['name'])['revision'], result['revision'])
        self.assertIsNotNone(runtime.templates.get_template(recipe['name']))
        self.assertEqual(state.project_snapshot(fixture.project), None)

    def test_concurrent_same_command_returns_one_receipt_and_replay_does_not_prepare(self):
        command = self.command()
        preparing, resume = Event(), Event()

        def prepare(previous):
            preparing.set()
            self.assertTrue(resume.wait(5))
            return deepcopy(command['recipe'])

        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.execute, command, prepare)
            try:
                self.assertTrue(preparing.wait(5))
                acknowledged = self.execute(command)
            finally:
                resume.set()
            self.assertEqual(first.result(timeout=5), acknowledged)
        self.assertEqual(len(list(self.directory.glob('*.json'))), 1)
        never_prepare = Mock(side_effect=AssertionError('Receipt replay parsed a sample'))
        self.assertEqual(self.execute(command, never_prepare), acknowledged)
        never_prepare.assert_not_called()
        changed = deepcopy(command)
        changed['recipe']['description'] = 'Other intent'
        with self.assertRaises(RecipeError) as failure:
            self.execute(changed, never_prepare)
        self.assertEqual(failure.exception.code, 'conflict')

    def test_complete_record_cas_rejects_changed_receipt_even_with_same_revision(self):
        created = self.execute(self.command())
        before = self.store.get('Prepared recipe')
        command = self.command(revision=created['revision'])
        preparing, resume = Event(), Event()

        def prepare(previous):
            previous['config']['mapping']['sources'] = [{'pointer': '/detached mutation'}]
            preparing.set()
            self.assertTrue(resume.wait(5))
            return deepcopy(command['recipe'])

        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.execute, command, prepare)
            try:
                self.assertTrue(preparing.wait(5))
                with self.store.lock:
                    path, record = self.store._scan()['Prepared recipe']
                    self.assertEqual(record['recipe'], before['template'])
                    record['receipt'] = dict(operation_id=uuid4().hex, fingerprint='a' * 64)
                    atomic_write(path, encoded(dict(storage_version=STORAGE_VERSION, record=record)))
                    changed_bytes = path.read_bytes()
            finally:
                resume.set()
            with self.assertRaises(RecipeError) as failure:
                pending.result(timeout=5)
        self.assertEqual(failure.exception.code, 'conflict')
        self.assertEqual(path.read_bytes(), changed_bytes)
        self.assertEqual(self.store.get('Prepared recipe'), before)

    def test_catalog_limit_is_rechecked_after_other_recipe_is_published(self):
        command = self.command()
        preparing, resume = Event(), Event()

        def prepare(previous):
            preparing.set()
            self.assertTrue(resume.wait(5))
            return command['recipe']

        with patch('scriptneko.adapters.recipe_store.MAX_FILES', 1), ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.execute, command, prepare)
            try:
                self.assertTrue(preparing.wait(5))
                winner = self.execute(self.command(definition('Concurrent winner')))
            finally:
                resume.set()
            with self.assertRaises(RecipeError) as failure:
                pending.result(timeout=5)
        self.assertEqual(failure.exception.code, 'too_large')
        self.assertEqual([item['name'] for item in self.store.list()], ['Concurrent winner'])
        self.assertEqual(self.store.get('Concurrent winner')['revision'], winner['revision'])

    def test_authorization_is_rechecked_after_preparation_before_publication(self):
        def prepare(previous):
            self.authorize.side_effect = RecipeError('forbidden', 'Actor was revoked during preparation')
            return definition()

        with self.assertRaises(RecipeError) as failure:
            self.execute(self.command(), prepare)
        self.assertEqual(failure.exception.code, 'forbidden')
        self.assertEqual(self.store.list(), [])
        self.reload.assert_not_called()


if __name__ == '__main__':
    unittest.main()
