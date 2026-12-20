"""Reserve restored database and native alias bytes, not only ZIP members."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from scriptneko.project_packages import ValidatedPackage
from scriptneko.services.projects import ProjectError
import test_project_package_transfers as transfer_fixture


def package(*, native=None):
    size = 2 * 1024**2
    files = {'assets/shared.bin': dict(kind='blob', size=size),
             'data/project.json': dict(kind='data', size=123)}
    content = dict(asset='assets/shared.bin')
    sections = dict(character_portraits=[dict(content=content), dict(content=content), dict(content=None)],
                    task_attachments=[dict(content=content), dict(content=content)],
                    project_covers=[dict(content=content)],
                    project_graphic_blobs=[dict(content=content)],
                    # Graphic versions refer to one stored BLOB rather than
                    # carrying copies of the content themselves.
                    project_graphic_versions=[dict(blob_id='shared')] * 100)
    return ValidatedPackage(Path('unused.zip'), '', dict(files=files), {}, [], {}, [], sections,
                            native_game_assets=native)


class PackageStagingBytesTests(unittest.TestCase):
    def test_shared_portraits_attachments_and_cover_count_each_database_copy(self):
        value = package()
        self.assertEqual(value.staging_bytes, 6 * 2 * 1024**2 + 123)
        self.assertEqual(sum(item['size'] for item in value.files.values()), 2 * 1024**2 + 123)

    def test_multiple_graphic_versions_count_one_stored_blob(self):
        value = package()
        value.sections = dict(project_graphic_blobs=value.sections['project_graphic_blobs'],
                              project_graphic_versions=value.sections['project_graphic_versions'])
        self.assertEqual(value.staging_bytes, 2 * 1024**2 + 123)

    def test_named_native_archive_copies_and_scenario_baseline_are_added(self):
        value = package(native=dict(workspace=dict(sources=[dict(size=100), dict(size=100)],
                              assets=[dict(kind='dialogue', native_size=50), dict(kind='image', native_size=75)])))
        value.files['native/shared.bin'] = dict(kind='native', size=100)
        value.files['project/scenario.cst'] = dict(kind='project', size=50)
        self.assertEqual(value.staging_bytes, 6 * 2 * 1024**2 + 123 + 200 + 50 + 50)

    def test_no_native_or_blob_payload_preserves_physical_inventory(self):
        value = package()
        value.manifest['files'] = {'project/plain.json': dict(kind='project', size=30),
                                   'attachments/1/one.png': dict(kind='attachment', size=40)}
        value.sections = {}
        self.assertEqual(value.staging_bytes, 70)

    def test_disk_admission_rejects_shared_blob_expansion_without_materializing_copies(self):
        with TemporaryDirectory() as temporary:
            runtime, executor = transfer_fixture.installation(Path(temporary))
            service = runtime.project_packages
            identity = uuid4().hex
            service.upload(99, dict(operation_id=identity, filename='shared.zip', size=8))
            value = package()
            physical = sum(item['size'] for item in value.files.values())
            # The old deduplicated estimate fits. The authoritative restored
            # DB copies must fail admission before any payload is expanded.
            available = 8 + physical * 2
            with patch.object(service.engine, 'limits', replace(service.engine.limits, min_free_bytes=0)), \
                 patch('scriptneko.adapters.project_package_transfers.shutil.disk_usage', return_value=SimpleNamespace(free=available)):
                service._reserve(identity, 8 + physical * 2)
                with self.assertRaises(ProjectError) as rejected:
                    service._reserve(identity, 8 + value.staging_bytes * 2)
            self.assertEqual(rejected.exception.code, 'too_large')
            self.assertEqual(list(runtime.paths.projects.iterdir()), [])
            self.assertEqual(executor.submitted, 0)


if __name__ == '__main__':
    unittest.main()
