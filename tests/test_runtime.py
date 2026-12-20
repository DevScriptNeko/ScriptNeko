"""Interpreter rejection precedes application imports and synthetic data access."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scriptneko import platform_requirements

ROOT = Path(__file__).resolve().parents[1]


class RuntimeTests(unittest.TestCase):
    def test_only_patched_final_releases_in_the_supported_minor_are_accepted(self):
        for version in ((3, 14, 8, 'final', 0), (3, 14, 9, 'final', 0)):
            with self.subTest(version=version):
                self.assertTrue(platform_requirements.is_supported_runtime(version))
        for version in ((3, 13, 99, 'final', 0), (3, 14, 7, 'final', 0),
                        (3, 14, 8, 'alpha', 1), (3, 14, 8, 'beta', 1),
                        (3, 14, 8, 'candidate', 1), (3, 15, 0, 'alpha', 1),
                        (3, 15, 0, 'final', 0), (3, 14, 8)):
            with self.subTest(version=version):
                self.assertFalse(platform_requirements.is_supported_runtime(version))
                with patch.object(platform_requirements, 'sys', SimpleNamespace(version_info=version)):
                    with self.assertRaisesRegex(RuntimeError, 'final Python release'):
                        platform_requirements.require_supported_runtime()

    def test_standalone_helper_runs_without_site_hooks_or_project_dependencies(self):
        with tempfile.TemporaryDirectory(prefix='neko isolated runtime ') as directory:
            root = Path(directory)
            marker = root / 'hook-ran'
            (root / 'sitecustomize.py').write_text(
                f'from pathlib import Path\nPath({str(marker)!r}).touch()\n', encoding='utf-8')
            environment = dict(os.environ, PYTHONPATH=str(root))
            result = subprocess.run(
                [sys.executable, '-I', '-S', '-B', str(ROOT / 'src/scriptneko/platform_requirements.py')],
                cwd=root, env=environment, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(marker.exists())

    def test_source_entrypoints_reject_old_python_without_an_installed_package(self):
        # -I -S excludes source cwd, script directories and site-packages. run_path
        # preserves that sys.path, so the source wrappers must find their helper.
        program = r'''
import json, os, runpy, sys
from pathlib import Path
root, data, entry = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.version_info = (3, 14, 7, 'final', 0)
def audit(event, args):
    if event in {'sqlite3.connect', 'subprocess.Popen', 'os.mkdir', 'os.remove', 'os.rename', 'os.link'}:
        raise AssertionError('Runtime rejection performed work: ' + event)
    if event == 'open':
        mode, flags = args[1:3]
        if isinstance(mode, str) and any(character in mode for character in 'wax+'):
            raise AssertionError('Runtime rejection wrote a file')
        if isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            raise AssertionError('Runtime rejection opened a write descriptor')
sys.addaudithook(audit)
try:
    if entry.endswith('.py'):
        sys.argv = [entry, '--data-dir', str(data)]
        runpy.run_path(str(root / entry), run_name='__main__')
    else:
        sys.path.insert(0, str(root / 'src'))
        if entry == 'public_factory':
            from scriptneko import create_app
            create_app(data, environ={})
        elif entry == 'direct_factory':
            from scriptneko.bootstrap.factory import create_app
            create_app(data, environ={})
        elif entry == 'direct_cli':
            from scriptneko.bootstrap.cli import main
            main(['--data-dir', str(data), '--print-data-dir'])
        elif entry == 'direct_native':
            from scriptneko.desktop.launcher import main
            main()
        else:
            raise AssertionError('Unknown fixture entrypoint')
except RuntimeError as error:
    if 'requires a final Python release >=3.14.8,<3.15' not in str(error):
        raise
else:
    raise AssertionError('Unsupported runtime was accepted')
forbidden = {'config', 'flask', 'werkzeug', 'source_snapshot',
             'scriptneko.bootstrap.recovery', 'scriptneko.adapters.persistence.migrations',
             'scriptneko.desktop.preferences', 'scriptneko.desktop.transport',
             'scriptneko.localization', 'scriptneko.desktop.windows'}
print(json.dumps(sorted(forbidden.intersection(sys.modules))))
'''
        with tempfile.TemporaryDirectory(prefix='neko rejected runtime ') as directory:
            root = Path(directory)
            for entry in ('app.py', 'tools/installation.py', 'tools/bootstrap_admin.py',
                          'native_overlay.py', 'public_factory', 'direct_factory', 'direct_cli', 'direct_native'):
                with self.subTest(entry=entry):
                    result = subprocess.run(
                        [sys.executable, '-I', '-S', '-B', '-c', program,
                         str(ROOT), str(root / 'data'), entry], cwd=root,
                        capture_output=True, text=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout), [])
                    self.assertEqual(list(root.iterdir()), [])

    def test_recovery_rejects_old_python_before_creating_any_staging(self):
        from scriptneko.bootstrap.recovery import create_backup, verify_backup, restore_backup, prepare_upgrade
        with tempfile.TemporaryDirectory(prefix='neko rejected recovery ') as directory:
            root = Path(directory)
            calls = (
                lambda: create_backup(root / 'data', root / 'new-parent/backup.zip', code_files={}, version='fixture'),
                lambda: verify_backup(root / 'backup.zip'),
                lambda: restore_backup(root / 'backup.zip', root / 'new-parent/restored'),
                lambda: prepare_upgrade(root / 'backup.zip', root / 'new-parent/upgraded',
                                        code_files={}, validate=lambda *args: None),
            )
            with patch.object(platform_requirements, 'sys', SimpleNamespace(version_info=(3, 14, 7, 'final', 0))):
                for call in calls:
                    with self.assertRaisesRegex(RuntimeError, 'Unsupported Python runtime'):
                        call()
                    self.assertEqual(list(root.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
