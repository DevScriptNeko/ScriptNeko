"""Canonical package validation, quota and forged image bytes in tiny fixtures."""
from unittest import TestCase
from unittest.mock import patch

import test_project_packages as source_fixtures
from test_image_validation import png
from scriptneko.project_packages import PackageError
from scriptneko.services import attachment_limits as limits


class SecurityPackageUploadTests(TestCase):
    setUp = source_fixtures.ProjectPackagesTests.setUp
    seed_complete = source_fixtures.ProjectPackagesTests.seed_complete
    export = source_fixtures.ProjectPackagesTests.export
    rewrite = source_fixtures.ProjectPackagesTests.rewrite
    change_data = source_fixtures.ProjectPackagesTests.change_data
    destination = source_fixtures.ProjectPackagesTests.destination

    def test_import_records_verified_manifest_size_as_durable_capacity(self):
        self.seed_complete()
        package = self.export()
        target = self.destination()
        self.engine.apply(target, package, project_id='clone', folder='Clone')
        self.assertEqual(target.execute('SELECT size FROM translator_editor_attachments').fetchone()[0], len(source_fixtures.EDITOR_IMAGE_BYTES))
        count, size = limits.usage(target, 'clone')
        self.assertEqual(count, 2)
        self.assertEqual(size, len(source_fixtures.EDITOR_IMAGE_BYTES) + len(b'task\x00attachment'))

    def test_import_cannot_bypass_shared_task_and_entry_project_capacity(self):
        self.seed_complete()
        package = self.export()
        target = self.destination()
        with patch.object(limits, 'MAX_PROJECT_FILES', 1), self.assertRaises(PackageError) as caught:
            self.engine.apply(target, package, project_id='clone', folder='Clone')
        self.assertEqual(caught.exception.code, 'too_large')
        self.assertEqual(target.execute('SELECT count(*) FROM projects').fetchone()[0], 0)

    def test_editor_images_in_package_have_the_same_decoder_pixel_and_mime_policy(self):
        self.seed_complete()
        package = self.export()
        for raw in (b'<svg onload="alert(1)"/>', b'\x89PNG\r\n\x1a\nbroken', png(100000, 100000)):
            path = self.rewrite(package, lambda values: self.change_data(values, 'attachments/10/image.png', raw))
            with self.subTest(header=raw[:12]), self.assertRaises(PackageError) as caught:
                self.engine.preview(path)
            self.assertIn(caught.exception.code, ('invalid', 'too_large'))
