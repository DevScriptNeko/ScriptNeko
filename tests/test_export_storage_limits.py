"""Small synthetic budgets exercise export retention without filling a disk."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
from types import SimpleNamespace
import stat
import unittest
from unittest.mock import patch

from scriptneko.adapters.export_blobs import ExportBlobs, ExportLimits
from scriptneko.formats import FormatError


class ExportStorageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'exports'
        self.limits = ExportLimits(total_bytes=100, project_bytes=80,
                                   total_files=20, project_files=10, free_bytes=0)
        self.store = ExportBlobs(self.root, self.limits)
        self.committed = set()

    def save(self, content, document='doc', current=None, *, commit=True, store=None):
        result = (store or self.store).store(document, '.txt', content,
            project_documents={document}, committed_hashes=self.committed,
            current_hash=sha256(current).hexdigest() if current is not None else None)
        if commit:
            self.committed.add(sha256(content).hexdigest())
        return result

    def test_deduplication_and_retention_keep_current_and_next_bytes(self):
        first = self.save(b'A')
        second = self.save(b'B', current=b'A')
        self.assertEqual(self.save(b'A', current=b'B'), first)
        self.assertEqual(len(list((self.root / 'doc').iterdir())), 2)
        third = self.save(b'C', current=b'A')
        self.assertTrue(first.is_file())
        self.assertFalse(second.exists())
        self.assertEqual(third.read_bytes(), b'C')
        for value in range(10):
            current = b'C' if value == 0 else bytes([value - 1])
            self.save(bytes([value]), current=current)
            self.assertEqual(len(list((self.root / 'doc').iterdir())), 2)

    def test_legacy_unknown_and_tampered_files_are_preserved_and_counted(self):
        directory = self.root / 'doc'
        directory.mkdir(parents=True)
        legacy = directory / ('a' * 64 + '.txt')
        legacy.write_bytes(b'L' * 70)
        with self.assertRaises(FormatError) as refused:
            self.save(b'N' * 11)
        self.assertEqual(refused.exception.diagnostic.code, 'storage_limit')
        self.assertEqual(legacy.read_bytes(), b'L' * 70)
        self.assertEqual(len(list(directory.iterdir())), 1)
        legacy.unlink()  # Only the test fixture's own synthetic file.
        first = self.save(b'A')
        self.save(b'B', current=b'A')
        first.write_bytes(b'tampered')
        with self.assertRaises(FormatError):
            self.save(b'C', current=b'B')
        self.assertEqual(first.read_bytes(), b'tampered')

    def test_interrupted_uncommitted_blob_cannot_be_deleted_by_retention(self):
        first = self.save(b'A', commit=False)
        self.save(b'B', current=b'A')
        with self.assertRaises(FormatError):
            self.save(b'C', current=b'B')
        self.assertEqual(first.read_bytes(), b'A')

    def test_total_and_project_budget_are_independent(self):
        self.save(b'A' * 60, 'other')
        with self.assertRaises(FormatError):
            self.save(b'B' * 41)
        self.assertFalse((self.root / 'doc').exists())
        path = self.save(b'B' * 30)
        self.assertEqual(path.read_bytes(), b'B' * 30)
        self.assertEqual(sum(p.stat().st_size for p in self.root.rglob('*') if p.is_file()), 90)

    def test_shared_lock_prevents_two_instances_overspending(self):
        budget = replace(self.limits, total_bytes=10, project_bytes=10)
        stores = [ExportBlobs(self.root, budget), ExportBlobs(self.root, budget)]
        barrier, results = Barrier(2), []
        def write(index):
            barrier.wait(timeout=5)
            try:
                self.save(b'X' * 6, str(index), store=stores[index])
                results.append('saved')
            except FormatError:
                results.append('limited')
        threads = [Thread(target=write, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertCountEqual(results, ['saved', 'limited'])

    def test_space_reserve_and_failed_write_leave_existing_bytes(self):
        first = self.save(b'A')
        with patch('scriptneko.adapters.export_blobs.shutil.disk_usage') as usage:
            usage.return_value.free = 0
            with self.assertRaises(FormatError):
                self.save(b'B', current=b'A')
        with patch('scriptneko.adapters.export_blobs.atomic_write', side_effect=OSError('fixture')):
            with self.assertRaises(OSError):
                self.save(b'B', current=b'A')
        self.assertEqual(first.read_bytes(), b'A')
        self.assertEqual(len(list(first.parent.iterdir())), 1)

    def test_special_file_is_rejected_before_opening_a_cache_hit(self):
        with patch.object(Path, 'stat', return_value=SimpleNamespace(st_mode=stat.S_IFIFO)), \
                patch.object(Path, 'open', side_effect=AssertionError('Do not open a FIFO')):
            self.assertFalse(ExportBlobs._verified(self.root / 'fixture', 'a' * 64))


if __name__ == '__main__':
    unittest.main()
