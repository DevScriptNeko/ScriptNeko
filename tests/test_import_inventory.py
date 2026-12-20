"""Content comparison used by interrupted imports, migration and restore."""
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from scriptneko.adapters.project_import_recovery import inventory
from scriptneko.services.projects import ProjectError


class InventoryTests(unittest.TestCase):
    def test_reader_failure_closes_workers_and_can_retry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for index in range(20):
                (root / f'{index}.bin').write_bytes(b'Synthetic')
            with patch('scriptneko.adapters.project_import_recovery.hashlib.file_digest',
                       side_effect=OSError('Synthetic read failure')):
                with self.assertRaises(OSError):
                    inventory(root)
            self.assertFalse(any(thread.name.startswith('import-hash') for thread in threading.enumerate()))
            self.assertEqual(len(inventory(root)), 20)

    def test_same_size_change_is_rejected_by_content_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            file = root / '日本語.bin'
            file.write_bytes(b'1234')
            expected = inventory(root)
            file.write_bytes(b'4321')
            with self.assertRaises(ProjectError):
                inventory(root, expected)
            self.assertEqual(file.read_bytes(), b'4321')

    def test_nested_names_empty_directories_and_type_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'sceny/empty').mkdir(parents=True)
            file = root / 'sceny/tekst.txt'
            file.write_text('Zażółć', encoding='utf-8')
            expected = inventory(root)
            self.assertEqual(inventory(root, expected), expected)
            self.assertEqual(expected['sceny/empty'], ['directory'])
            file.unlink()
            file.mkdir()
            with self.assertRaises(ProjectError):
                inventory(root, expected)
            self.assertTrue(file.is_dir())

    def test_extra_and_missing_empty_directories_are_not_ignored(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'empty').mkdir()
            expected = inventory(root)
            (root / 'extra').mkdir()
            with self.assertRaises(ProjectError):
                inventory(root, expected)
            (root / 'extra').rmdir()
            (root / 'empty').rmdir()
            with self.assertRaises(ProjectError):
                inventory(root, expected)
