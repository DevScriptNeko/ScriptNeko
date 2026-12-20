"""Export only a locked production interpreter and its installed dependency records.

Run this with a clean --no-dev --all-extras environment on each target OS.
The output is a build input, not a source/ownership or public-release certificate.
SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import sys
import sysconfig
import tomllib
import zipfile

from source_snapshot import ROOT
from distribution_layout import safe_name, validate_names
from audit_runtime import collect as audit_runtime
from release_materials import runtime_dependencies

TARGETS = {'win32': 'windows-x86_64', 'linux': 'linux-x86_64'}
EXCLUDED = {'__pycache__', 'site-packages', 'test', 'tests', 'idle_test'}


def normalize(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def collect_files(base, purelib, distributions):
    """Resolve in-tree runtime links to ordinary files, for portable ZIP extraction."""
    base, purelib = Path(base).resolve(), Path(purelib).resolve()
    selected = {}
    def include(name, source, owner):
        safe_name(name)
        source = Path(source)
        resolved = source.resolve(strict=True)
        if not resolved.is_relative_to(owner) or not resolved.is_file():
            raise ValueError('Runtime input escapes its reviewed tree: ' + name)
        if name in selected and digest(selected[name]) != digest(resolved):
            raise ValueError('Runtime files collide: ' + name)
        selected[name] = resolved
    for source in sorted(base.rglob('*')):
        relative = source.relative_to(base)
        if any(part in EXCLUDED for part in relative.parts) or relative.parts[:2] == ('share','terminfo') or source.suffix in {'.pyc', '.pyo', '.pdb'}:
            continue
        if not source.is_file():
            continue
        if sys.platform == 'linux' and source.name.startswith('_dbm.') and source.suffix == '.so':
            continue  # Optional Sleepycat-linked backend; ScriptNeko uses SQLite.
        # Headers/static archives/pkgconfig are build inputs, not runtime libraries.
        if relative.parts[0] == 'include' or source.suffix == '.a' or 'pkgconfig' in relative.parts:
            continue
        include(relative.as_posix(), source, base)
    site_relative = Path(sysconfig.get_path('purelib')).relative_to(Path(sys.prefix))
    for distribution in distributions:
        if normalize(distribution.metadata['Name']) == 'scriptneko':
            continue  # The editable project shim is replaced by shared source.
        if distribution.files is None:
            raise ValueError('Installed dependency has no RECORD: ' + distribution.metadata['Name'])
        for member in distribution.files:
            source = Path(distribution.locate_file(member))
            if not source.resolve().is_relative_to(purelib):
                # Console wrappers contain installation-specific shebangs and are
                # not called by the application. Native package data stays inside.
                if source.suffix.lower() in {'.dll', '.pyd', '.so', '.dylib'}:
                    raise ValueError('Native dependency escaped site-packages')
                continue
            relative = source.relative_to(purelib)
            if '__pycache__' in relative.parts or source.suffix in {'.pyc', '.pyo'}:
                continue
            include((site_relative / relative).as_posix(), source, purelib)
    validate_names(selected)
    return selected


def portable_windows_records(files, audit):
    """Keep installed wheel entries, omitting only unshipped console wrappers.

    uv generates launchers containing an absolute interpreter path. Their
    hashes in RECORD and the build audit otherwise change with the build path.
    Never edit the original environment or any shipped native binary/notice.
    """
    replacements = {}
    omitted = set()
    pattern = re.compile(r'\.\./\.\./Scripts/[^/\\]+')
    for name, path in files.items():
        if not name.endswith('.dist-info/RECORD'):
            continue
        rows = list(csv.reader(io.StringIO(path.read_text(encoding='utf8'))))
        kept = []
        for row in rows:
            if len(row) != 3:
                raise ValueError('Malformed package RECORD: ' + name)
            if pattern.fullmatch(row[0]):
                if 'Scripts/' + row[0].split('/')[-1] in files:
                    raise ValueError('Console wrapper unexpectedly included in runtime')
                omitted.add(row[0])
            else:
                kept.append(row)
        if len(kept) != len(rows):
            output = io.StringIO()
            csv.writer(output, lineterminator='\n').writerows(kept)
            replacements[name] = output.getvalue().encode()
    for package in audit['packages']:
        package['native_artifacts'] = [
            item for item in package['native_artifacts'] if item['path'] not in omitted
        ]
    audit['native_artifacts'] = sum(len(p['native_artifacts']) for p in audit['packages'])
    audit['omitted_console_wrappers'] = sorted(omitted)
    return replacements


def export_runtime(destination, root=ROOT, *, base_root=None, windows_portable=False):
    root = Path(root).resolve()
    if sys.platform not in TARGETS or platform.machine().lower() not in {'amd64', 'x86_64'}:
        raise ValueError('This build supports actual Windows/Linux x64 only')
    if sys.version_info[:3] != (3, 14, 8):
        raise ValueError('Use the reviewed CPython 3.14.8 runtime')
    if Path(sys.prefix).resolve() == Path(sys.base_prefix).resolve():
        raise ValueError('Run from the isolated production environment, not the base/developer interpreter')
    target = TARGETS[sys.platform]
    project = tomllib.loads((root / 'pyproject.toml').read_text('utf8'))
    lock = tomllib.loads((root / 'uv.lock').read_text('utf8'))
    allowed = runtime_dependencies(project, lock)
    distributions = list(metadata.distributions())
    actual = {normalize(item.metadata['Name']) for item in distributions}
    if extra := actual - allowed - {'scriptneko'}:
        raise ValueError('Nonproduction installed dependencies: ' + ', '.join(sorted(extra)))
    direct = set()
    for requirement in project['project']['dependencies']:
        direct.add(normalize(re.match(r'[A-Za-z0-9_.-]+', requirement)[0]))
    for requirements in project['project'].get('optional-dependencies', {}).values():
        for requirement in requirements:
            direct.add(normalize(re.match(r'[A-Za-z0-9_.-]+', requirement)[0]))
    if missing := direct - actual:
        raise ValueError('Missing selected product extras: ' + ', '.join(sorted(missing)))
    audit = audit_runtime()
    base = Path(base_root or sys.base_prefix).resolve()
    files = collect_files(base, Path(sysconfig.get_path('purelib')), distributions)
    vendor = root / 'tools/vendor/python-runtime' / target
    provenance = json.loads((vendor / 'manifest.json').read_text(encoding='utf8'))
    if provenance.get('target') != target or provenance.get('python') != '3.14.8':
        raise ValueError('Interpreter build notice evidence does not match target')
    for name, expected in provenance['base_files'].items():
        if target == 'linux-x86_64' and Path(name).name.startswith('_dbm.'):
            if name in files: raise ValueError('Sleepycat backend must not be bundled')
            continue
        if name not in files or digest(files[name]) != expected:
            raise ValueError('Interpreter binary differs from reviewed build: ' + name)
    for name, expected in provenance['files'].items():
        source = vendor / name
        if source.is_symlink() or not source.resolve().is_relative_to(vendor.resolve()) or digest(source) != expected:
            raise ValueError('Interpreter notice evidence changed: ' + name)
        files['build-notices/' + name] = source
    files['build-notices/manifest.json'] = vendor / 'manifest.json'
    validate_names(files)
    python = 'python.exe' if sys.platform == 'win32' else 'bin/python3'
    if python not in files:
        raise ValueError('The actual interpreter is missing from the runtime')
    if windows_portable and sys.platform != 'win32':
        raise ValueError('Portable Windows metadata requires a Windows environment')
    records = portable_windows_records(files, audit) if windows_portable else {}
    hashes = {name: digest(source) for name, source in files.items()}
    hashes.update({name: hashlib.sha256(raw).hexdigest() for name, raw in records.items()})
    modes = {name: (0o755 if source.stat().st_mode & 0o111 or name == python else 0o644)
             for name, source in files.items()}
    notice_names = sorted(name for name in files if any(token in Path(name).name.lower()
                          for token in ('license', 'copying', 'notice', 'authors')))
    if not notice_names:
        raise ValueError('Runtime has no local notice material')
    manifest = dict(format=1, target=target, python=python, python_version='3.14.8',
        lock_sha256=hashlib.sha256((root / 'uv.lock').read_bytes()).hexdigest(),
        files=hashes, modes=modes, notices=notice_names,
        packages=[dict(name=row['name'], version=row['version'],
                       license_artifacts=row['license_artifacts']) for row in audit['packages']
                  if normalize(row['name']) != 'scriptneko'],
        audit=audit, native_build_source=provenance, private_data_included=False, omitted_native_modules=provenance['omitted_modules'], omitted_base_data=['Python tests and bytecode caches','base pip/site-packages','development headers/static archives/pkgconfig','legacy share/terminfo terminal-emulation catalogs (application/getpass do not use curses)'],
        source_instructions='Shared application source is in system/app. Dependencies retain their original notices and upstream source references in their metadata. Interpreter/native redistribution source obligations require review of the exact runtime closure before public distribution.',
        public_redistribution_clearance=False)
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError('Runtime archive already exists')
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as output:
            for name, source in sorted(files.items()):
                info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (0o100000 | modes[name]) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                input_file = io.BytesIO(records[name]) if name in records else source.open('rb')
                with input_file as src, output.open(info, 'w', force_zip64=True) as dest:
                    hasher = hashlib.sha256()
                    while chunk := src.read(1024 * 1024):
                        hasher.update(chunk); dest.write(chunk)
                if hasher.hexdigest() != hashes[name]:
                    raise ValueError('Runtime changed during export: ' + name)
            info = zipfile.ZipInfo('RUNTIME.json', (2020, 1, 1, 0, 0, 0))
            info.create_system = 3; info.external_attr = 0o100644 << 16
            output.writestr(info, json.dumps(manifest, indent=2, sort_keys=True).encode())
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return dict(target=target, files=len(files), packages=len(manifest['packages']),
                bytes=destination.stat().st_size, sha256=digest(destination))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--base-root', type=Path, help='Exact reviewed official installation; dependency records still come from the isolated production environment')
    parser.add_argument('--windows-portable', action='store_true',
                        help='Exclude unshipped path-dependent console wrappers from Windows RECORD and audit')
    args = parser.parse_args()
    print(json.dumps(export_runtime(args.output, base_root=args.base_root, windows_portable=args.windows_portable), indent=2))
