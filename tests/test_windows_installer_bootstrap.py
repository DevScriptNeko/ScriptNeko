"""Actual PowerShell bootstrap failure paths, using only owned synthetic files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which('powershell.exe') if os.name == 'nt' else None


@unittest.skipUnless(POWERSHELL, 'Windows PowerShell bootstrap is Windows-only')
class WindowsInstallerBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='ScriptNeko instalacja Żółć ')))
        self.target = self.root / 'Install.ps1'
        shutil.copyfile(ROOT / 'Install.ps1', self.target)
        self.receipt = self.root / 'receipt.json'
        self.runtime = self.root / '.runtime'
        self.harness = self.root / 'harness.ps1'
        self.harness.write_text('''param([string]$Target, [string]$Receipt, [string]$Mode)
function Invoke-WebRequest {
    param([switch]$UseBasicParsing, [string]$Uri, [string]$OutFile, [int]$TimeoutSec)
    @{TimeoutSec=$TimeoutSec; Uri=$Uri; OutFile=$OutFile} | ConvertTo-Json |
        Set-Content -LiteralPath $Receipt -Encoding UTF8
    [System.IO.File]::WriteAllText($OutFile, 'synthetic incomplete download')
    if ($Mode -eq 'interrupted') { throw 'synthetic interrupted transfer' }
}
function Expand-Archive {
    [System.IO.File]::WriteAllText(($Receipt + '.expanded'), 'must never execute')
    throw 'Unverified archive reached extraction'
}
try {
    & $Target -Profile server
    exit 99
} catch {
    [System.IO.File]::WriteAllText(($Receipt + '.error'), $_.Exception.Message)
    exit 17
}
''', encoding='utf-8-sig')

    def run_installer(self, mode):
        result = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
            '-File', str(self.harness), '-Target', str(self.target), '-Receipt', str(self.receipt),
            '-Mode', mode], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 17, result.stdout.decode(errors='replace') + result.stderr.decode(errors='replace'))
        self.assertFalse(Path(str(self.receipt) + '.expanded').exists())
        self.assertEqual(list(self.runtime.glob('.uv-download-*')), [])
        return result

    def test_interrupted_download_is_bounded_visible_and_does_not_poison_cache(self):
        result = self.run_installer('interrupted')
        request = json.loads(self.receipt.read_text(encoding='utf-8-sig'))
        self.assertEqual(request['TimeoutSec'], 120)
        self.assertTrue(request['Uri'].startswith('https://github.com/astral-sh/uv/releases/download/0.13.0/'))
        self.assertIn(b'Downloading uv', result.stdout)
        self.assertEqual(list(self.runtime.glob('uv-0.13.0-*.zip')), [])
        self.assertIn('synthetic interrupted transfer', Path(str(self.receipt) + '.error').read_text())

    def test_successful_http_response_with_wrong_hash_never_becomes_cached_or_executable(self):
        self.run_installer('wrong-hash')
        self.assertEqual(list(self.runtime.glob('uv-0.13.0-*.zip')), [])
        self.assertIn('verification failed', Path(str(self.receipt) + '.error').read_text())

    def test_tampered_existing_cache_is_preserved_and_rejected_before_execution(self):
        self.runtime.mkdir()
        for architecture in ('x86_64', 'aarch64'):
            (self.runtime / ('uv-0.13.0-uv-' + architecture + '-pc-windows-msvc.zip')).write_bytes(b'synthetic tampered cache')
        self.run_installer('cached')
        self.assertFalse(self.receipt.exists())
        self.assertTrue(all(path.read_bytes() == b'synthetic tampered cache' for path in self.runtime.glob('*.zip')))
        self.assertIn('verification failed', Path(str(self.receipt) + '.error').read_text())


if __name__ == '__main__':
    unittest.main()
