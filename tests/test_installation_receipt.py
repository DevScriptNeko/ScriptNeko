"""Release QA rejects changed packages and retains failure evidence."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from build_release import build
import verify_installation as receipt


class InstallationReceiptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_real_candidate_validation_does_not_write_bytecode(self):
        import installation

        code = self.root / 'synthetic candidate'
        package = code / 'src/scriptneko'
        package.mkdir(parents=True)
        data = self.root / 'candidate data'
        data.mkdir()
        (package / '__init__.py').write_text('''
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

def create_app(directory, environ):
    assert environ == {}
    data = Path(directory)
    def load(plugin_id):
        assert plugin_id == 'fixture'
        (data / 'loaded').write_text('validated', encoding='utf-8')
    def close():
        (data / 'closed').write_text('closed', encoding='utf-8')
    runtime = SimpleNamespace(
        config={'PLUGINS': {'fixture': {'enabled': True}}, 'UI_TEMPLATE': 'neko'},
        plugins=SimpleNamespace(records={'fixture': {'error': None}},
                                enabled=lambda plugin_id: True, load=load),
        context=nullcontext, appearance=SimpleNamespace(templates={'neko': {}}),
        close=close)
    return SimpleNamespace(extensions={'scriptneko': runtime})
''', encoding='utf-8')
        self.assertEqual(list(code.rglob('__pycache__')), [])
        # validate_candidate intentionally strips PYTHON* variables. Its real
        # isolated child must preserve code even when this parent setting is lost.
        with patch.dict('os.environ', {'PYTHONDONTWRITEBYTECODE': '1'}):
            installation.validate_candidate(code, data)
        self.assertEqual((data / 'loaded').read_text(encoding='utf-8'), 'validated')
        self.assertEqual((data / 'closed').read_text(encoding='utf-8'), 'closed')
        self.assertEqual(list(code.rglob('__pycache__')), [])
        self.assertEqual(list(code.rglob('*.pyc')), [])

    def package(self):
        source = self.root / 'source'
        source.mkdir()
        names = ['app.py', 'Install.ps1', 'Start.ps1', 'uv.lock', 'pyproject.toml']
        for name in names:
            (source / name).write_text('[project]\nversion="1.0"\n' if name == 'pyproject.toml' else '', encoding='utf-8')
        (source / 'source-manifest.json').write_text(json.dumps({'files': names, 'trees': {}}))
        build(self.root / 'package.zip', source, layout='source')
        extracted = self.root / 'extracted package'
        with zipfile.ZipFile(self.root / 'package.zip') as archive:
            archive.extractall(extracted)
        return extracted

    def test_runtime_checks_launcher_origin_without_importing_launcher(self):
        import scriptneko
        # Model an installed release without executing app.py or loading Tk.
        with patch.object(sys, 'prefix', str(self.root / '.venv')), \
             patch.dict(sys.modules), \
             patch.object(scriptneko, '__file__', str(self.root / 'src/scriptneko/__init__.py')), \
             patch.object(receipt.metadata, 'version', return_value='fixture'), \
             patch.object(receipt, 'find_spec', side_effect=[
                 SimpleNamespace(origin=str(self.root / 'app.py')),
                 SimpleNamespace(origin=str(self.root / 'plugins/__init__.py')),
             ]) as find:
            sys.modules.pop('tkinter', None)
            result = receipt.verify_runtime(self.root, 'server', True)
            self.assertEqual(result['profile'], 'server')
            self.assertEqual([item.args[0] for item in find.call_args_list], ['app', 'plugins'])
            find.side_effect = [SimpleNamespace(origin=str(self.root / 'app.py')), None]
            with self.assertRaisesRegex(ValueError, 'plugins'):
                receipt.verify_runtime(self.root, 'server', True)
            find.side_effect = None
            for origin in (None, str(self.root.parent / 'app.py')):
                find.return_value = SimpleNamespace(origin=origin)
                with self.assertRaisesRegex(ValueError, 'outside'):
                    receipt.verify_runtime(self.root, 'server', True)

    def test_modified_release_fails_preflight_and_writes_failed_receipt(self):
        package = self.package()
        self.assertEqual(receipt.verify_package(package)['version'], '1.0')
        (package / 'app.py').write_text('changed')
        with patch.object(receipt, 'ROOT', package), patch.object(receipt, 'verify_runtime') as runtime:
            result = receipt.verify_installation(self.root / 'report', profile='server', gemini=False)
        runtime.assert_not_called()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['steps'], [])
        self.assertEqual(json.loads((self.root / 'report/receipt.json').read_text())['status'], 'failed')

    def test_manifest_cannot_read_outside_release(self):
        package = self.package()
        manifest = json.loads((package / 'RELEASE.json').read_text())
        manifest['files']['../private'] = 'unused'
        (package / 'RELEASE.json').write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            receipt.verify_package(package)

    def test_subprocess_failure_timeout_and_environment_isolation(self):
        command = [sys.executable, '-I', '-c',
                   "import os; assert 'SCRIPTNEKO_DATA_DIR' not in os.environ; print('synthetic failure'); raise SystemExit(7)"]
        with patch.dict('os.environ', {'SCRIPTNEKO_DATA_DIR': 'never-inherit-live-data'}):
            result = receipt.run_step('failed', command, self.root, cwd=self.root)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['returncode'], 7)
        self.assertIn('synthetic failure', (self.root / 'failed.log').read_text())
        result = receipt.run_step('timeout', [sys.executable, '-I', '-c', 'import time; time.sleep(10)'],
                                  self.root, cwd=self.root, timeout=.1)
        self.assertEqual(result['reason'], 'timeout')

    def test_one_failed_check_does_not_hide_other_results_or_pass_receipt(self):
        package = self.package()
        steps = [{'name': 'smoke', 'status': 'failed'}, {'name': 'operations', 'status': 'passed'},
                 {'name': 'recovery', 'status': 'passed'}, {'name': 'restart-local', 'status': 'passed'},
                 {'name': 'restart-team', 'status': 'passed'}]
        with patch.object(receipt, 'ROOT', package), patch.object(receipt, 'verify_runtime', return_value={}), \
             patch.object(receipt, 'run_step', side_effect=steps) as run:
            result = receipt.verify_installation(self.root / 'report', profile='server', gemini=False)
        self.assertEqual(run.call_count, 5)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(json.loads((self.root / 'report/receipt.json').read_text())['steps'], steps)


if __name__ == '__main__':
    unittest.main()
