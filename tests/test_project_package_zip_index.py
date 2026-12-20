"""Malformed ZIP metadata fails before Python allocates a ZIP member index."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from scriptneko.project_packages import PackageEngine, PackageError, PackageLimits
from scriptneko.project_packages.zip_index import preflight_zip
from scriptneko.project_packages.archive import ZipPaths

END = struct.Struct('<4s4H2LH')
CENTRAL = struct.Struct('<4s6H3L5H2L')
ZIP64_END = struct.Struct('<4sQ2H2L4Q')
LOCATOR = struct.Struct('<4sLQL')


def ordinary(*, members=1, comment=b'', names=None):
    output = BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name in names if names is not None else (f'file-{number}.txt' for number in range(members)):
            archive.writestr(name, b'small payload')
        archive.comment = comment
    return output.getvalue()


def footer(raw, **values):
    parts = list(END.unpack(raw[-END.size:]))
    for key, value in values.items():
        parts[{'disk': 1, 'start_disk': 2, 'disk_count': 3, 'count': 4,
               'size': 5, 'offset': 6, 'comment': 7}[key]] = value
    return raw[:-END.size] + END.pack(*parts)


def as_zip64(raw):
    end = END.unpack(raw[-END.size:])
    index_end = len(raw) - END.size
    record = ZIP64_END.pack(b'PK\x06\x06', 44, 45, 45, 0, 0, end[4], end[4], end[5], end[6])
    locator = LOCATOR.pack(b'PK\x06\x07', 0, index_end, 1)
    legacy = END.pack(b'PK\x05\x06', 0, 0, 0xffff, 0xffff, 0xffffffff, 0xffffffff, 0)
    return raw[:-END.size] + record + locator + legacy


class PackageZipIndexTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / 'bounded.zip'

    def check(self, raw, *, limits=None):
        self.path.write_bytes(raw)
        preflight_zip(self.path, limits or PackageLimits())

    def rejected(self, raw, *, code='invalid', limits=None):
        with self.assertRaises(PackageError) as error:
            self.check(raw, limits=limits)
        self.assertEqual(error.exception.code, code)

    def test_normal_and_empty_zips_and_maximum_comment(self):
        self.check(ordinary())
        self.check(ordinary(members=0))
        self.check(ordinary(comment=b'a' * 65535))

    def test_lawful_fixed_zip64_footer_and_locator(self):
        raw = as_zip64(ordinary())
        self.check(raw)
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            self.assertEqual(archive.read('file-0.txt'), b'small payload')

    def test_zip64_member_extra_sizes_offset_and_disk_are_bounded_and_parsed(self):
        raw = ordinary()
        end = list(END.unpack(raw[-END.size:]))
        position = end[6]
        header = list(CENTRAL.unpack_from(raw, position))
        extra = struct.pack('<HHQQQL', 1, 28, header[9], header[8], header[16], 0)
        name_end = position + CENTRAL.size + header[10]
        header[8], header[9], header[13], header[16], header[11] = 0xffffffff, 0xffffffff, 0xffff, 0xffffffff, len(extra)
        end[5] += len(extra)
        rebuilt = raw[:position] + CENTRAL.pack(*header) + raw[position + CENTRAL.size:name_end] + extra + END.pack(*end)
        self.check(rebuilt)
        with zipfile.ZipFile(BytesIO(rebuilt)) as archive:
            self.assertEqual(archive.read('file-0.txt'), b'small payload')
        # The sentinel disk number must resolve to disk zero.
        damaged = bytearray(rebuilt)
        struct.pack_into('<L', damaged, name_end + len(extra) - 4, 1)
        self.rejected(bytes(damaged))

    def test_central_directory_byte_cap_precedes_zipfile_and_hash_allocation(self):
        raw = ordinary()
        self.path.write_bytes(raw)
        engine = PackageEngine(limits=replace(PackageLimits(), max_central_directory_bytes=1))
        with patch('scriptneko.project_packages.engine.zipfile.ZipFile', side_effect=AssertionError('Must not parse')), \
             patch('scriptneko.project_packages.engine.file_digest', side_effect=AssertionError('Must not hash payload')):
            with self.assertRaises(PackageError) as error:
                engine.preview(self.path)
        self.assertEqual(error.exception.code, 'too_large')
        # Advertised gigabytes cannot cause a large read, even in a tiny file.
        self.rejected(footer(raw, size=2**31), code='too_large')

    def test_declared_and_actual_member_counts_both_enforce_limits(self):
        limits = replace(PackageLimits(), max_files=1)
        raw = ordinary(members=2)
        self.rejected(raw, code='too_large', limits=limits)
        self.rejected(footer(raw, disk_count=1, count=1), code='too_large', limits=limits)
        advertised = bytearray(as_zip64(ordinary()))
        record = len(advertised) - END.size - LOCATOR.size - ZIP64_END.size
        struct.pack_into('<QQ', advertised, record + 24, 100001, 100001)
        self.rejected(bytes(advertised), code='too_large')

    def test_mismatched_record_counts_and_footer_offsets_are_rejected(self):
        self.rejected(footer(ordinary(members=2), disk_count=1, count=1))
        self.rejected(footer(ordinary(), offset=2**32 - 10))
        self.rejected(footer(ordinary(), size=1))

    def test_missing_truncated_footer_and_trailing_data_are_rejected(self):
        self.rejected(b'not a zip')
        self.rejected(ordinary()[:-1])
        self.rejected(ordinary() + b'extra')
        self.rejected(footer(ordinary(), comment=65535))

    def test_classic_and_member_multidisk_are_rejected(self):
        self.rejected(footer(ordinary(), disk=1))
        self.rejected(footer(ordinary(), start_disk=1))
        raw = bytearray(ordinary())
        end = END.unpack(raw[-END.size:])
        struct.pack_into('<H', raw, end[6] + 34, 1)
        self.rejected(bytes(raw))

    def test_zip64_locator_and_record_bounds_and_disks_are_rejected(self):
        raw = as_zip64(ordinary())
        locator_position = len(raw) - END.size - LOCATOR.size
        record_position = locator_position - ZIP64_END.size
        for position, format, value in ((locator_position + 4, '<L', 1),
                                        (locator_position + 8, '<Q', 2**63),
                                        (locator_position + 16, '<L', 2),
                                        (record_position + 4, '<Q', 43),
                                        (record_position + 16, '<L', 1)):
            with self.subTest(position=position):
                modified = bytearray(raw)
                struct.pack_into(format, modified, position, value)
                self.rejected(bytes(modified))

    def test_zip64_shadow_declarations_and_missing_record_are_rejected(self):
        raw = as_zip64(ordinary())
        self.rejected(footer(raw, size=1))
        self.rejected(footer(ordinary(), size=0xffffffff, offset=0xffffffff))
        truncated = bytearray(raw)
        position = len(raw) - END.size - LOCATOR.size - ZIP64_END.size
        truncated[position:position + 4] = b'FAIL'
        self.rejected(bytes(truncated))

    def test_central_record_variable_lengths_and_local_offsets_are_checked(self):
        raw = ordinary()
        end = END.unpack(raw[-END.size:])
        for position, format, value in ((end[6] + 28, '<H', 65535),
                                        (end[6] + 30, '<H', 65535),
                                        (end[6] + 42, '<L', end[6])):
            modified = bytearray(raw)
            struct.pack_into(format, modified, position, value)
            self.rejected(bytes(modified))

    def test_central_inventory_byte_totals_are_checked_before_decode(self):
        self.rejected(ordinary(), code='too_large', limits=replace(PackageLimits(), max_bytes=1))

    def test_long_and_deep_paths_fail_before_zipfile_or_staging(self):
        for name in ('a' * 1025, 'ą' * 600, 'folder/' * 65 + 'file.txt', 'a/' * 16000 + 'file.txt'):
            with self.subTest(name_length=len(name)):
                self.path.write_bytes(ordinary(names=[name]))
                with patch('scriptneko.project_packages.engine.zipfile.ZipFile', side_effect=AssertionError('Must not parse')):
                    with self.assertRaises(PackageError) as rejected:
                        PackageEngine().preview(self.path)
                self.assertEqual(rejected.exception.code, 'too_large')

    def test_aggregate_path_prefix_bytes_and_count_fail_before_zipfile(self):
        for limits, names in (
                (replace(PackageLimits(), max_path_prefix_bytes=20), ['root/file.txt']),
                (replace(PackageLimits(), max_files=2), ['one/two/file.txt', 'three/four/file.txt'])):
            with self.subTest(names=names):
                self.path.write_bytes(ordinary(names=names))
                with patch('scriptneko.project_packages.engine.zipfile.ZipFile', side_effect=AssertionError('Must not parse')):
                    with self.assertRaises(PackageError) as rejected:
                        PackageEngine(limits=limits).preview(self.path)
                self.assertEqual(rejected.exception.code, 'too_large')

    def test_valid_nested_native_paths_and_shared_prefix_budget(self):
        self.check(ordinary(names=['data/native-game-assets.json', 'native/' + 'a' * 64 + '.bin',
                                  'project/documents/0123456789abcdef/scene.cst',
                                  'project/日本語/scenario.cst']))
        self.check(ordinary(names=['p/' * 63 + 'last.txt']))
        names = ZipPaths(PackageLimits())
        names.add('shared/one')
        names.add('shared/two')
        expected = 2 * (len('shared') + len('shared/one') + len('shared/two'))
        self.assertEqual(names.prefix_bytes, expected)
        self.assertEqual(len(names.spellings), 3)

    def test_path_policy_rejects_collisions_without_normalization_aliases(self):
        for names in (['folder/a', 'Folder/b'], ['é/a', 'e\u0301/b'], ['FILE', 'file'],
                      ['entry', 'entry/file'], ['entry/file', 'entry']):
            with self.subTest(names=names):
                self.rejected(ordinary(names=names))

