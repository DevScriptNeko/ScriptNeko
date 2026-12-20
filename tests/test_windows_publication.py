"""Real Windows sharing handles: bounded publication, preserved failure/races."""
import ctypes
from ctypes import wintypes
import errno
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from config import Config
from scriptneko.bootstrap import publication


class PublicationFixture:
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='publication proof ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)


class PublicationTests(PublicationFixture, unittest.TestCase):
    def test_non_windows_and_unclassified_errors_are_not_retried(self):
        source, target = self.root / 'new', self.root / 'old'
        source.write_bytes(b'new'); target.write_bytes(b'old')
        errors = [PermissionError(errno.EACCES, 'synthetic private detail')]
        if os.name != 'nt':
            error = PermissionError(errno.EACCES, 'synthetic Windows-shaped error')
            error.winerror = 5
            errors.append(error)
        for error in errors:
            with self.subTest(error=type(error).__name__), patch.object(publication.os, 'replace', side_effect=error) as replace:
                with self.assertRaises(PermissionError):
                    publication.replace_file(source, target)
                self.assertEqual(replace.call_count, 1)
                self.assertEqual(source.read_bytes(), b'new')
                self.assertEqual(target.read_bytes(), b'old')

    def test_new_directory_never_overwrites_an_existing_destination(self):
        source, target = self.root / 'staging', self.root / 'foreign'
        source.mkdir(); target.mkdir(); (target / 'keep').write_bytes(b'foreign')
        with patch.object(Path, 'rename') as rename, self.assertRaises(FileExistsError):
            publication.rename_new_directory(source, target)
        rename.assert_not_called()
        self.assertEqual((target / 'keep').read_bytes(), b'foreign')
        self.assertTrue(source.is_dir())


@unittest.skipUnless(os.name == 'nt', 'Windows sharing contract; portable error/race checks run above')
class WindowsPublicationTests(PublicationFixture, unittest.TestCase):
    def hold(self, path):
        self.assertTrue(path.resolve().is_relative_to(self.root.resolve()))
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                      wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateFileW(str(path), 0x80000000, 3, None, 3, 128, None)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        lock = threading.Lock()
        closed = False

        def close():
            nonlocal closed
            with lock:
                if not closed:
                    self.assertTrue(kernel.CloseHandle(handle))
                    closed = True

        self.addCleanup(close)
        return close

    def release_after_failure(self, close, failed):
        def release():
            if failed.wait(2):
                time.sleep(0.02)
                close()
        thread = threading.Thread(target=release)
        thread.start()
        self.addCleanup(lambda: thread.join(3))
        return thread

    def test_real_file_sharing_delay_publishes_config_once_after_release(self):
        path = self.root / 'config.json'
        config = Config(path)
        close, failed = self.hold(path), threading.Event()
        thread = self.release_after_failure(close, failed)
        replace, errors = os.replace, []

        def observe(*args):
            try:
                return replace(*args)
            except OSError as error:
                errors.append(error.winerror); failed.set(); raise

        with patch.object(publication.os, 'replace', observe), self.assertLogs(publication.logger, level='WARNING') as logs:
            self.assertTrue(config.update({'BATCH_SIZE': 73}))
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertTrue(errors)
        self.assertTrue(set(errors) <= {5, 32})
        self.assertEqual(config.get('BATCH_SIZE'), 73)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['BATCH_SIZE'], 73)
        self.assertEqual(list(self.root.glob('.config-*.tmp')), [])
        self.assertNotIn(str(self.root), '\n'.join(logs.output))

    def test_permanent_sharing_block_is_bounded_and_keeps_config_and_memory(self):
        path = self.root / 'config.json'
        config = Config(path)
        original, values = path.read_bytes(), config.get_all()
        self.hold(path)
        replace, attempts = os.replace, []

        def observe(*args):
            attempts.append(1)
            return replace(*args)

        with patch.object(publication.os, 'replace', observe), self.assertLogs(level='WARNING'):
            self.assertFalse(config.update({'BATCH_SIZE': 73}))
        self.assertEqual(len(attempts), len(publication.DELAYS) + 1)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(config.get_all(), values)
        self.assertEqual(list(self.root.glob('.config-*.tmp')), [])

    def test_real_directory_sharing_delay_publishes_unchanged_identity(self):
        source, target = self.root / 'staging', self.root / 'published'
        source.mkdir(); file = source / 'data'; file.write_bytes(b'preserved')
        identity = source.stat().st_ino
        close, failed = self.hold(file), threading.Event()
        thread = self.release_after_failure(close, failed)
        rename, errors = Path.rename, []

        def observe(path, destination):
            try:
                return rename(path, destination)
            except OSError as error:
                errors.append(error.winerror); failed.set(); raise

        with patch.object(Path, 'rename', observe), self.assertLogs(publication.logger, level='WARNING'):
            publication.rename_new_directory(source, target)
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertTrue(errors)
        self.assertEqual(set(errors), {5})
        self.assertEqual(target.stat().st_ino, identity)
        self.assertEqual((target / 'data').read_bytes(), b'preserved')
        self.assertFalse(source.exists())

    def test_destination_appearing_during_delay_is_preserved_without_merge(self):
        source, target = self.root / 'staging', self.root / 'foreign'
        source.mkdir(); file = source / 'data'; file.write_bytes(b'owned')
        close = self.hold(file)
        def next_attempt(_):
            close(); target.mkdir(); (target / 'keep').write_bytes(b'foreign')
        with patch.object(publication.time, 'sleep', next_attempt), self.assertLogs(publication.logger, level='WARNING'):
            with self.assertRaises(FileExistsError):
                publication.rename_new_directory(source, target)
        self.assertEqual(file.read_bytes(), b'owned')
        self.assertEqual((target / 'keep').read_bytes(), b'foreign')

    def test_changed_prepared_file_is_not_published_after_delay(self):
        source, target = self.root / 'new', self.root / 'old'
        source.write_bytes(b'new'); target.write_bytes(b'old')
        close = self.hold(target)
        def next_attempt(_):
            close(); source.write_bytes(b'changed prepared bytes')
        with patch.object(publication.time, 'sleep', next_attempt), self.assertLogs(publication.logger, level='WARNING'):
            with self.assertRaises(ValueError):
                publication.replace_file(source, target)
        self.assertEqual(target.read_bytes(), b'old')
        self.assertEqual(source.read_bytes(), b'changed prepared bytes')

    def test_replaced_prepared_directory_is_not_adopted_after_delay(self):
        source, target, saved = self.root / 'staging', self.root / 'published', self.root / 'saved'
        source.mkdir(); file = source / 'data'; file.write_bytes(b'owned')
        close = self.hold(file)
        def next_attempt(_):
            close()
            self.assertTrue(source.resolve().is_relative_to(self.root.resolve()))
            self.assertTrue(saved.resolve().is_relative_to(self.root.resolve()))
            source.rename(saved)
            source.mkdir(); (source / 'foreign').write_bytes(b'preserve foreign directory')
        with patch.object(publication.time, 'sleep', next_attempt), self.assertLogs(publication.logger, level='WARNING'):
            with self.assertRaises(ValueError):
                publication.rename_new_directory(source, target)
        self.assertFalse(target.exists())
        self.assertEqual((saved / 'data').read_bytes(), b'owned')
        self.assertEqual((source / 'foreign').read_bytes(), b'preserve foreign directory')
