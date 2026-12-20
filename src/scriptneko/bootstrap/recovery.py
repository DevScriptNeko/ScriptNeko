"""Offline, self-contained recovery bundles. No operation overwrites live data.

Code is supplied by the release/source allowlist, not discovered in user data.
SQLite and its WAL are copied only while holding the host's exclusive lease;
the existing copy adapter consolidates them through SQLite's backup API.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import tempfile
import zipfile

from .locking import DataDirectoryLock
from .publication import rename_new_directory
from .migration import TREES, _migrate_stopped_data
from .import_publications import restore as restore_publications
from scriptneko.adapters.integrity_json import read_evidence
from scriptneko.platform_requirements import require_supported_runtime

FORMAT = 2
MANIFEST = 'RECOVERY.json'
REQUIRED = {'data/config.json', 'data/translator.db', 'code/app.py',
            'code/pyproject.toml', 'code/uv.lock', 'code/source-manifest.json'}
DATA_FILES = {'config.json', 'projects.json', 'translator.db', 'installation-id'}
DATA_TREES = frozenset(TREES)


def safe_name(name):
    """One portable relative file name; never normalize an ambiguous archive."""
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        raise ValueError('Unsafe recovery path')
    path = PurePosixPath(name)
    reserved = {'con', 'prn', 'aux', 'nul', *(f'com{i}' for i in range(1, 10)),
                *(f'lpt{i}' for i in range(1, 10))}
    if path.is_absolute() or path.as_posix() != name or any(
        part in {'.', '..'} or part.endswith((' ', '.'))
        or part.split('.')[0].casefold() in reserved or any(ord(c) < 32 or c in '<>"|?*' for c in part)
        for part in path.parts
    ):
        raise ValueError('Unsafe recovery path')
    return path


def _digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _database_state(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as conn:
        if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('Database integrity check failed')
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='schema_migrations'").fetchone():
            return [list(row) for row in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')]
        return []


def _clean_staging(staging, parent):
    # Only our freshly allocated, verified directory may ever be removed.
    if (staging.parent == parent.resolve() and staging.name.startswith('.scriptneko-recovery-')
            and not staging.is_symlink() and not staging.is_junction()):
        shutil.rmtree(staging)


def _data_name(name):
    path = safe_name(name)
    return path.as_posix() in DATA_FILES or (len(path.parts) > 1 and path.parts[0] in DATA_TREES)


def create_backup(source, destination, *, code_files, version):
    """Create a new bundle; caller supplies {relative code name: source Path}."""
    require_supported_runtime()
    source, destination = Path(source).resolve(), Path(destination).absolute()
    if not source.is_dir() or destination.resolve().is_relative_to(source):
        raise ValueError('Backup must be outside an existing data directory')
    if destination.exists():
        raise FileExistsError('Backup already exists; choose a new filename')
    code = {}
    for name, path in code_files.items():
        safe_name(name)
        path = Path(path)
        if not path.is_file() or path.is_symlink() or path.is_junction():
            raise ValueError('Code files must be regular files')
        code['code/' + name] = path
    if not {n for n in REQUIRED if n.startswith('code/')} <= code.keys():
        raise ValueError('A complete code allowlist is required')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.scriptneko-recovery-', dir=destination.parent)).resolve()
    try:
        with DataDirectoryLock(source):
            copied = _migrate_stopped_data(source, staging / 'data')
            entries = dict(code)
            entries.update({'data/' + p.relative_to(staging / 'data').as_posix(): p
                            for p in (staging / 'data').rglob('*')
                            if p.is_file() and _data_name(p.relative_to(staging / 'data').as_posix())})
            if not REQUIRED <= entries.keys():
                raise ValueError('Configuration or database missing; not an initialized installation')
            state = _database_state(staging / 'data/translator.db')
            directories = sorted('data/' + p.relative_to(staging / 'data').as_posix()
                                 for p in (staging / 'data').rglob('*') if p.is_dir()
                                 and p.relative_to(staging / 'data').parts[0] in DATA_TREES)
            manifest = {'format': FORMAT, 'application_version': version, 'database_schema': state,
                        'directories': directories, 'files': {},
                        'import_publications': copied['import_publications']}
            archive_path = staging / 'bundle.zip'
            # The final hardlink preserves this inode's mode outside staging.
            # Set owner-only permissions at creation, regardless of broad umask.
            with (
                open(archive_path, 'xb', opener=lambda path, flags: os.open(path, flags, 0o600)) as stream,
                # Bound dates only in ZIP metadata. Copied Unix sources may
                # predate 1980 and the manifest authenticates bytes and sizes.
                zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive,
            ):
                seen = set()
                for name, path in sorted(entries.items()):
                    safe_name(name)
                    if name.casefold() in seen:
                        raise ValueError('Recovery file names collide on Windows')
                    seen.add(name.casefold())
                    archive.write(path, name)
                    manifest['files'][name] = {'sha256': _digest(path), 'size': path.stat().st_size}
                archive.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, sort_keys=True))
            # Validate the written bytes before publishing a complete bundle.
            verify_backup(archive_path)
            # Atomic, exclusive publication on the same local filesystem. If
            # hard links are unsupported, fail without exposing a partial ZIP.
            with archive_path.open('r+b') as stream:
                os.fsync(stream.fileno())
            os.link(archive_path, destination)
            return {'format': FORMAT, 'files': len(entries), 'database_schema': state}
    finally:
        _clean_staging(staging, destination.parent)


def _read_manifest(archive):
    # Inspect every central-directory entry before reading even the manifest.
    # Recovery writers use DEFLATED; STORED preserves older/synthetic bundles.
    for entry in archive.infolist():
        if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ValueError('Unsupported recovery compression')
    info = archive.getinfo(MANIFEST)
    if info.file_size > 16 * 1024 * 1024:
        raise ValueError('Recovery manifest too large')
    manifest = read_evidence(archive.read(MANIFEST))
    if not isinstance(manifest, dict) or type(manifest.get('format')) is not int or manifest['format'] not in (1, FORMAT):
        raise ValueError('Unsupported recovery format')
    files = manifest.get('files')
    if not isinstance(files, dict) or not REQUIRED <= files.keys():
        raise ValueError('Incomplete recovery manifest')
    claims = manifest.get('import_publications', [])
    if manifest['format'] == 1 and 'import_publications' in manifest:
        raise ValueError('Format 1 cannot authorize publication recovery')
    if manifest['format'] == FORMAT and 'import_publications' not in manifest:
        raise ValueError('Missing publication recovery metadata')
    if not isinstance(claims, list) or any(not isinstance(name, str) or
            not re.fullmatch(r'import-recovery/[a-f0-9]{64}\.json', name) or 'data/' + name not in files for name in claims):
        raise ValueError('Invalid publication recovery metadata')
    if len(claims) != len(set(claims)):
        raise ValueError('Duplicate publication recovery metadata')
    if not isinstance(manifest.get('application_version'), str) or not isinstance(manifest.get('database_schema'), list):
        raise ValueError('Invalid recovery version metadata')
    directories = manifest.get('directories')
    if not isinstance(directories, list):
        raise ValueError('Invalid recovery directories')
    seen = {n.casefold() for n in files}
    for name in directories:
        path = safe_name(name)
        if len(path.parts) < 2 or path.parts[0] != 'data' or path.parts[1] not in DATA_TREES or name.casefold() in seen:
            raise ValueError('Invalid recovery directory')
        seen.add(name.casefold())
    names = archive.namelist()
    if len(names) != len(set(n.casefold() for n in names)) or set(names) != {*files, MANIFEST}:
        raise ValueError('Recovery entries differ from manifest')
    for name, record in files.items():
        path = safe_name(name)
        if path.parts[0] not in {'code', 'data'} or len(path.parts) < 2:
            raise ValueError('Unexpected recovery entry')
        if path.parts[0] == 'data' and not _data_name('/'.join(path.parts[1:])):
            raise ValueError('Unexpected data entry')
        entry = archive.getinfo(name)
        if entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError('Recovery entries must be regular files')
        if (not isinstance(record, dict) or type(record.get('size')) is not int
                or entry.file_size != record['size'] or not isinstance(record.get('sha256'), str)):
            raise ValueError('Invalid recovery file metadata')
    return manifest


def _verify(archive):
    manifest = _read_manifest(archive)
    for name, record in manifest['files'].items():
        with archive.open(name) as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != record['sha256']:
            raise ValueError('Recovery integrity check failed')
    return manifest


def verify_backup(path):
    """Check all archive bytes, without extracting or disclosing settings."""
    require_supported_runtime()
    with zipfile.ZipFile(path) as archive:
        manifest = _verify(archive)
    return {'format': manifest['format'], 'files': len(manifest['files']),
            'application_version': manifest['application_version'],
            'database_schema': manifest['database_schema']}


def restore_backup(path, destination):
    """Restore paired code/data into a NEW directory, never merge or overwrite."""
    require_supported_runtime()
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('Restore destination must not exist')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.scriptneko-recovery-', dir=destination.parent)).resolve()
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = _verify(archive)
            for name in manifest['directories']:
                (staging / name).mkdir(parents=True, exist_ok=True)
            for name in manifest['files']:
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as incoming, target.open('xb') as out:
                    shutil.copyfileobj(incoming, out)
            if _database_state(staging / 'data/translator.db') != manifest['database_schema']:
                raise ValueError('Database schema does not match recovery manifest')
            restore_publications(staging / 'data', manifest.get('import_publications', []),
                                 manifest['files'], manifest['directories'])
            (staging / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        if destination.exists():
            raise FileExistsError('Restore destination appeared; no merge performed')
        rename_new_directory(staging, destination)
        return {'format': manifest['format'], 'files': len(manifest['files'])}
    finally:
        if staging.exists():
            _clean_staging(staging, destination.parent)


def prepare_upgrade(path, destination, *, code_files, validate):
    """Migrate a private restored copy, then publish only after validation.

    validate(code_dir, data_dir) must run the candidate's factory without
    starting jobs or an HTTP listener. The original recovery archive is the
    rollback pair; it is never modified. No active-installation pointer changes.
    """
    require_supported_runtime()
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('Upgrade destination must not exist')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.scriptneko-recovery-', dir=destination.parent)).resolve()
    try:
        restored = staging / 'candidate'
        restore_backup(path, restored)
        # Keep the paired old source until the new copy has passed validation.
        # It stays in the private staging tree, never mixed into candidate code.
        rename_new_directory(restored / 'code', staging / 'previous-code')
        hashes = {}
        names = set()
        for name, source in sorted(code_files.items()):
            safe_name(name)
            if name.casefold() in names:
                raise ValueError('Candidate file names collide on Windows')
            names.add(name.casefold())
            source = Path(source)
            if not source.is_file() or source.is_symlink() or source.is_junction():
                raise ValueError('Candidate source must be a regular file')
            target = restored / 'code' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target, follow_symlinks=False)
            hashes[name] = _digest(target)
        if not {n.removeprefix('code/') for n in REQUIRED if n.startswith('code/')} <= hashes.keys():
            raise ValueError('Candidate code allowlist is incomplete')
        validate(restored / 'code', restored / 'data')
        state = _database_state(restored / 'data/translator.db')
        receipt = {'format': FORMAT, 'backup_sha256': _digest(Path(path)),
                   'candidate_files': hashes, 'database_schema': state}
        # RECOVERY.json describes the old pair, so it is evidence, not a current
        # data hash manifest after the candidate's migrations have run.
        (restored / MANIFEST).rename(restored / 'PREVIOUS_RECOVERY.json')
        (restored / 'UPGRADE.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        if destination.exists():
            raise FileExistsError('Upgrade destination appeared; no merge performed')
        rename_new_directory(restored, destination)
        return {'format': FORMAT, 'code_files': len(hashes), 'database_schema': state}
    finally:
        _clean_staging(staging, destination.parent)
