"""Complete native ZIP transfer, two-directory publication and recovery."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from scriptneko.adapters.game_asset_projects import GameAssetProjects, _atomic
from scriptneko.adapters.game_asset_exports import GameAssetExports
from scriptneko.adapters.native_package_bridge import OWNER_FILE as NATIVE_OWNER
from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.adapters.persistence.sqlite import Connection, UnitOfWork, connect
from scriptneko.adapters.project_package_transfers import ProjectPackageTransfers
from scriptneko.adapters.recipe_storage import STORAGE_VERSION, digest, encoded
from scriptneko.game_assets.workspace import inspect_sources, load_workspace
from scriptneko.project_packages.archive import strict_json
from tests import test_native_game_asset_packages as native_fixture
from tests import test_project_package_transfers as transfer_fixture


class ProjectWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.projects = ProjectsRepository(self.connection)
        return self


class NativePackageBridgeTests(TestCase):
    def setUp(self):
        self.fixture = native_fixture.NativePackageTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        source = self.fixture.fixture
        projects = source.root / 'projects'
        projects.mkdir()
        source.folder.rename(projects / 'Source')
        source.folder = projects / 'Source'
        self.source, self.source_executor = transfer_fixture.installation(
            source.root, database=source.database, source_recipe=True)
        recipe = deepcopy(self.fixture.recipes['native'])
        record = dict(name=recipe['name'], revision=digest(recipe), deleted=False,
                      recipe=recipe, creations=[], receipt=None)
        (self.source.recipe_store.directory / 'native.json').write_bytes(
            encoded(dict(storage_version=STORAGE_VERSION, record=record)))
        self.attach_native(self.source)
        baseline = self.source.game_asset_projects._directory(self.fixture.old_import)
        baseline.mkdir()
        shutil.copytree(self.fixture.workspace.root, baseline / 'workspace')
        _atomic(baseline / 'publication.json', self.fixture.publication)
        with connect(source.database) as connection:
            project = ProjectsRepository(connection).get(source.project).public()
        inspection = inspect_sources(self.fixture.native.streams(), self.fixture.native.profile,
            self.fixture.native.registry, context=self.fixture.native.native_context,
            import_kinds=list(self.fixture.workspace.manifest['import_kinds'])).public()
        _atomic(baseline / 'job.json', dict(import_id=self.fixture.old_import, actor_id=1,
            kind='import', state='ready', revision=1, project=project,
            profile=self.fixture.workspace.manifest['profile'], inspection=inspection,
            intent=dict(folder=project['folder'], profile_id=self.fixture.native.profile.profile_id,
                        profile_version=self.fixture.native.profile.version, source_locale='ja', target_locale='pl',
                        import_kinds=list(inspection['import_kinds']),
                        files=sorted([{'name': item['name'], 'size': item['size']}
                                      for item in self.fixture.workspace.manifest['sources']], key=lambda item: item['name']),
                        sources=[item['name'] for item in self.fixture.workspace.manifest['sources']]),
            input_fingerprints={item['name']: {'sha256': item['sha256'], 'size': item['size']}
                                for item in self.fixture.workspace.manifest['sources']},
            progress={'phase': 'complete'}))
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.destination, self.executor = transfer_fixture.installation(Path(temporary.name) / 'destination')
        self.attach_native(self.destination)
        self.service = self.destination.project_packages

    def attach_native(self, runtime):
        runtime.paths.data = runtime.paths.root
        runtime.project_work = lambda **kwargs: ProjectWork(runtime.paths.database, **kwargs)
        runtime.game_assets = self.fixture.native.registry
        runtime.templates.registry = self.fixture.native.formats
        runtime.game_asset_projects = GameAssetProjects(runtime)
        runtime.game_asset_exports = GameAssetExports(runtime.game_asset_projects)

    def exported(self):
        identity = uuid4().hex
        self.source.project_packages.export(1, self.fixture.fixture.project, {'operation_id': identity})
        self.source_executor.drain()
        operation = self.source.project_packages.get(1, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        return self.source.project_packages.content(1, identity)[0].read_bytes()

    def uploaded(self):
        raw = self.exported()
        identity = uuid4().hex
        self.service.upload(99, dict(operation_id=identity, filename='native.zip', size=len(raw)))
        self.service.part(99, identity, 0, raw, sha256(raw).hexdigest())
        self.service.validate(99, identity)
        self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'preview', operation)
        self.assertEqual(operation['summary']['native_game_assets']['sources'], 2)
        return identity

    def imported(self):
        identity = self.uploaded()
        self.service.apply(99, identity, {})
        self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        return identity, operation

    def native_receipt(self, project_id):
        with connect(self.destination.paths.database) as connection:
            project = ProjectsRepository(connection).get(project_id)
        identity = project.metadata['_game_assets_import']
        receipt = self.destination.game_asset_projects._load(identity)
        self.assertEqual(receipt['project']['id'], project_id)
        self.assertEqual(receipt['state'], 'ready')
        self.assertEqual(receipt['actor_id'], 99)
        self.assertNotEqual(identity, self.fixture.old_import)
        return identity, receipt

    def native_export(self, project_id, actor=99, localized_image=None):
        identity = uuid4().hex
        self.destination.game_asset_exports.prepare(actor, project_id, identity, include_images=True)
        self.executor.drain()
        receipt = self.destination.game_asset_exports.status(actor, identity)
        self.assertEqual(receipt['state'], 'ready', receipt)
        files = {item['name']: self.destination.game_asset_exports.file(
            actor, project_id, identity, item['name'])[0].read_bytes() for item in receipt['outputs']}
        self.assertEqual(bytes.fromhex(json.loads(files['scene.int'])['unknown.bin']), b'keep me')
        scenario = bytes.fromhex(json.loads(files['scene.int'])['script.cst'])
        self.assertEqual(json.loads(scenario)[0]['text'], 'Witaj')
        if localized_image is None:
            self.assertEqual(files['image.int'], self.fixture.native.inputs['image.int'])
        else:
            images = {name: bytes.fromhex(data) for name, data in json.loads(files['image.int']).items()}
            self.assertEqual(images['hero.hg3'], localized_image)
            self.assertEqual(images['other.bin'], b'untouched')
        return receipt

    def test_full_transfer_publishes_new_receipt_and_reexports_native_from_remapped_rows(self):
        identity, operation = self.imported()
        project_id = operation['result']['project_id']
        native_id, receipt = self.native_receipt(project_id)
        directory = self.destination.game_asset_projects._directory(native_id)
        self.assertTrue((directory / NATIVE_OWNER).is_file())
        workspace = load_workspace(directory / 'workspace')
        self.assertEqual(workspace.manifest, self.fixture.workspace.manifest)
        publication = strict_json((directory / 'publication.json').read_bytes())
        image = publication['images'][self.fixture.image_path]
        self.assertNotEqual(image['graphic_id'], self.fixture.graphic)
        self.assertNotEqual(image['source_version_id'], self.fixture.version)
        self.assertFalse((directory / 'workspace' / self.fixture.image_path).exists())
        self.assertEqual(self.native_export(project_id)['selection']['translated_units'], 1)
        # Project authorization, not the original import receipt owner, permits
        # a different local administrator to produce the native game files.
        self.native_export(project_id, actor=101)
        restarted = ProjectPackageTransfers(self.destination)
        restarted.recover()
        self.assertEqual(restarted.get(99, identity), operation)

    def test_each_publication_rename_failure_rolls_back_project_and_native_baseline(self):
        for phase in ('project', 'native'):
            with self.subTest(phase=phase):
                identity = self.uploaded()
                original = Path.rename
                publication_name = 'project' if phase == 'project' else 'native-game-assets'
                def failing_rename(path, target):
                    if path.name == publication_name:
                        raise OSError('synthetic publication failure')
                    return original(path, target)
                self.service.apply(99, identity, {})
                with patch.object(Path, 'rename', failing_rename):
                    self.executor.drain()
                self.assertEqual(self.service.get(99, identity)['status'], 'failed')
                with connect(self.destination.paths.database) as connection:
                    self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 0)
                    self.assertEqual(list(connection.execute('PRAGMA foreign_key_check')), [])
                self.assertEqual(list(self.destination.paths.projects.iterdir()), [])
                self.assertEqual(list(self.destination.game_asset_projects.root.iterdir()), [])

    def test_native_rename_completed_then_commit_failure_recovers_both_directories(self):
        identity = self.uploaded()
        original = Connection.commit
        def fail_commit(connection):
            row = connection.execute('SELECT status FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            if row and row[0] == 'completed' and connection.in_transaction:
                raise OSError('synthetic SQL commit failure')
            return original(connection)
        self.service.apply(99, identity, {})
        with patch.object(Connection, 'commit', fail_commit):
            self.executor.drain()
        self.assertEqual(self.service.get(99, identity)['status'], 'failed')
        self.assertEqual(list(self.destination.paths.projects.iterdir()), [])
        self.assertEqual(list(self.destination.game_asset_projects.root.iterdir()), [])
        directory = self.service._directory(identity)
        self.assertEqual(len(list(directory.glob('recovered-native-*'))), 1)
        self.assertEqual(len(list(directory.glob('recovered-*'))), 2)

    def test_ambiguous_committed_receipt_preserves_native_baseline_on_restart_and_replay(self):
        identity = self.uploaded()
        original, raised = Connection.commit, []
        def ambiguous_commit(connection):
            row = connection.execute('SELECT status FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            completed = row and row[0] == 'completed' and connection.in_transaction
            original(connection)
            if completed and not raised:
                raised.append(True)
                raise OSError('synthetic lost SQL acknowledgement')
        self.service.apply(99, identity, {})
        with patch.object(Connection, 'commit', ambiguous_commit):
            self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        project_id = operation['result']['project_id']
        native_id, _ = self.native_receipt(project_id)
        restarted = ProjectPackageTransfers(self.destination)
        restarted.recover()
        before = self.executor.submitted
        self.assertEqual(restarted.apply(99, identity, {}), operation)
        self.assertEqual(self.executor.submitted, before)
        self.assertEqual(self.native_receipt(project_id)[0], native_id)
        self.native_export(project_id)
        with connect(self.destination.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 1)

    def test_reexport_of_restored_native_project_retains_baseline_and_excludes_local_receipts(self):
        _, imported = self.imported()
        project_id = imported['result']['project_id']
        native_id, _ = self.native_receipt(project_id)
        operation_id = uuid4().hex
        self.service.export(99, project_id, {'operation_id': operation_id})
        self.executor.drain()
        operation = self.service.get(99, operation_id)
        self.assertEqual(operation['status'], 'completed', operation)
        package = self.service.engine.preview(self.service.content(99, operation_id)[0])
        self.assertEqual(package.native_game_assets['workspace'], self.fixture.workspace.manifest)
        self.assertNotIn('_game_assets_import', package.metadata)
        self.assertNotIn(native_id, json.dumps(package.native_game_assets))

    def test_approved_localized_png_survives_zip_and_is_reencoded_into_native_archive(self):
        connection = self.fixture.fixture.conn
        project_id, graphic_id = self.fixture.fixture.project, self.fixture.graphic
        blob_id, version_id, localization_id = uuid4().hex, uuid4().hex, uuid4().hex
        image = native_fixture.png('blue')
        evidence = sha256(image).hexdigest()
        connection.execute('INSERT INTO project_graphic_blobs(id,project_id,sha256,mime,size,width,height,content) VALUES(?,?,?,?,?,?,?,?)',
                           (blob_id, project_id, evidence, 'image/png', len(image), 2, 2, image))
        connection.execute('''INSERT INTO project_graphic_versions(id,project_id,graphic_id,blob_id,kind,locale,number,
            filename,mime,size,sha256,width,height,source_version_id,review_state,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (version_id, project_id, graphic_id, blob_id, 'localized', 'pl', 2, 'hero-pl.png', 'image/png',
             len(image), evidence, 2, 2, self.fixture.version, 'approved', 1))
        connection.execute('''INSERT INTO project_graphic_localizations(id,project_id,graphic_id,locale,status,
            current_version_id,approved_version_id,updated_at) VALUES(?,?,?,?,?,?,?,?)''',
            (localization_id, project_id, graphic_id, 'pl', 'approved', version_id, version_id, 1))
        connection.commit()
        _, imported = self.imported()
        receipt = self.native_export(imported['result']['project_id'], localized_image=image)
        self.assertEqual(receipt['selection']['localized_frames'], 1)
        self.assertEqual(receipt['selection']['original_frames'], 0)

    def test_changed_uncommitted_native_publication_is_retained_for_inspection(self):
        identity = self.uploaded()
        original = Connection.commit
        changed = []
        def fail_commit(connection):
            row = connection.execute('SELECT status FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            if row and row[0] == 'completed' and connection.in_transaction:
                published = next(self.destination.game_asset_projects.root.iterdir())
                path = published / 'workspace' / 'workspace.json'
                path.write_bytes(b'foreign work must be preserved')
                changed.append(path)
                raise OSError('synthetic SQL commit failure after foreign filesystem change')
            return original(connection)
        self.service.apply(99, identity, {})
        with patch.object(Connection, 'commit', fail_commit):
            self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'failed')
        self.assertEqual(operation['error_code'], 'conflict')
        self.assertEqual(changed[0].read_bytes(), b'foreign work must be preserved')
        self.assertTrue((self.service._directory(identity) / 'publication.json').is_file())
