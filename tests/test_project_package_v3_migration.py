"""Old ZIP conversion is explicit, bounded and cannot invent native intent."""
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch
import zipfile

from scriptneko.bootstrap.project_package_v3_migration import convert
from scriptneko.project_packages import PackageError
from tests import test_project_packages as fixture


class ProjectPackageV3MigrationTests(TestCase):
    def setUp(self):
        self.fixture = fixture.ProjectPackagesTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def version3(self):
        self.fixture.seed_complete()
        package = self.fixture.export(include_chat=True)
        def old_manifest(values):
            manifest = json.loads(values['manifest.json'])
            manifest['version'] = 3
            values['manifest.json'] = json.dumps(manifest).encode()
        return self.fixture.rewrite(package, old_manifest)

    def test_complete_non_native_content_survives_explicit_conversion_and_old_zip_is_immutable(self):
        source = self.version3()
        original = source.read_bytes()
        with self.assertRaises(PackageError):
            self.fixture.engine.preview(source)
        destination = self.fixture.root / 'converted.zip'
        result = convert(source, destination)
        current = self.fixture.engine.preview(destination)
        self.assertEqual(current.manifest['version'], 4)
        self.assertEqual(result['source_sha256'], sha256(original).hexdigest())
        self.assertEqual(source.read_bytes(), original)
        with zipfile.ZipFile(source) as old, zipfile.ZipFile(destination) as new:
            self.assertEqual(set(old.namelist()), set(new.namelist()))
            for name in old.namelist():
                if name != 'manifest.json':
                    self.assertEqual(old.read(name), new.read(name), name)
        self.assertTrue(current.sections['translator_tasks'])
        self.assertTrue(current.sections['translator_task_comments'])

    def test_native_zip_requires_original_intent_instead_of_guessing_from_project(self):
        source = self.version3()
        # This deliberate native envelope must be refused even if the ordinary
        # project metadata contains a perfectly valid language pair.
        def native_payload(members):
            self.fixture.change_data(members, 'data/native-game-assets.json', b'{"api_version":1}')
        with zipfile.ZipFile(source) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        native_payload(members)
        native = self.fixture.root / 'native-v3.zip'
        with zipfile.ZipFile(native, 'w') as archive:
            for name, raw in members.items():
                archive.writestr(name, raw)
        destination = self.fixture.root / 'must-not-exist.zip'
        with self.assertRaises(PackageError) as error:
            convert(native, destination)
        self.assertEqual(error.exception.code, 'native_intent_required')
        self.assertFalse(destination.exists())

    def test_output_collision_and_failure_never_replace_a_file_or_publish_partial_zip(self):
        source = self.version3()
        destination = self.fixture.root / 'collision.zip'
        destination.write_bytes(b'keep existing artifact')
        with self.assertRaises(PackageError):
            convert(source, destination)
        self.assertEqual(destination.read_bytes(), b'keep existing artifact')
        absent = self.fixture.root / 'failed.zip'
        with patch('scriptneko.bootstrap.project_package_v3_migration.os.link', side_effect=OSError('publish failure')):
            with self.assertRaises(OSError):
                convert(source, absent)
        self.assertFalse(absent.exists())
        self.assertFalse(list(self.fixture.root.glob('.scriptneko-package-v3-*')))
