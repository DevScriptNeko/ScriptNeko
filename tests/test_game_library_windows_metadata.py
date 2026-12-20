# SPDX-License-Identifier: GPL-3.0-only
"""Owned metadata-only fixtures. No original files or Win32 calls are needed."""
from contextlib import ExitStack
import ctypes
import json
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


from scriptneko.game_library import paths
FILETIME_EPOCH = 116444736000000000
MTIME = 1700000000123456700


def stat_info(**changes):
    values = dict(st_mode=stat.S_IFREG | 0o444, st_size=9876543210,
                  st_mtime_ns=MTIME, st_dev=19, st_ino=23)
    values.update(changes)
    return SimpleNamespace(**values)


class Stream:
    def __init__(self):
        self.calls = 0

    def fileno(self):
        self.calls += 1
        if self.calls != 1:
            raise AssertionError('fileno must be captured only once')
        return 71

    def read(self, *_):
        raise AssertionError('metadata must not read payload')


class Kernel:
    def __init__(self, *, ex_error=87, filesystem='exFAT'):
        self.calls = []
        self.error = ex_error
        self.ex_error = ex_error
        self.filesystem = filesystem
        self.serial = 0x89ABCDEF
        self.legacy_ok = True
        self.volume_ok = True
        self.attrs = 32
        self.extended = (12345678901234567890).to_bytes(8, 'little') + bytes(range(16))
        self.data = paths._ByHandleFileInformation()
        self.data.dwFileAttributes = self.attrs
        self.data.dwVolumeSerialNumber = self.serial
        self.data.nFileSizeHigh, self.data.nFileSizeLow = divmod(9876543210, 2**32)
        self.data.nNumberOfLinks = 1
        self.data.nFileIndexHigh, self.data.nFileIndexLow = 0x12345678, 0x9ABCDEF0
        ticks = MTIME // 100 + FILETIME_EPOCH
        self.data.ftLastWriteTime.high, self.data.ftLastWriteTime.low = divmod(ticks, 2**32)

    def GetFileInformationByHandleEx(self, handle, kind, data, size):
        self.calls.append(('extended', handle, kind, size))
        self.error = self.ex_error
        if self.ex_error:
            return 0
        if kind == 18:
            ctypes.memmove(data, self.extended, len(self.extended))
        elif kind == 9:
            ctypes.memmove(data, self.attrs.to_bytes(4, 'little') + bytes(4), 8)
        else:
            raise AssertionError('unexpected extended query')
        return 1

    def GetFileInformationByHandle(self, handle, pointer):
        self.calls.append(('legacy', handle))
        if self.legacy_ok:
            ctypes.memmove(pointer, ctypes.byref(self.data), ctypes.sizeof(self.data))
        return int(self.legacy_ok)

    def GetVolumeInformationByHandleW(self, handle, label, count, serial, maximum, flags, filesystem, size):
        self.calls.append(('volume', handle))
        if self.volume_ok:
            ctypes.cast(serial, ctypes.POINTER(ctypes.c_uint32))[0] = self.serial
            filesystem.value = self.filesystem
        return int(self.volume_ok)


class FallbackTests(unittest.TestCase):
    def windows(self, kernel):
        windows = paths._WindowsIO.__new__(paths._WindowsIO)
        windows.kernel = kernel
        return windows

    def identity(self, kernel, *, before=None, after=None):
        stream = Stream()
        before = before or stat_info()
        after = after or before
        fake_os = SimpleNamespace(name='nt', fstat=Mock(side_effect=[before, after]))
        native = Mock(return_value=901)
        with ExitStack() as stack:
            stack.enter_context(patch.object(paths, 'os', fake_os))
            stack.enter_context(patch.object(paths, '_win', return_value=self.windows(kernel)))
            stack.enter_context(patch.object(ctypes, 'get_last_error', lambda: kernel.error, create=True))
            stack.enter_context(patch.dict(sys.modules, {'msvcrt': SimpleNamespace(get_osfhandle=native)}))
            result = paths.file_identity(stream)
        self.assertEqual(stream.calls, 1)
        native.assert_called_once_with(71)
        self.assertTrue(all(call.args == (71,) for call in fake_os.fstat.call_args_list))
        self.assertTrue(all(item[1] == 901 for item in kernel.calls))
        return result, fake_os

    def failure(self, kernel, code='metadata_unavailable', **options):
        with self.assertRaises(paths.GameLibraryPathError) as caught:
            self.identity(kernel, **options)
        self.assertEqual(caught.exception.code, code)

    def test_explicit_portable_legacy_layout(self):
        self.assertEqual(ctypes.sizeof(paths._FileTime), 8)
        self.assertEqual(ctypes.sizeof(paths._ByHandleFileInformation), 52)
        self.assertEqual(paths._ByHandleFileInformation.dwVolumeSerialNumber.offset, 28)
        self.assertEqual(paths._ByHandleFileInformation.nFileIndexHigh.offset, 44)
        for _, field in paths._ByHandleFileInformation._fields_:
            self.assertIn(field, (ctypes.c_uint32, paths._FileTime))

    def test_extended_identity_preserves_exact_old_shape_and_values(self):
        kernel = Kernel(ex_error=0, filesystem='ReFS')
        result, fake_os = self.identity(kernel)
        self.assertEqual(dict(result), {'volume_id': '12345678901234567890',
                                       'file_id': bytes(range(16)).hex(),
                                       'size': 9876543210, 'mtime_ns': MTIME})
        self.assertEqual(kernel.calls, [('extended', 901, 18, 24)])
        self.assertEqual(fake_os.fstat.call_count, 1)
        with self.assertRaises(TypeError):
            result['size'] = 0

    def test_supported_fallback_errors_and_named_filesystems(self):
        for error in (1, 50, 87):
            for filesystem in ('NTFS', 'FAT', 'FAT32', 'exFAT'):
                with self.subTest(error=error, filesystem=filesystem):
                    kernel = Kernel(ex_error=error, filesystem=filesystem)
                    result, fake_os = self.identity(kernel)
                    self.assertEqual(dict(result), {
                        'volume_id': f'win32-legacy64:{filesystem.casefold()}:89abcdef',
                        'file_id': 'win32-legacy64:123456789abcdef0',
                        'size': 9876543210, 'mtime_ns': MTIME})
                    self.assertEqual(fake_os.fstat.call_count, 2)
                    self.assertEqual([item[0] for item in kernel.calls], ['extended', 'legacy', 'volume'])
                    self.assertEqual(json.loads(json.dumps(dict(result))), dict(result))

    def test_denied_and_general_io_do_not_fall_back(self):
        for error in (5, 6, 32, 1117, 123):
            with self.subTest(error=error):
                kernel = Kernel(ex_error=error)
                self.failure(kernel)
                self.assertEqual(len(kernel.calls), 1)

    def test_failed_extended_query_without_error_does_not_fall_back(self):
        kernel = Kernel(ex_error=0)
        kernel.GetFileInformationByHandleEx = Mock(return_value=0)
        self.failure(kernel)
        self.assertEqual(kernel.calls, [])
        with patch.object(ctypes, 'get_last_error', lambda: 0, create=True):
            with self.assertRaises(paths.GameLibraryPathError):
                self.windows(kernel).attrs(901)

    def test_legacy_failure_and_volume_failure_fail_closed(self):
        for field in ('legacy_ok', 'volume_ok'):
            with self.subTest(field=field):
                kernel = Kernel()
                setattr(kernel, field, False)
                self.failure(kernel)

    def test_refs_unknown_empty_and_nonliteral_filesystem_refused(self):
        for filesystem in ('ReFS', '', 'unknown', 'NTFS ', 'exFAT\x00suffix'):
            with self.subTest(filesystem=filesystem):
                kernel = Kernel(filesystem=filesystem)
                # Win32 strings stop at NUL: use a distinct foreign name instead.
                if '\x00' in filesystem:
                    kernel.filesystem = 'exFAT-suffix'
                self.failure(kernel)

    def test_zero_index_serial_write_time_and_serial_disagreement_refused(self):
        for case in ('index', 'serial', 'ticks', 'disagreement'):
            with self.subTest(case=case):
                kernel = Kernel()
                if case == 'index':
                    kernel.data.nFileIndexHigh = kernel.data.nFileIndexLow = 0
                elif case == 'serial':
                    kernel.data.dwVolumeSerialNumber = kernel.serial = 0
                elif case == 'ticks':
                    kernel.data.ftLastWriteTime.high = kernel.data.ftLastWriteTime.low = 0
                else:
                    kernel.data.dwVolumeSerialNumber ^= 1
                self.failure(kernel)

    def test_legacy_size_and_time_must_equal_fstat(self):
        for field in ('nFileSizeLow', 'ftLastWriteTime'):
            with self.subTest(field=field):
                kernel = Kernel()
                if field == 'ftLastWriteTime':
                    kernel.data.ftLastWriteTime.low ^= 1
                else:
                    kernel.data.nFileSizeLow ^= 1
                self.failure(kernel, 'source_changed')

    def test_second_same_fd_fstat_detects_changes(self):
        for field, changed in (('st_size', 12), ('st_mtime_ns', MTIME + 100),
                               ('st_dev', 13), ('st_ino', 17), ('st_mode', stat.S_IFDIR)):
            with self.subTest(field=field):
                self.failure(Kernel(), 'source_changed', after=stat_info(**{field: changed}))

    def test_regular_file_and_legacy_reparse_guards(self):
        self.failure(Kernel(), 'not_regular_file', before=stat_info(st_mode=stat.S_IFDIR))
        kernel = Kernel()
        kernel.data.dwFileAttributes |= paths._WindowsIO.REPARSE
        self.failure(kernel, 'linked_path')
        kernel = Kernel()
        kernel.data.dwFileAttributes |= paths._WindowsIO.DIRECTORY
        self.failure(kernel, 'not_regular_file')

    def test_extended_attribute_success_avoids_legacy(self):
        kernel = Kernel(ex_error=0)
        self.assertEqual(self.windows(kernel).attrs(901), 32)
        self.assertEqual(kernel.calls, [('extended', 901, 9, 8)])

    def test_attribute_fallback_only_for_three_unsupported_errors(self):
        for error in (1, 50, 87, 5, 6, 32, 1117):
            with self.subTest(error=error):
                kernel = Kernel(ex_error=error)
                with patch.object(ctypes, 'get_last_error', lambda: kernel.error, create=True):
                    if error in (1, 50, 87):
                        self.assertEqual(self.windows(kernel).attrs(901), 32)
                        self.assertEqual(kernel.calls[-1], ('legacy', 901))
                    else:
                        with self.assertRaises(paths.GameLibraryPathError):
                            self.windows(kernel).attrs(901)
                        self.assertEqual(len(kernel.calls), 1)

    def test_attribute_reparse_always_refused_and_failed_legacy_not_admitted(self):
        for error in (0, 87):
            kernel = Kernel(ex_error=error)
            kernel.attrs = kernel.data.dwFileAttributes = paths._WindowsIO.REPARSE
            with patch.object(ctypes, 'get_last_error', lambda: kernel.error, create=True):
                with self.assertRaises(paths.GameLibraryPathError) as caught:
                    self.windows(kernel).attrs(901)
                self.assertEqual(caught.exception.code, 'linked_path')
        kernel = Kernel()
        kernel.legacy_ok = False
        with patch.object(ctypes, 'get_last_error', lambda: kernel.error, create=True):
            with self.assertRaises(paths.GameLibraryPathError):
                self.windows(kernel).attrs(901)


if __name__ == '__main__':
    unittest.main(verbosity=2)
