"""Snapshot byte admission is linear and charges deduplicated assets exactly."""
import builtins
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from scriptneko.project_packages import PackageError
from scriptneko.project_packages.schema import SECTIONS
import test_project_packages as package_fixture


class PackageCaptureLimitTests(TestCase):
    def setUp(self):
        self.fixture = package_fixture.ProjectPackagesTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def capture(self, name):
        fixture = self.fixture
        fixture.conn.execute('BEGIN')
        try:
            return fixture.engine.capture(fixture.conn, fixture.project, fixture.root / name,
                project_root=fixture.folder, recipes={'fixture': package_fixture.RECIPE},
                effective_prompt='Generic instructions')
        finally:
            fixture.conn.rollback()

    def shared_images(self):
        fixture = self.fixture
        fixture.seed_complete()
        # Legal image bytes, deliberately large relative to JSON descriptors.
        raw = package_fixture.COVER_BYTES + b'\0' * (100 * 1024)
        checksum = sha256(raw).hexdigest()
        fixture.conn.execute('UPDATE project_covers SET content=?,digest=?', (raw, checksum))
        fixture.conn.execute('UPDATE character_portraits SET content=?,digest=?', (raw, checksum))
        fixture.conn.execute('UPDATE task_attachments SET content=?,size=?,sha256=?,media_type=?',
                             (raw, len(raw), checksum, 'image/png'))
        fixture.conn.commit()
        return raw

    def test_shared_blob_is_charged_once_while_all_rows_are_captured(self):
        raw = self.shared_images()
        fixture = self.fixture
        fixture.engine.limits = replace(fixture.engine.limits, max_bytes=160 * 1024)
        captured = self.capture('deduplicated')
        blobs = [value for value in captured.manifest['files'].values() if value['kind'] == 'blob']
        self.assertEqual(len(blobs), 1)
        self.assertEqual(blobs[0]['size'], len(raw))
        self.assertEqual(captured.manifest['sections']['task_attachments']['rows'], 1)
        self.assertEqual(captured.manifest['sections']['character_portraits']['rows'], 1)
        self.assertEqual(captured.manifest['sections']['project_covers']['rows'], 1)

    def test_second_distinct_blob_crosses_total_limit_before_jsonl_publication(self):
        self.shared_images()
        fixture = self.fixture
        other = package_fixture.PORTRAIT_BYTES + b'\0' * (100 * 1024)
        fixture.conn.execute('UPDATE character_portraits SET content=?,digest=?', (other, sha256(other).hexdigest()))
        fixture.conn.commit()
        fixture.engine.limits = replace(fixture.engine.limits, max_bytes=160 * 1024)
        with patch.object(fixture.engine, '_write_jsonl', side_effect=AssertionError('Records must fail first')):
            with self.assertRaises(PackageError) as rejected:
                self.capture('over-limit')
        self.assertEqual(rejected.exception.code, 'too_large')

    def test_graphics_snapshot_does_not_rescan_blob_inventory_for_each_row(self):
        fixture = self.fixture
        count = 512
        for number in range(count):
            output = BytesIO()
            Image.new('RGB', (2, 2), (number % 256, number // 256, 30)).save(output, format='PNG')
            raw = output.getvalue()
            blob, graphic, version = (format(number + offset, '032x') for offset in (1000, 100000, 200000))
            checksum = sha256(raw).hexdigest()
            fixture.conn.execute('INSERT INTO project_graphic_blobs(id,project_id,sha256,mime,size,width,height,content) VALUES(?,?,?,?,?,?,?,?)',
                                 (blob, fixture.project, checksum, 'image/png', len(raw), 2, 2, raw))
            fixture.conn.execute('INSERT INTO project_graphics(id,project_id,name,current_source_version_id,created_at,updated_at) VALUES(?,?,?,?,?,?)',
                                 (graphic, fixture.project, str(number), version, 1, 1))
            fixture.conn.execute('''INSERT INTO project_graphic_versions(id,project_id,graphic_id,blob_id,kind,locale,number,
                filename,mime,size,sha256,width,height,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                                 (version, fixture.project, graphic, blob, 'source', 'ja', 1, 'source.png',
                                  'image/png', len(raw), checksum, 2, 2, 1))
        fixture.conn.commit()
        visits = 0

        def counted_sum(values, start=0):
            def counted():
                nonlocal visits
                for value in values:
                    visits += 1
                    yield value
            return builtins.sum(counted(), start)

        with patch('scriptneko.project_packages.engine.sum', counted_sum, create=True):
            captured = self.capture('linear')
        self.assertEqual(captured.manifest['sections']['project_graphic_blobs']['rows'], count)
        # Aggregate file scans are needed per JSONL section and at final
        # inventory validation; they are independent of the section row count.
        self.assertLess(visits, (2 * len(SECTIONS) + 30) * (count + len(SECTIONS)))

