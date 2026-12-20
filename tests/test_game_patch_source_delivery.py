"""Corresponding source travels with the patcher; no game or private data."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from scriptneko.game_patches import RUNTIME_VERSION
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.source_delivery import (
    SOURCE_FILES, SOURCE_NAME, RESOURCE_DIRECTORY, MAX_SOURCE_BYTES,
    embedded_source, evidence, save_source, source_fingerprint, validate_source_bundle,
)

ROOT = Path(__file__).resolve().parents[1]


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_bytes():
    return tool('build_game_patcher').create_source_bundle(ROOT, b'Synthetic dependency notices\n',
        {'python': '3.14.8', 'platform': 'windows-x86_64', 'build_dependencies': {'pyinstaller': '6.22.3'}})


class SourceDeliveryTests(unittest.TestCase):
    def test_deterministic_archive_has_complete_explicit_source_and_build_inputs(self):
        raw = source_bytes()
        self.assertEqual(raw, source_bytes())
        manifest = validate_source_bundle(raw, evidence(raw))
        self.assertEqual(manifest['source_fingerprint'], source_fingerprint(ROOT))
        self.assertEqual(manifest['runtime_version'], RUNTIME_VERSION)
        with ZipFile(BytesIO(raw)) as archive:
            self.assertEqual(set(archive.namelist()), set(SOURCE_FILES) | {'SOURCE_MANIFEST.json', 'THIRD_PARTY_LICENSES.txt'})
            for name in SOURCE_FILES:
                self.assertEqual(archive.read(name), (ROOT / name).read_bytes())
            for required in ('LICENSE', 'LICENSING.md', 'tools/build_game_patcher.py',
                             'tools/game-patcher/requirements.txt', 'tools/game-patcher/README.md',
                             'src/scriptneko/__init__.py', 'src/scriptneko/game_library/steam.py'):
                self.assertIn(required, archive.namelist())
            self.assertFalse(any(name.endswith(('.exe', '.dll', '.db', '.sqlite3')) or
                set(Path(name).parts) & {'.artifacts', '.venv', 'projects', '.env', 'reference', 'data'}
                for name in archive.namelist()))

    def test_extracted_source_imports_the_real_runtime_without_host_or_web_dependencies(self):
        with TemporaryDirectory(prefix='owned-patcher-source-') as temporary:
            root = Path(temporary)
            with ZipFile(BytesIO(source_bytes())) as archive:
                for name in archive.namelist():
                    target = root / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(name))
            # -S excludes the application's editable install and site-packages.
            code = ('import sys; sys.path.insert(0, "src"); '
                    'import scriptneko.game_patches.runtime_gui; '
                    'import scriptneko.game_patches.install; '
                    'import scriptneko.game_patches.embedded; '
                    'assert "flask" not in sys.modules; print("complete")')
            result = subprocess.run([sys.executable, '-S', '-c', code], cwd=root,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), 'complete')

    def test_checksum_missing_member_and_changed_preferred_source_are_rejected(self):
        raw = source_bytes()
        with self.assertRaisesRegex(PatchError, 'source_unavailable'):
            validate_source_bundle(raw + b'changed', evidence(raw))
        for mode in ('missing', 'changed', 'private', 'duplicate', 'wrong_fingerprint'):
            output = BytesIO()
            with ZipFile(BytesIO(raw)) as original, ZipFile(output, 'w', ZIP_DEFLATED) as target:
                for name in original.namelist():
                    if mode == 'missing' and name == 'LICENSE':
                        continue
                    data = original.read(name)
                    if mode == 'changed' and name == 'src/scriptneko/game_patches/install.py':
                        data += b'\n# modified without new source evidence\n'
                    if mode == 'wrong_fingerprint' and name == 'SOURCE_MANIFEST.json':
                        value = json.loads(data)
                        value['source_fingerprint'] = 'f' * 64
                        data = json.dumps(value).encode()
                    target.writestr(name, data)
                if mode == 'private':
                    target.writestr('../private.txt', b'forbidden')
                elif mode == 'duplicate':
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter('ignore', UserWarning)
                        target.writestr('LICENSE', b'duplicate')
            changed = output.getvalue()
            with self.subTest(mode=mode), self.assertRaisesRegex(PatchError, 'source_unavailable'):
                validate_source_bundle(changed, evidence(changed))

    def test_source_limits_prevent_large_or_unknown_archives(self):
        for raw in (b'', b'not zip', b'x' * (MAX_SOURCE_BYTES + 1)):
            with self.subTest(length=len(raw)), self.assertRaisesRegex(PatchError, 'source_unavailable'):
                validate_source_bundle(raw, evidence(raw))

    def test_host_refuses_missing_tampered_or_unbound_source_beside_trusted_runtime(self):
        import scriptneko.game_patches.package_build as package_build
        raw, notices, executable = source_bytes(), b'Synthetic dependency notices\n', b'MZfixture'
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runtime = root / 'static/runtime/game-patcher'
            runtime.mkdir(parents=True)
            (runtime / 'ScriptNekoPatcher.exe').write_bytes(executable)
            (runtime / 'THIRD_PARTY_LICENSES.txt').write_bytes(notices)
            source = runtime / SOURCE_NAME
            source.write_bytes(raw)
            receipt = {'schema_version': 1, 'runtime_version': RUNTIME_VERSION,
                'platform': 'windows-x86_64', 'executable': 'ScriptNekoPatcher.exe', **evidence(executable),
                'source_fingerprint': source_fingerprint(ROOT), 'license_size': len(notices),
                'license_sha256': evidence(notices)['sha256'], 'source_bundle': SOURCE_NAME,
                'source_bundle_size': len(raw), 'source_bundle_sha256': evidence(raw)['sha256']}
            (runtime / 'runtime.json').write_text(json.dumps(receipt))
            fake_file = str(root / 'src/scriptneko/game_patches/package_build.py')
            with patch.object(package_build, '__file__', fake_file), patch.object(
                    package_build, 'source_fingerprint', return_value=receipt['source_fingerprint']):
                self.assertEqual(package_build.runtime_resource(), (runtime / 'ScriptNekoPatcher.exe', evidence(executable)))
                source.write_bytes(raw + b'tampered')
                with self.assertRaisesRegex(PatchError, 'runtime_unavailable'):
                    package_build.runtime_resource()
                source.unlink()
                with self.assertRaisesRegex(PatchError, 'runtime_unavailable'):
                    package_build.runtime_resource()

    def test_saved_source_is_byte_exact_new_file_and_never_extracts_members(self):
        raw = source_bytes()
        with TemporaryDirectory() as temporary, patch(
                'scriptneko.game_patches.source_delivery.embedded_source', return_value=raw):
            destination = Path(temporary) / SOURCE_NAME
            self.assertEqual(save_source(destination), evidence(raw))
            self.assertEqual(destination.read_bytes(), raw)
            with self.assertRaisesRegex(PatchError, 'source_save_failed'):
                save_source(destination)
            self.assertEqual(destination.read_bytes(), raw)
            self.assertEqual([item.name for item in Path(temporary).iterdir()], [SOURCE_NAME])

    def test_frozen_resources_need_exact_receipt_and_do_not_read_game_paths(self):
        raw = source_bytes()
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            resources = root / RESOURCE_DIRECTORY
            resources.mkdir()
            target = resources / SOURCE_NAME
            target.write_bytes(raw)
            metadata = resources / 'source.json'
            metadata.write_text(json.dumps({'format': 1, 'runtime_version': RUNTIME_VERSION, **evidence(raw)}))
            with patch.object(sys, 'frozen', True, create=True), patch.object(sys, '_MEIPASS', str(root), create=True):
                self.assertEqual(embedded_source(), raw)
                target.write_bytes(raw + b'tampered')
                with self.assertRaisesRegex(PatchError, 'source_unavailable'):
                    embedded_source()
                target.write_bytes(raw)
                metadata.write_text('{}')
                with self.assertRaisesRegex(PatchError, 'source_unavailable'):
                    embedded_source()

    def test_source_cli_does_not_require_manifest_game_or_network(self):
        entry = tool('game_patcher_entry')
        raw = source_bytes()
        with TemporaryDirectory() as temporary, patch(
                'scriptneko.game_patches.source_delivery.embedded_source', return_value=raw):
            target = Path(temporary) / SOURCE_NAME
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(entry.main(['--extract-source', str(target)]), 0)
            self.assertEqual(target.read_bytes(), raw)
            self.assertEqual(json.loads(output.getvalue()), {'ok': True, 'result': {'source_saved': True, **evidence(raw)}})
            for arguments in (['--game', 'x'], ['--package', 'x'], ['--backup']):
                with patch('sys.stderr', StringIO()), self.assertRaises(SystemExit) as caught:
                    entry.main(['--extract-source', str(target), *arguments])
                self.assertEqual(caught.exception.code, 2)

    def test_custom_readme_cannot_remove_the_offline_source_instructions(self):
        from scriptneko.game_patches.package_build import _readme
        manifest = {'locale': 'pl', 'branding': {'readme_text': 'Własna instrukcja'}}
        text = _readme(manifest, b'License notice').decode('utf-8')
        self.assertTrue(text.startswith('Własna instrukcja'))
        self.assertIn('--extract-source ScriptNekoPatcher-source.zip', text)
        self.assertIn('Zapisz źródła patchera', text)
        self.assertIn('License notice', text)


if __name__ == '__main__':
    unittest.main()
