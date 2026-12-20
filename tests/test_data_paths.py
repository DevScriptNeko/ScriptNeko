"""One installation selection rule; all paths and processes use synthetic data."""
from contextlib import chdir, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import venv

from scriptneko import create_app
from scriptneko.bootstrap.settings import DataPaths
from tools import bootstrap_admin

ROOT = Path(__file__).resolve().parents[1]


class DataPathsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='neko paths ż ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def environment(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('SCRIPTNEKO_')}
        env.update(LOCALAPPDATA=str(self.root / 'profile'), XDG_DATA_HOME=str(self.root / 'profile'),
                   PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
        return env

    def test_cli_environment_and_empty_values(self):
        env = {'SCRIPTNEKO_DATA_DIR': str(self.root / 'environment')}
        self.assertEqual(DataPaths.select(self.root / 'explicit', environ=env).root, self.root / 'explicit')
        self.assertEqual(DataPaths.select(environ=env).root, self.root / 'environment')
        for empty in ('', '   '):
            with self.subTest(empty=empty), self.assertRaisesRegex(ValueError, 'must not be empty'):
                DataPaths.select(empty, environ=env)
            with self.assertRaisesRegex(ValueError, 'must not be empty'):
                DataPaths.select(environ={'SCRIPTNEKO_DATA_DIR': empty})

    def test_system_defaults_windows_and_linux_with_and_without_environment(self):
        # Replace only this module's OS view, not pathlib's host platform.
        home = self.root / 'home'
        for platform, variable, suffix, fallback in (
            ('nt', 'LOCALAPPDATA', 'ScriptNekoV3/data', 'AppData/Local/ScriptNekoV3/data'),
            ('posix', 'XDG_DATA_HOME', 'scriptneko-v3', '.local/share/scriptneko-v3'),
        ):
            view = SimpleNamespace(name=platform, fspath=os.fspath)
            with self.subTest(platform=platform), patch('scriptneko.bootstrap.settings.os', view), patch.object(Path, 'home', return_value=home):
                self.assertEqual(DataPaths.select(environ={variable: str(self.root / 'profile')}).root,
                                 self.root / 'profile' / suffix)
                self.assertEqual(DataPaths.select(environ={}).root, home / fallback)
        self.assertFalse(home.exists())

    def test_relative_explicit_paths_are_pinned_to_callers_cwd(self):
        with chdir(self.root):
            paths = DataPaths.select('data 日本語', environ={})
        self.assertEqual(paths.root, self.root / 'data 日本語')
        self.assertFalse(paths.root.exists())

    def test_factory_ignores_historical_files_beside_code_and_in_cwd(self):
        import config
        source = self.root / 'old code'
        source.mkdir()
        (source / 'config.json').write_text('{not readable as configuration', encoding='utf-8')
        (source / 'translator.db').write_bytes(b'not a database')
        before = {p.name: p.read_bytes() for p in source.iterdir()}
        env = {'LOCALAPPDATA': str(self.root / 'profile'), 'XDG_DATA_HOME': str(self.root / 'profile')}
        expected = DataPaths.select(environ=env).root
        with chdir(source), patch.object(config, '__file__', str(source / 'config.py')):
            runtime = create_app(environ=env, testing=True).extensions['scriptneko']
        try:
            self.assertEqual(runtime.paths.root, expected)
            self.assertTrue(runtime.paths.database.is_file())
        finally:
            runtime.close()
        self.assertEqual(before, {p.name: p.read_bytes() for p in source.iterdir()})

    def test_explicit_historical_location_preserves_accounts_across_restart(self):
        source = self.root / 'old code'
        source.mkdir()
        (source / 'config.json').write_text('{}', encoding='utf-8')
        bootstrap_admin.bootstrap('owner', 'synthetic-password-123', source)
        for _ in range(2):
            runtime = create_app(source, environ={'SCRIPTNEKO_DATA_DIR': str(self.root / 'wrong')}, testing=True).extensions['scriptneko']
            try:
                self.assertEqual(runtime.paths.root, source)
                with bootstrap_admin.AccountsUnitOfWork(runtime.paths.database) as work:
                    self.assertTrue(work.accounts.has_admin())
            finally:
                runtime.close()
        self.assertFalse((self.root / 'wrong').exists())

    def test_bootstrap_reports_and_uses_shared_selection_before_prompt(self):
        env = self.environment()
        env['SCRIPTNEKO_DATA_DIR'] = str(self.root / 'env data')
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), patch.object(sys, 'argv', ['bootstrap_admin.py']), redirect_stdout(output), patch.object(bootstrap_admin.getpass, 'getpass', return_value='synthetic-password-123'):
            bootstrap_admin.main()
        self.assertIn(str(self.root / 'env data'), output.getvalue())
        with patch.dict(os.environ, env, clear=True), patch.object(sys, 'argv', ['bootstrap_admin.py', '--if-needed']), patch.object(bootstrap_admin.getpass, 'getpass', side_effect=AssertionError('Repeated prompt')):
            bootstrap_admin.main()
        self.assertFalse((self.root / 'profile').exists())

    def test_print_directory_needs_no_dependencies_and_never_initializes_data(self):
        env = self.environment()
        env['SCRIPTNEKO_DATA_DIR'] = str(self.root / 'selected 日本語')
        for extra, expected in (([], self.root / 'selected 日本語'), (['--data-dir', 'relative'], self.root / 'relative')):
            result = subprocess.run([sys.executable, '-S', str(ROOT / 'app.py'), '--print-data-dir', *extra],
                                    cwd=self.root, env=env, capture_output=True, text=True, encoding='utf-8', timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(expected))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_offline_tools_require_explicit_directory_and_use_shared_normalization(self):
        from tools import installation
        with chdir(self.root), patch.dict(os.environ, {'SCRIPTNEKO_DATA_DIR': str(self.root / 'wrong')}):
            self.assertEqual(installation.data_directory('data'), self.root / 'data')
            with patch.dict(os.environ, {'HOME': str(self.root), 'USERPROFILE': str(self.root)}):
                self.assertEqual(installation.data_directory('~/data'), self.root / 'data')
            with self.assertRaises(ValueError):
                installation.data_directory('')
            with self.assertRaises(SystemExit) as missing, redirect_stdout(io.StringIO()), patch('sys.stderr', new_callable=io.StringIO):
                installation.main(['backup', '--output', str(self.root / 'unused.zip')])
            self.assertEqual(missing.exception.code, 2)
        self.assertEqual(list(self.root.iterdir()), [])


@unittest.skipUnless(os.name == 'nt', 'Windows PowerShell launcher')
class PowerShellDataPathsTests(unittest.TestCase):
    setUp = DataPathsTests.setUp
    environment = DataPathsTests.environment

    # Keep launcher setup local to this test: no real server or administrator prompt.
    def test_launcher_pins_selection_for_server_without_separate_bootstrap_from_another_cwd(self):
        release = self.root / 'release 日本語'
        release.mkdir()
        shutil.copyfile(ROOT / 'Start.ps1', release / 'Start.ps1')
        (release / 'src/scriptneko').mkdir(parents=True)
        shutil.copyfile(ROOT / 'src/scriptneko/platform_requirements.py', release / 'src/scriptneko/platform_requirements.py')
        venv.EnvBuilder(with_pip=False).create(release / '.venv')
        (release / 'tools').mkdir()
        recorder = """import json, os, sys
from pathlib import Path
with Path(os.environ['TEST_CALLS']).open('a', encoding='utf-8') as stream:
    stream.write(json.dumps(sys.argv, ensure_ascii=False) + '\\n')
"""
        (release / 'tools/bootstrap_admin.py').write_text(recorder, encoding='utf-8')
        (release / 'app.py').write_text(
            f"import sys\nsys.path.insert(0, {str(ROOT / 'src')!r})\n"
            "if '--print-data-dir' in sys.argv:\n"
            "    from scriptneko.bootstrap.cli import main\n    main()\n    raise SystemExit(0)\n" + recorder,
            encoding='utf-8')
        env = self.environment()
        calls = self.root / 'calls.jsonl'
        env['TEST_CALLS'] = str(calls)
        for arguments, selected in (([], self.root / 'profile/ScriptNekoV3/data'),
                                    ([], self.root / 'environment 日本語'),
                                    (['-DataDir', 'explicit ż'], self.root / 'explicit ż')):
            if selected.name != 'data':
                env['SCRIPTNEKO_DATA_DIR'] = str(self.root / 'environment 日本語')
            result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                                     str(release / 'Start.ps1'), *arguments], cwd=self.root, env=env,
                                    capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
            recorded = [json.loads(line) for line in calls.read_text(encoding='utf-8').splitlines()]
            # The first-run wizard handles administrator setup in the browser.
            # A separate bootstrap_admin.py invocation would prompt twice.
            self.assertEqual([Path(argv[0]).name for argv in recorded], ['app.py'])
            argv, = recorded
            self.assertEqual(argv[argv.index('--data-dir') + 1], str(selected))
            calls.unlink()
            self.assertFalse(selected.exists())
        result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                                 str(release / 'Start.ps1'), '-DataDir', '   '], cwd=self.root, env=env,
                                capture_output=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(calls.exists())


if __name__ == '__main__':
    unittest.main()
