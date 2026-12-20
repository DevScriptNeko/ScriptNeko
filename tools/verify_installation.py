"""Acceptance of an extracted release using its installed interpreter.

Run after Install.ps1 or uv sync, with a NEW output directory. This is a
synthetic QA receipt, not the redacted support report for a real installation.
"""
import argparse
import hashlib
from importlib import metadata
from importlib.util import find_spec
import json
import os
from pathlib import Path, PurePosixPath
import platform
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]

# Compact releases store test code only in their verified source capsule.
# Copy just the two suites and the fixtures they import, never user content.
ACCEPTANCE_FILES = (
    'test_operations.py', 'test_recovery.py', 'test_plugin_app.py', 'fixture_data.py',
    'test_game_asset_exports.py', 'test_game_asset_imports.py', 'test_game_asset_workspace.py',
)


def _compact(root, manifest, tests):
    # The receipt is deliberately launched with -I. Import sibling tools only
    # from this script's directory, independent of the working directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from distribution_layout import APPLICATION_ROOT, verify_package as verify_distribution
        from source_archive import ARCHIVE_NAME, SourceArchive
        outer = root.parent.parent
        if root != outer / APPLICATION_ROOT:
            raise ValueError('Unexpected compact application location')
        result = verify_distribution(outer)
        if tests is not None:
            tests.mkdir(exist_ok=False)
            with SourceArchive(root / ARCHIVE_NAME, manifest['source_delivery']) as source:
                for name in ACCEPTANCE_FILES:
                    data = source.read('tests/' + name, 4 * 1024 * 1024)
                    with (tests / name).open('xb') as stream:
                        stream.write(data)
        return result
    finally:
        sys.path.pop(0)


def verify_package(root, *, tests=None):
    """Tie this receipt to the bytes shipped, before any test changes files."""
    manifest_path = root / 'RELEASE.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if not isinstance(manifest, dict) or type(manifest.get('format')) is not int:
        raise ValueError('Invalid release manifest')
    if manifest['format'] == 2:
        return _compact(root, manifest, tests)
    if manifest['format'] != 1 or not isinstance(manifest.get('files'), dict):
        raise ValueError('Invalid release manifest')
    files = manifest['files']
    if not {'app.py', 'Install.ps1', 'Start.ps1', 'uv.lock', 'pyproject.toml'} <= files.keys():
        raise ValueError('Incomplete release')
    for name, digest in files.items():
        relative = PurePosixPath(name)
        if (relative.is_absolute() or relative.as_posix() != name or '..' in relative.parts
                or '\\' in name or ':' in name):
            raise ValueError('Invalid release path')
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
            raise ValueError('Release file escapes package')
        with path.open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        if actual != digest:
            raise ValueError('Release contents changed')
    return {'version': manifest['version'], 'files': len(files),
            'manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest()}


def verify_runtime(root, profile, gemini):
    if Path(sys.prefix).resolve() != (root / '.venv').resolve():
        raise ValueError('Use the interpreter installed in the extracted release')
    import scriptneko
    launcher = find_spec('app')
    if (launcher is None or launcher.origin is None or Path(launcher.origin).resolve() != root / 'app.py'
            or Path(scriptneko.__file__).resolve() != root / 'src/scriptneko/__init__.py'):
        raise ValueError('Imports resolve outside the extracted release')
    bundled = find_spec('plugins')
    if (bundled is None or bundled.origin is None
            or Path(bundled.origin).resolve() != root / 'plugins/__init__.py'):
        raise ValueError('Bundled plugins resolve outside the extracted release')
    versions = {name: metadata.version(name) for name in ('scriptneko', 'flask', 'waitress')}
    try:
        google_version = metadata.version('google-genai')
    except metadata.PackageNotFoundError:
        google_version = None
    if bool(google_version) != gemini:
        raise ValueError('Google SDK installation differs from the requested profile')
    if 'tkinter' in sys.modules:
        raise ValueError('Server import loaded Tk')
    if profile == 'desktop':
        if os.name != 'nt':
            raise ValueError('Desktop receipt requires Windows')
        import tkinter
        versions['tk'] = tkinter.Tcl().eval('info patchlevel')
    return {'python': platform.python_version(), 'platform': platform.system(),
            'architecture': platform.machine(), 'profile': profile,
            'google-genai': google_version, 'packages': versions}


def run_step(name, command, output, *, cwd, timeout=600):
    started = time.monotonic()
    record = {'name': name, 'status': 'failed', 'log': name + '.log'}
    environment = {k: v for k, v in os.environ.items()
                   if not k.upper().startswith(('SCRIPTNEKO_', 'PYTHON'))}
    environment['PYTHONIOENCODING'] = 'utf-8'
    try:
        with (output / record['log']).open('xb') as log:
            with subprocess.Popen(command, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                    start_new_session=os.name != 'nt') as process:
                try:
                    process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    # Windows venv Python may be a launcher with a child interpreter.
                    # Kill the owned tree while its parent still exists, then reap it.
                    try:
                        if os.name == 'nt':
                            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=15,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
                        else:
                            os.killpg(process.pid, signal.SIGKILL)
                    finally:
                        # Never let Popen.__exit__ wait indefinitely if tree cleanup failed.
                        if process.poll() is None:
                            process.kill()
                        process.wait(timeout=15)
                    record['reason'] = 'timeout'
                record['returncode'] = process.returncode
                if process.returncode == 0 and 'reason' not in record:
                    record['status'] = 'passed'
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        record['reason'] = 'process_cleanup_failed'
    except OSError:
        record['reason'] = 'process_or_log_unavailable'
    record['seconds'] = round(time.monotonic() - started, 3)
    return record


def verify_installation(output, *, profile, gemini):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    receipt = {'format': 1, 'status': 'failed', 'steps': []}
    try:
        acceptance = output / 'acceptance'
        receipt['release'] = verify_package(ROOT, tests=acceptance)
        suite = str(acceptance) if receipt['release'].get('layout') == 'compact' else 'tests'
        receipt['runtime'] = verify_runtime(ROOT, profile, gemini)
        commands = (
            ('smoke', ['tools/release_smoke.py', str(output / 'synthetic workspace')]),
            ('operations', ['-m', 'unittest', 'discover', '-s', suite, '-p', 'test_operations.py', '-v']),
            ('recovery', ['-m', 'unittest', 'discover', '-s', suite, '-p', 'test_recovery.py', '-v']),
            *((f'restart-{profile}', ['tools/verify_restart.py', '--output', str(output / f'restart-{profile}'),
                '--profile', profile, '--launcher', 'powershell' if os.name == 'nt' else 'source'])
              for profile in ('local', 'team')),
        )
        # Independent checks still run after a failed check, preserving evidence.
        for name, arguments in commands:
            step = run_step(name, [sys.executable, '-I', *arguments], output, cwd=ROOT)
            receipt['steps'].append(step)
            print(name + ': ' + step['status'], flush=True)
        if all(step['status'] == 'passed' for step in receipt['steps']):
            receipt['status'] = 'passed'
    except (OSError, ValueError, KeyError, ImportError) as error:
        # Never put arbitrary exception text or environment values in the JSON.
        receipt['preflight_error'] = type(error).__name__
        print('Package/runtime preflight failed; check hashes and installed profile.', file=sys.stderr)
    finally:
        with (output / 'receipt.json').open('x', encoding='utf-8') as stream:
            json.dump(receipt, stream, indent=2)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--profile', required=True, choices=('server', 'desktop'))
    parser.add_argument('--gemini', action='store_true')
    args = parser.parse_args()
    result = verify_installation(args.output, profile=args.profile, gemini=args.gemini)
    raise SystemExit(0 if result['status'] == 'passed' else 1)
