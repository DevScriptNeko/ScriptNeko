"""Independent synthetic regressions for package publication boundaries."""
from copy import deepcopy
from hashlib import sha256
from functools import partial
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from scriptneko.adapters.edit_export import EditExporter
from scriptneko.adapters.format_files import atomic_write
from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.adapters.persistence.sqlite import connect, mutation_boundary
from scriptneko.adapters.project_package_transfers import ProjectPackageTransfers
from scriptneko.project_packages import PackageError
from scriptneko.services.recipes import RecipeError, validate_content
import test_project_package_transfers as transfer_fixture
import test_project_package_extensions as extension_fixture
from test_project_packages import RECIPE


class ProjectPackageReviewTests(TestCase):
    def test_loaded_unrestored_plugin_does_not_block_retained_payload_reexport(self):
        fixture = extension_fixture.ProjectPackageExtensionTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        manager, context, _, _ = extension_fixture.portable_plugin(fixture.runtime, load=True)
        self.assertIsNone(manager.records['fixture']['state'].project_snapshot(fixture.project))
        identity = uuid4().hex
        fixture.service.export(99, fixture.project, {'operation_id': identity})
        fixture.executor.drain()
        operation = fixture.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        package = fixture.service.engine.preview(fixture.service.content(99, identity)[0])
        self.assertEqual(package.extensions, [fixture.envelope])
        self.assertEqual(package.extension_contexts[0]['source_project_id'], fixture.fixture.fixture.project)
        self.assertEqual(fixture.service.extensions(99, fixture.project)[0]['status'], 'inactive')
        context.project_transfer.import_data.assert_not_called()
        context.project_transfer.remap.assert_not_called()

    def test_optional_recipe_defaults_keep_imported_baseline_hash_current(self):
        fixture = transfer_fixture.package_fixture.ProjectPackagesTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.seed_complete()
        recipe = deepcopy(RECIPE)
        recipe.pop('description')  # Optional in the public recipe schema.
        normalized = validate_content(recipe)
        source_hash = sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        fixture.conn.execute('UPDATE document_baselines SET recipe_hash=?', (source_hash,))
        fixture.conn.commit()
        fixture.conn.execute('BEGIN')
        exported = fixture.engine.export(fixture.conn, fixture.project, fixture.root / 'optional-defaults.zip',
            project_root=fixture.folder, recipes={'fixture': recipe}, effective_prompt='Instructions')
        fixture.conn.rollback()
        package = fixture.engine.preview(exported.path)
        with TemporaryDirectory() as directory:
            runtime, _ = transfer_fixture.installation(Path(directory) / 'destination', source_recipe=True)
            mapping, files = runtime.recipe_store.plan_package(package.recipes, 'b' * 32)
            target = fixture.destination()
            fixture.engine.apply(target, package, project_id='optional-recipe', folder='OptionalRecipe', recipe_map=mapping)
            runtime.recipe_store.publish_package(files)
            published = runtime.recipe_store.get(mapping['fixture'])['template']
            imported_hash = target.execute('SELECT recipe_hash FROM document_baselines').fetchone()[0]
            self.assertEqual(imported_hash, sha256(json.dumps(published, sort_keys=True, ensure_ascii=False).encode()).hexdigest())

    def test_deduplicated_image_validates_every_declared_mime(self):
        fixture = transfer_fixture.package_fixture.ProjectPackagesTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.seed_complete()
        raw = transfer_fixture.package_fixture.PORTRAIT_BYTES
        fixture.conn.execute("UPDATE project_covers SET content=?,digest=?,mime='image/jpeg'", (raw, sha256(raw).hexdigest()))
        fixture.conn.commit()
        with self.assertRaises(PackageError) as rejected:
            fixture.export()
        self.assertEqual(rejected.exception.code, 'invalid')

    def test_background_export_holds_snapshot_boundary_through_output_publication(self):
        fixture = transfer_fixture.package_fixture.ProjectPackagesTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        source = fixture.folder / 'a.json'
        output = fixture.folder / 'output/a.json'
        original_output = output.read_bytes()
        rendered = b'{"translated":"new output"}'
        document = SimpleNamespace(raw=source.read_bytes(), diagnostics=[], digest=sha256(source.read_bytes()).hexdigest(),
            units=[SimpleNamespace(key='u' + str(identity), source='日本語') for identity in (10, 11, 12)])
        template = SimpleNamespace(read=lambda path: document, render=lambda base, values: rendered, recipe=RECIPE)
        templates = SimpleNamespace(get_template_for_file=lambda project_id, path: template)
        boundary = mutation_boundary(fixture.database)
        exporter = EditExporter(fixture.root, templates, partial(EditUnitOfWork, fixture.database), boundary=boundary)
        # The exporter expects its project directories below root. This fixture
        # owns Source directly, exactly as the production projects root does.
        entered, release = Event(), Event()
        failures = []

        def delayed_publication(path, content):
            if path == output:
                entered.set()
                if not release.wait(5):
                    raise RuntimeError('Synthetic publication wait timed out')
            return atomic_write(path, content)

        def publish():
            try:
                exporter.artifact(fixture.project, 'doc', publish=True)
            except Exception as error:
                failures.append(error)

        with patch('scriptneko.adapters.edit_export.atomic_write', delayed_publication):
            worker = Thread(target=publish)
            worker.start()
            try:
                self.assertTrue(entered.wait(5), failures)
                self.assertEqual(output.read_bytes(), original_output)
                acquired = boundary.acquire(blocking=False)
                if acquired:
                    boundary.release()
                self.assertFalse(acquired, 'Capture must wait for the committed projection to reach the filesystem')
            finally:
                release.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(failures, [])
        self.assertEqual(output.read_bytes(), rendered)
        with connect(fixture.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM export_artifacts').fetchone()[0], 1)

    def test_imported_recipes_cannot_make_catalogue_response_unreadable(self):
        with TemporaryDirectory() as directory:
            runtime, _ = transfer_fixture.installation(Path(directory) / 'destination')
            definitions = {}
            for index in range(40):
                name = 'description-' + str(index)
                definitions[name] = deepcopy(RECIPE) | {'name': name, 'description': 'x' * 60000}
            with self.assertRaises(RecipeError) as rejected:
                runtime.recipe_store.plan_package(definitions, 'a' * 32)
            self.assertEqual(rejected.exception.code, 'too_large')
            self.assertEqual(runtime.recipe_store.list(), [])

    def test_completed_receipt_preserves_published_recipes_after_project_deletion(self):
        fixture = transfer_fixture.ProjectPackageTransferTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        identity = fixture.uploaded()
        fixture.service.apply(99, identity, {})
        # A failure after the graph commit leaves the publication journal. The
        # project can subsequently be deleted while its recipe remains shared.
        with patch.object(fixture.destination.templates, 'load_definitions', side_effect=OSError('synthetic post-commit failure')):
            fixture.executor.drain()
        operation = fixture.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        journal = fixture.service._directory(identity) / 'publication.json'
        self.assertTrue(journal.exists())
        recipe_files = list(fixture.destination.recipe_store.directory.glob('recipe-*.json'))
        self.assertEqual(len(recipe_files), 1)
        with connect(fixture.destination.paths.database) as connection:
            # Emulate normal project retirement: no project row is visible to
            # recovery, and published definitions retain installation scope.
            connection.execute('PRAGMA foreign_keys=OFF')
            connection.execute('DELETE FROM projects WHERE id=?', (operation['result']['project_id'],))
            connection.commit()
        restarted = ProjectPackageTransfers(fixture.destination)
        restarted.recover()
        self.assertTrue(recipe_files[0].exists(), 'A durable completed receipt must prevent recipe rollback')
        self.assertEqual(fixture.service.get(99, identity)['status'], 'completed')

    def test_late_upload_part_update_cannot_regress_sealed_preview_progress(self):
        fixture = transfer_fixture.ProjectPackageTransferTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        raw, identity = fixture.exported(), uuid4().hex
        fixture.service.upload(99, dict(operation_id=identity, filename='synthetic.zip', size=len(raw)))
        entered, release = Event(), Event()
        original = fixture.service._update
        failures = []

        def delayed_update(operation_id, **values):
            if values.get('phase') == 'uploading':
                entered.set()
                if not release.wait(5):
                    raise RuntimeError('Synthetic upload wait timed out')
            return original(operation_id, **values)

        def upload_part():
            try:
                fixture.service.part(99, identity, 0, raw, sha256(raw).hexdigest())
            except Exception as error:
                failures.append(error)

        with patch.object(fixture.service, '_update', delayed_update):
            worker = Thread(target=upload_part)
            worker.start()
            self.assertTrue(entered.wait(5))
            # If the part update is correctly inside the operation lock,
            # validation must wait until the upload progress is committed.
            validator = Thread(target=lambda: fixture.service.validate(99, identity))
            validator.start()
            validator.join(0.1)
            if not validator.is_alive():
                fixture.executor.drain()
            release.set()
            worker.join(5)
            validator.join(5)
            fixture.executor.drain()
        self.assertFalse(worker.is_alive())
        self.assertFalse(validator.is_alive())
        self.assertEqual(failures, [])
        operation = fixture.service.get(99, identity)
        self.assertEqual(operation['status'], 'preview', operation)
        self.assertEqual(operation['phase'], 'preview', operation)
        self.assertEqual(operation['progress'], 50, operation)
