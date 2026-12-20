"""Real compact/source launchers run only owned scripts in isolated directories."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / 'tools/distribution'
POWERSHELL = shutil.which('powershell.exe') if os.name == 'nt' else None


class LauncherFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='ScriptNeko launchery Łódź ')
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name).resolve()
        self.package = self.work / 'Paczka ze spacjami Żółć'
        self.package.mkdir()
        self.cwd = self.work / 'Inny katalog roboczy Ą'
        self.cwd.mkdir()
        self.receipt = self.work / 'owned-receipt.json'
        self.environment = {key: value for key, value in os.environ.items()
                            if not key.upper().startswith(('SCRIPTNEKO_', 'PYTHON', 'UV_'))}
        self.environment['SN_TEST_RECEIPT'] = str(self.receipt)
        self.environment['SN_TEST_PYTHON'] = sys.executable
        self.environment['PYTHONIOENCODING'] = 'utf-8'

    def template(self, name):
        shutil.copyfile(TEMPLATES / name, self.package / name)

    def write_inner(self, name, source):
        path = self.package / 'system/app' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding='utf-8', newline='\n')
        return path

    def run_launcher(self, command):
        return subprocess.run(command, cwd=self.cwd, env=self.environment, capture_output=True,
                              timeout=30)


@unittest.skipUnless(POWERSHELL, 'Real Windows PowerShell is unavailable')
class WindowsDistributionLauncherTests(LauncherFixture):
    def powershell(self, name, arguments=()):
        self.template(name)
        return self.run_launcher([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy',
                                  'Bypass', '-File', str(self.package / name), *arguments])

    def read_receipt(self):
        return json.loads(self.receipt.read_text(encoding='utf-8-sig'))

    def test_start_forwards_arguments_exit_code_and_unrelated_working_directory(self):
        self.write_inner('Start.ps1', '''param(
    [string]$DataDir,
    [ValidateSet('local','team')][string]$Profile='local',
    [string]$BindHost='127.0.0.1',
    [int]$Port=20134
)
[ordered]@{DataDir=$DataDir; Profile=$Profile; BindHost=$BindHost; Port=$Port;
    Cwd=(Get-Location).Path} | ConvertTo-Json -Compress |
    Set-Content -LiteralPath $env:SN_TEST_RECEIPT -Encoding UTF8
exit 23
''')
        data = str(self.work / 'Wybrane dane Ę ze spacjami')
        result = self.powershell('Start.ps1', ['-DataDir', data, '-Profile', 'team',
                                             '-BindHost', '0.0.0.0', '-Port', '21437'])
        self.assertEqual(result.returncode, 23, result.stderr.decode(errors='replace'))
        self.assertEqual(self.read_receipt(), {'DataDir': data, 'Profile': 'team',
                                              'BindHost': '0.0.0.0', 'Port': 21437,
                                              'Cwd': str(self.cwd)})
        self.assertFalse(Path(data).exists())

    def test_install_forwards_profile_and_switches_without_changing_cwd(self):
        self.write_inner('Install.ps1', '''param(
    [ValidateSet('server','desktop')][string]$Profile='desktop',
    [switch]$Gemini, [switch]$MCP, [switch]$GameAssets
)
[ordered]@{Profile=$Profile; Gemini=[bool]$Gemini; MCP=[bool]$MCP;
    GameAssets=[bool]$GameAssets; Cwd=(Get-Location).Path} | ConvertTo-Json -Compress |
    Set-Content -LiteralPath $env:SN_TEST_RECEIPT -Encoding UTF8
exit 23
''')
        result = self.powershell('Install.ps1', ['-Profile', 'server', '-Gemini', '-MCP', '-GameAssets'])
        self.assertEqual(result.returncode, 23, result.stderr.decode(errors='replace'))
        self.assertEqual(self.read_receipt(), {'Profile': 'server', 'Gemini': True, 'MCP': True,
                                              'GameAssets': True, 'Cwd': str(self.cwd)})
        result = self.powershell('Install.ps1')
        self.assertEqual(result.returncode, 23, result.stderr.decode(errors='replace'))
        self.assertEqual(self.read_receipt(), {'Profile': 'desktop', 'Gemini': False, 'MCP': False,
                                              'GameAssets': False, 'Cwd': str(self.cwd)})

    def test_missing_subtree_is_actionable_and_does_not_create_app_or_data(self):
        for name in ('Start.ps1', 'Install.ps1'):
            with self.subTest(name=name):
                result = self.powershell(name)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b'Extract the entire ZIP', result.stderr)
                self.assertFalse((self.package / 'system').exists())
                self.assertFalse(self.receipt.exists())


@unittest.skipUnless(os.name != 'nt' and shutil.which('sh'), 'POSIX shell required')
class LinuxDistributionLauncherTests(LauncherFixture):
    def shell(self, name='Start.sh', arguments=()):
        return self.run_launcher(['sh', str(self.package / name), *arguments])

    def test_root_forwards_exact_arguments_exit_code_and_unrelated_cwd(self):
        self.template('Start.sh')
        self.write_inner('Start.sh', '''#!/bin/sh
exec "$SN_TEST_PYTHON" -c 'import json,os,sys; from pathlib import Path; Path(os.environ["SN_TEST_RECEIPT"]).write_text(json.dumps({"args":sys.argv[1:],"cwd":os.getcwd()})); raise SystemExit(23)' "$@"
''')
        arguments = ['--data-dir', str(self.work / 'Dane użytkownika Łódź'), '--profile', 'team',
                     '--host', '0.0.0.0', '--port', '21437', 'literal * ; $ argument']
        result = self.shell(arguments=arguments)
        self.assertEqual(result.returncode, 23, result.stderr.decode(errors='replace'))
        self.assertEqual(json.loads(self.receipt.read_text()), {'args': arguments, 'cwd': str(self.cwd)})

    def test_root_missing_subtree_has_actionable_failure(self):
        self.template('Start.sh')
        result = self.shell()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'Extract the entire ZIP', result.stderr)
        self.assertFalse((self.package / 'system').exists())

    def source_fixture(self):
        # A fake interpreter records calls; no ScriptNeko module or data is opened.
        shutil.copyfile(ROOT / 'Start.sh', self.package / 'Start.sh')
        driver = self.work / 'owned fake interpreter.py'
        driver.write_text('''import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with Path(os.environ['SN_TEST_RECEIPT']).open('a', encoding='utf-8') as output:
    output.write(json.dumps({'args': args, 'cwd': os.getcwd()}) + '\\n')
if args[:2] == ['-I', '-S']:
    raise SystemExit(int(os.environ.get('SN_TEST_REQUIREMENTS_EXIT', '0')))
if '--print-data-dir' in args:
    print(os.environ['SN_TEST_SELECTED_DATA'])
    raise SystemExit(int(os.environ.get('SN_TEST_PROBE_EXIT', '0')))
if '--help' in args or '-h' in args:
    print('usage: owned fixture')
    raise SystemExit(0)
raise SystemExit(23)
''', encoding='utf-8')
        python = self.package / '.venv/bin/python'
        python.parent.mkdir(parents=True)
        python.write_text('#!/bin/sh\nexec "$SN_TEST_PYTHON" "$SN_TEST_DRIVER" "$@"\n',
                          encoding='utf-8', newline='\n')
        python.chmod(0o755)
        self.environment['SN_TEST_DRIVER'] = str(driver)
        self.environment['SN_TEST_SELECTED_DATA'] = str(self.work / 'Resolved dane źródłowe Łódź')

    def source_calls(self):
        return [json.loads(line) for line in self.receipt.read_text(encoding='utf-8').splitlines()]

    def test_source_help_and_path_probe_never_bootstrap_or_start(self):
        self.source_fixture()
        for argument in ('--print-data-dir', '--help', '-h'):
            with self.subTest(argument=argument):
                self.receipt.unlink(missing_ok=True)
                result = self.shell(arguments=[argument])
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
                calls = self.source_calls()
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0]['args'], ['-I', '-S',
                    str(self.package / 'src/scriptneko/platform_requirements.py')])
                self.assertEqual(calls[1]['args'], [str(self.package / 'app.py'), argument])
                self.assertTrue(all(call['cwd'] == str(self.cwd) for call in calls))
                self.assertFalse(Path(self.environment['SN_TEST_SELECTED_DATA']).exists())

    def test_source_normal_start_pins_resolved_data_and_delegates_first_run_to_app(self):
        self.source_fixture()
        supplied = ['--data-dir', str(self.work / 'Supplied dane Ą'), '--profile', 'team',
                    '--host', '0.0.0.0', '--port', '21437']
        result = self.shell(arguments=supplied)
        self.assertEqual(result.returncode, 23, result.stderr.decode(errors='replace'))
        calls = self.source_calls()
        selected = self.environment['SN_TEST_SELECTED_DATA']
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1]['args'], [str(self.package / 'app.py'), *supplied, '--print-data-dir'])
        self.assertEqual(calls[2]['args'], [str(self.package / 'app.py'), *supplied, '--data-dir', selected])
        self.assertTrue(all(call['cwd'] == str(self.cwd) for call in calls))
        self.assertFalse(Path(selected).exists())

    def test_source_requirement_failure_stops_before_data_resolution(self):
        self.source_fixture()
        self.environment['SN_TEST_REQUIREMENTS_EXIT'] = '23'
        result = self.shell()
        self.assertEqual(result.returncode, 23)
        self.assertEqual(len(self.source_calls()), 1)

    def test_source_data_probe_failure_stops_before_server_start(self):
        self.source_fixture()
        self.environment['SN_TEST_PROBE_EXIT'] = '19'
        result = self.shell()
        self.assertEqual(result.returncode, 19)
        self.assertEqual(len(self.source_calls()), 2)

    def test_source_missing_environment_has_actionable_failure(self):
        shutil.copyfile(ROOT / 'Start.sh', self.package / 'Start.sh')
        result = self.shell()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'Follow the Linux installation steps', result.stderr)
        self.assertFalse(self.receipt.exists())


if __name__ == '__main__':
    unittest.main()
