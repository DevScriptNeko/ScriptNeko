"""Self-contained patch EXE reads and installs only disposable synthetic data."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scriptneko.game_patches import RUNTIME_VERSION
from scriptneko.game_patches.delta import ALGORITHM, encode
from scriptneko.game_patches.embedded import COOKIE, COOKIE_MAGIC, inspect_executable, open_member, write_executable
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.install import inspect_release, install_release, recover_release, restore_originals
from scriptneko.game_patches.reader import checked_stream, load_release, validate_manifest


def evidence(raw):
    return {'size': len(raw), 'sha256': sha256(raw).hexdigest()}


def runtime_bytes():
    archive = b'not-executed-synthetic-CArchive'
    return (b'MZ' + b'\0' * 126 + archive + COOKIE.pack(COOKIE_MAGIC, len(archive) + COOKIE.size,
            0, len(archive), 314, b'python314.dll\0'.ljust(64, b'\0')))


class EmbeddedIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='sn-embedded-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runtime = self.root / 'trusted.exe'
        self.runtime.write_bytes(runtime_bytes())
        self.original, self.output = b'Original story\0' * 8000, b'Localized story\0' * 8000
        self.plan = {'schema_version': 1, 'project_id': 'a' * 32, 'source_import_id': 'b' * 32,
                     'files': [{'name': 'data/scene.arc', 'path': 'data/scene.arc', **evidence(self.original)}]}
        self.plan['fingerprint'] = sha256(json.dumps(self.plan, ensure_ascii=False, sort_keys=True,
            separators=(',', ':')).encode()).hexdigest()
        delta = BytesIO()
        encode(BytesIO(self.original), BytesIO(self.output), delta, original_size=len(self.original), output_size=len(self.output))
        self.delta = delta.getvalue()
        self.manifest = {'schema_version': 1, 'runtime_version': RUNTIME_VERSION, 'release_id': 'c' * 32,
            'locale': 'en', 'plan': self.plan,
            'profile': {'profile_id': 'fixture:game', 'profile_version': '1.0.0', 'engine': 'Fixture',
                        'title': 'Synthetic fixture', 'codecs': []},
            'branding': {'title': 'Fixture patch', 'version': '1.0', 'author': '', 'accent': '#9674ed',
                         'welcome': '', 'instructions': '', 'changelog': '', 'credits': '', 'completion': '', 'banner': None},
            'files': [{'name': 'data/scene.arc', 'path': 'data/scene.arc', 'original': evidence(self.original),
                       'output': evidence(self.output), 'payload': {'path': 'payload/0000.snd',
                                                                  'algorithm': ALGORITHM, **evidence(self.delta)}}]}
        validate_manifest(self.manifest)

    def executable(self, manifest=None, extra=None):
        folder = self.root / ('stage-' + str(len(list(self.root.glob('stage-*')))))
        folder.mkdir()
        entries = {}
        raw_members = {'patch.json': json.dumps(manifest or self.manifest, ensure_ascii=False).encode(),
                       'payload/0000.snd': self.delta}
        raw_members.update(extra or {})
        for relative, raw in raw_members.items():
            source = folder / relative
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(raw)
            entries[relative] = source
        target = self.root / (folder.name + '.exe')
        receipt = write_executable(self.runtime, entries, target, expected_runtime=evidence(runtime_bytes()))
        self.assertEqual(receipt, evidence(target.read_bytes()))
        return target

    def game(self):
        game = self.root / 'game'
        (game / 'data').mkdir(parents=True)
        (game / 'data/scene.arc').write_bytes(self.original)
        return game

    def verified_executable(self):
        executable = self.executable()
        self.assertEqual(load_release(executable), self.manifest)
        with checked_stream(executable, 'payload/0000.snd', evidence(self.delta)) as stream:
            self.assertEqual(stream.read(), self.delta)
        return executable

    def test_read_and_verify_payload_from_only_executable(self):
        self.verified_executable()

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_read_verify_install_restore_and_recover_from_only_executable(self):
        executable = self.verified_executable()
        game = self.game()
        self.assertFalse(inspect_release(executable, game)['pending'])
        result = install_release(executable, game, backup=True)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual((game / 'data/scene.arc').read_bytes(), self.output)
        self.assertEqual(recover_release(executable, game)['status'], 'none')
        restore_originals(executable, game)
        self.assertEqual((game / 'data/scene.arc').read_bytes(), self.original)

    def test_common_runtime_prefix_archive_and_cookie_are_not_modified(self):
        executable = self.executable()
        raw, runtime = executable.read_bytes(), runtime_bytes()
        self.assertEqual(raw[:128], runtime[:128])
        self.assertEqual(raw[-(len(runtime) - 128):], runtime[128:])
        self.assertEqual(inspect_executable(executable), {'patch.json': evidence(json.dumps(self.manifest, ensure_ascii=False).encode()),
                                                        'payload/0000.snd': evidence(self.delta)})

    def test_manifest_data_tamper_is_rejected_against_index_hash(self):
        executable = self.executable()
        raw = executable.read_bytes()
        self.assertIn(b'Fixture patch', raw)
        executable.write_bytes(raw.replace(b'Fixture patch', b'Untrust patch', 1))
        with self.assertRaisesRegex(PatchError, 'invalid_package'):
            load_release(executable)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_payload_tamper_does_not_write_any_game_data(self):
        executable = self.executable()
        raw = executable.read_bytes()
        start = raw.index(self.delta)
        corrupted = bytearray(raw)
        corrupted[start] ^= 1
        executable.write_bytes(corrupted)
        # A valid manifest/index is insufficient: the complete delta is hashed
        # before reconstruction, and every output is proven before any commit.
        game = self.game()
        with self.assertRaisesRegex(PatchError, 'payload_changed'):
            install_release(executable, game)
        self.assertEqual((game / 'data/scene.arc').read_bytes(), self.original)
        self.assertFalse((game / '.scriptneko').exists())

    def test_extra_member_and_manifest_descriptor_mismatch_are_rejected(self):
        executable = self.executable(extra={'payload/0001.snd': b'unexpected'})
        with self.assertRaisesRegex(PatchError, 'invalid_package'):
            load_release(executable)
        manifest = deepcopy(self.manifest)
        manifest['files'][0]['payload']['sha256'] = '1' * 64
        executable = self.executable(manifest)
        with self.assertRaisesRegex(PatchError, 'invalid_package'):
            load_release(executable)

    def test_wrong_runtime_receipt_and_cancellation_remove_only_new_partial_output(self):
        source = self.root / 'patch.json'
        source.write_text('{}', 'utf-8')
        destination = self.root / 'cancelled.exe'
        with self.assertRaisesRegex(PatchError, 'runtime_changed'):
            write_executable(self.runtime, {'patch.json': source}, destination,
                             expected_runtime={'size': len(runtime_bytes()), 'sha256': 'f' * 64})
        self.assertFalse(destination.exists())

        def cancel():
            raise PatchError('aborted')
        with self.assertRaisesRegex(PatchError, 'aborted'):
            write_executable(self.runtime, {'patch.json': source}, destination, checkpoint=cancel)
        self.assertFalse(destination.exists())
        destination.write_bytes(b'preexisting')
        with self.assertRaises(FileExistsError):
            write_executable(self.runtime, {'patch.json': source}, destination)
        self.assertEqual(destination.read_bytes(), b'preexisting')

    def test_staging_reserves_disk_space_and_reports_host_progress(self):
        source = self.root / 'patch.json'
        source.write_text('{}', 'utf-8')
        destination = self.root / 'budget.exe'
        with patch('scriptneko.game_patches.embedded.shutil.disk_usage', return_value=type('Usage', (), {'free': 0})()):
            with self.assertRaisesRegex(PatchError, 'disk_space'):
                write_executable(self.runtime, {'patch.json': source}, destination)
        self.assertFalse(destination.exists())
        events = []
        result = write_executable(self.runtime, {'patch.json': source}, destination,
                                  progress=lambda done, total: events.append((done, total)))
        self.assertTrue(events)
        self.assertEqual(events[-1], (result['size'], None))
        self.assertEqual([event[0] for event in events], sorted(event[0] for event in events))

    def test_member_stream_limits_seek_read_and_expected_evidence(self):
        executable = self.executable()
        with open_member(executable, 'payload/0000.snd', evidence(self.delta)) as stream:
            self.assertEqual(stream.read(7), self.delta[:7])
            self.assertEqual(stream.tell(), 7)
            self.assertEqual(stream.seek(-5, 2), len(self.delta) - 5)
            self.assertEqual(stream.read(999), self.delta[-5:])
            self.assertEqual(stream.read(1), b'')
            for offset, whence in ((-1, 0), (1, 2), (-len(self.delta) - 1, 2)):
                with self.assertRaises(PatchError):
                    stream.seek(offset, whence)
        with self.assertRaisesRegex(PatchError, 'payload_changed'):
            with open_member(executable, 'payload/0000.snd', {'size': len(self.delta), 'sha256': '0' * 64}):
                self.fail('Invalid descriptor was accepted')
        with self.assertRaises(PatchError):
            with open_member(executable, '../patch.json'):
                self.fail('Traversal was accepted')

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_install_cancellation_before_decode_leaves_original_and_no_journal(self):
        executable = self.executable()
        game = self.game()
        def cancel():
            raise PatchError('aborted')
        with self.assertRaisesRegex(PatchError, 'aborted'):
            install_release(executable, game, checkpoint=cancel)
        self.assertEqual((game / 'data/scene.arc').read_bytes(), self.original)
        self.assertFalse((game / '.scriptneko').exists())

    def test_frozen_entry_uses_own_executable_not_parent_directory(self):
        spec = importlib.util.spec_from_file_location('embedded_entry_fixture',
            Path(__file__).resolve().parent.parent / 'tools/game_patcher_entry.py')
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', 'C:/fixture/Patch.exe'), \
                patch('scriptneko.game_patches.runtime_gui.run_gui', return_value=0) as run:
            self.assertEqual(entry.main([]), 0)
            run.assert_called_once_with(Path('C:/fixture/Patch.exe'))

    def test_optional_readme_text_validation(self):
        manifest = deepcopy(self.manifest)
        manifest['branding']['readme_text'] = 'Custom text\n' + 'x' * 19988
        validate_manifest(manifest)
        for value in ('x' * 20001, 'invalid\rtext', 'control\x00', '\ud800', 12):
            manifest['branding']['readme_text'] = value
            with self.subTest(value=repr(value)[:50]), self.assertRaises(PatchError):
                validate_manifest(manifest)


if __name__ == '__main__':
    unittest.main()
