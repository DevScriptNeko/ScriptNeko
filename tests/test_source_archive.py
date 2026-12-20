"""Full source capsule boundaries use only tiny, disposable synthetic files."""
import hashlib
import json
from pathlib import Path
import stat
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import source_archive as source
from source_snapshot import restore


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class SourceArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.files = {'app.py': b'# synthetic app', 'tests/test_example.py': b'# synthetic test',
                      'docs/development/report.md': b'Synthetic internal report'}
        for name, raw in self.files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.hashes = {name: sha(raw) for name, raw in self.files.items()}
        self.path = self.root / 'source.zip'

    def make(self, members=None, *, raw_manifest=None, hashes=None, count=None):
        members = list(self.files.items()) if members is None else members
        hashes = self.hashes if hashes is None else hashes
        raw_manifest = source.manifest_bytes(hashes) if raw_manifest is None else raw_manifest
        expected = dict(delivery='same-package-source-archive', archive=source.ARCHIVE_NAME,
            manifest=source.MANIFEST_NAME, manifest_sha256=sha(raw_manifest),
            source_files=len(hashes) if count is None else count, instructions='SOURCE.txt')
        with warnings.catch_warnings(), zipfile.ZipFile(self.path, 'w') as archive:
            warnings.simplefilter('ignore', UserWarning)
            for name, raw in members:
                archive.writestr(name, raw)
            archive.writestr(source.MANIFEST_NAME, raw_manifest)
        return expected

    def test_deterministic_complete_source_roundtrips_through_existing_snapshot_restore(self):
        expected = source.create(self.path, self.root, self.hashes)
        second = self.root / 'second.zip'
        self.assertEqual(source.create(second, self.root, self.hashes), expected)
        self.assertEqual(self.path.read_bytes(), second.read_bytes())
        with patch.object(Path, 'mkdir', side_effect=AssertionError('verification must not extract')):
            with source.SourceArchive(self.path, expected) as archive:
                self.assertEqual(archive.files, self.hashes)
                self.assertEqual(archive.read('tests/test_example.py'), self.files['tests/test_example.py'])
                self.assertEqual(archive.digest('docs/development/report.md'), self.hashes['docs/development/report.md'])
        restored = self.root / 'restored'
        self.assertEqual(restore(self.path, restored), len(self.files))
        for name, raw in self.files.items():
            self.assertEqual((restored / name).read_bytes(), raw)

    def test_builder_detects_changed_source_and_never_replaces_an_existing_archive(self):
        (self.root / 'app.py').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'changed while archiving'):
            source.create(self.path, self.root, self.hashes)
        before = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            source.create(self.path, self.root, self.hashes)
        self.assertEqual(self.path.read_bytes(), before)

    def test_generated_archive_and_manifest_cannot_be_recursive_source_members(self):
        for name in (source.ARCHIVE_NAME, source.MANIFEST_NAME):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'recursively'):
                source.create(self.path, self.root, self.hashes | {name: sha(b'anything')})

    def test_literal_patcher_closure_requires_every_original_member_without_aliases(self):
        declaration = 'src/scriptneko/game_patches/source_delivery.py'
        raw = b"BRAND_FILES=('image.svg',)\nSOURCE_FILES=('LICENSE',*BRAND_FILES,'docs/licenses/assets.json')\n"
        files = {declaration:sha(raw),'LICENSE':sha(b'GPL'),'image.svg':sha(b'image'),
                 'docs/licenses/assets.json':sha(b'{}')}
        selected = {name:name for name in files}
        source.require_patcher_projection(files,selected,lambda name,maximum:raw)
        for changed in ({name:original for name,original in selected.items()if name!='LICENSE'},
                        selected|{'image.svg':'another.svg'},
                        {name:original for name,original in selected.items()if name!='docs/licenses/assets.json'}):
            with self.subTest(mapping=changed), self.assertRaisesRegex(ValueError,'exact patcher source closure'):
                source.require_patcher_projection(files,changed,lambda name,maximum:raw)
        with self.assertRaisesRegex(ValueError,'Invalid explicit'):
            source.require_patcher_projection(files,selected,lambda name,maximum:b'SOURCE_FILES=[]')
        with patch.object(source,'MAX_PATCHER_DECLARATION_BYTES',2), self.assertRaisesRegex(ValueError,'byte limit'):
            source.require_patcher_projection(files,selected,lambda name,maximum:raw)

    def test_traversal_aliases_duplicate_and_file_directory_collisions_are_rejected(self):
        cases = ['../escape', '/absolute', 'C:/drive', 'folder\\escape', 'NUL.txt', 'folder/../escape']
        for name in cases:
            expected = self.make([('app.py', b'a'), (name, b'b')])
            if '\\' in name:
                # Windows ZipInfo normalizes the host separator when writing;
                # mutate both stored names to represent an incoming unsafe ZIP.
                self.path.write_bytes(self.path.read_bytes().replace(name.replace('\\', '/').encode(), name.encode()))
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Unsafe'):
                source.SourceArchive(self.path, expected)
        for names in [('app.py', 'app.py'), ('App.py', 'app.py'), ('folder', 'folder/item'), ('Folder/a', 'folder/b')]:
            expected = self.make([(name, b'x') for name in names])
            with self.subTest(names=names), self.assertRaises(ValueError):
                source.SourceArchive(self.path, expected)

    def test_symlinks_directories_and_encrypted_members_are_rejected_without_opening_them(self):
        for mode, name in [(stat.S_IFLNK | 0o777, 'link'), (stat.S_IFDIR | 0o755, 'folder/')]:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = mode << 16
            expected = self.make([(info, b'target')])
            with self.subTest(name=name), self.assertRaises(ValueError):
                source.SourceArchive(self.path, expected)
        expected = self.make()
        raw = bytearray(self.path.read_bytes())
        for signature, offset in ((b'PK\x03\x04', 6), (b'PK\x01\x02', 8)):
            index = raw.index(signature) + offset
            struct.pack_into('<H', raw, index, struct.unpack_from('<H', raw, index)[0] | 1)
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, 'encryption'):
            source.SourceArchive(self.path, expected)

    def test_manifest_and_every_member_are_verified_even_when_delivery_checksum_is_recurated(self):
        for members in ([('app.py', b'different')], list(self.files.items()) + [('extra', b'unknown')]):
            expected = self.make(members)
            with self.subTest(members=members), self.assertRaisesRegex(ValueError, 'members differ'):
                source.SourceArchive(self.path, expected)
        expected = self.make([(name, b'different' if name == 'app.py' else raw) for name, raw in self.files.items()])
        with self.assertRaisesRegex(ValueError, 'member changed'):
            source.SourceArchive(self.path, expected)
        expected = self.make(raw_manifest=b'{"app.py":"' + b'a' * 64 + b'","app.py":"' + b'b' * 64 + b'"}')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            source.SourceArchive(self.path, expected)

    def test_delivery_metadata_cannot_change_archive_identity_count_or_manifest(self):
        expected = self.make()
        for changes in ({'archive': '../source.zip'}, {'manifest': 'other.json'}, {'source_files': True},
                        {'source_files': len(self.files) + 1}, {'manifest_sha256': '0' * 64}, {'url': 'https://example.org'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                source.SourceArchive(self.path, expected | changes)

    def test_count_member_total_and_manifest_limits_fail_closed_before_decompression(self):
        expected = self.make()
        for name, limit in [('MAX_MEMBERS', 2), ('MAX_MEMBER_BYTES', 2), ('MAX_TOTAL_BYTES', 2), ('MAX_MANIFEST_BYTES', 2)]:
            with self.subTest(bound=name), patch.object(source, name, limit), self.assertRaises(ValueError):
                source.SourceArchive(self.path, expected)

    def test_read_has_an_independent_limit_and_cannot_borrow_unlisted_files(self):
        expected = self.make()
        with source.SourceArchive(self.path, expected) as archive:
            with self.assertRaisesRegex(ValueError, 'byte limit'):
                archive.read('app.py', 2)
            for name in ('../outside', source.MANIFEST_NAME, 'unknown'):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'not allowlisted'):
                    archive.read(name)
        self.path.unlink()  # reader ownership is closed on Windows too.


if __name__ == '__main__':
    unittest.main()
