"""Explicit copy migration of an existing data layout; source is never modified."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from .locking import DataDirectoryLock
from .publication import rename_new_directory
from .import_publications import transfer
from .retirement_copy import normalize as normalize_retirements
from .creation_copy import normalize as normalize_creations

FILES = ('config.json', 'projects.json', 'translator.db', 'installation-id', 'error_log_xliff.txt', 'api_communication_log_xliff.txt')
# SQLite holds references to native workspaces and in-flight project transfers.
# Preserve their journals, private sources and upload parts together.
TREES = ('projects', 'game_templates', 'plugin_data', 'devices', 'bin', 'import-recovery',
         'project-retirements', 'project-creations', 'appearance-assets', 'game_assets',
         'native-context-migrations', 'package-transfers')


def migration_plan(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_dir() or destination.exists() or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('Use an existing source and a new, separate destination directory')
    paths = [source / name for name in FILES if (source / name).exists()]
    for name in TREES:
        tree = source / name
        if tree.exists():
            paths.append(tree)
            paths.extend(tree.rglob('*'))
    for path in paths:
        if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(source):
            raise ValueError('Migration does not follow linked paths')
    return source, destination, sorted(p.relative_to(source).as_posix() for p in paths if p.is_file())


def migrate_data(source, destination):
    source, destination, _ = migration_plan(source, destination)
    with DataDirectoryLock(source):
        return _migrate_stopped_data(source, destination)


def _migrate_stopped_data(source, destination):
    source, destination, files = migration_plan(source, destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.scriptneko-migration-', dir=destination.parent)).resolve()
    try:
        for tree in TREES:
            if (source / tree).is_dir():
                (staging / tree).mkdir()
                for directory in (source / tree).rglob('*'):
                    if directory.is_dir():
                        (staging / directory.relative_to(source)).mkdir(parents=True, exist_ok=True)
        for name in files:
            origin, target = source / name, staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if name == 'translator.db':
                # SQLite may create SHM even for a readonly WAL connection. Work
                # on a private copy so no database handle ever touches the source.
                with tempfile.TemporaryDirectory(dir=staging, prefix='.database-input-') as scratch:
                    snapshot = Path(scratch) / 'translator.db'
                    # A stopped legacy installation may still have a hot rollback
                    # journal. Let SQLite undo an interrupted write on the copy.
                    for suffix in ('', '-wal', '-shm', '-journal'):
                        file = Path(str(origin) + suffix)
                        if file.exists():
                            if file.is_symlink() or file.is_junction():
                                raise ValueError('Linked database files are not supported')
                            shutil.copy2(file, Path(str(snapshot) + suffix))
                    with closing(sqlite3.connect(snapshot)) as src:
                        with closing(sqlite3.connect(target)) as dst:
                            src.backup(dst)
                            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                                raise ValueError('Database integrity check failed')
            else:
                shutil.copy2(origin, target, follow_symlinks=False)
        publications = transfer(source, staging)
        normalize_retirements(source, staging)
        normalize_creations(source, staging)
        # Retirement normalization can restore or erase files in this private
        # copy. Hash the resulting snapshot, not the original source listing.
        files = sorted(p.relative_to(staging).as_posix() for p in staging.rglob('*') if p.is_file())
        hashes = {}
        for name in files:
            with (staging / name).open('rb') as stream:
                hashes[name] = hashlib.file_digest(stream, 'sha256').hexdigest()
        (staging / 'MIGRATION.json').write_text(json.dumps({'version': 1, 'files': hashes}, indent=2), encoding='utf-8')
        # rename cannot replace a pre-existing directory on Windows; check again on all OSes.
        if destination.exists():
            raise ValueError('Destination appeared while migrating; no merge performed')
        rename_new_directory(staging, destination)
        return {'files': len(files), 'destination': str(destination), 'import_publications': publications}
    except BaseException:
        # Only remove the freshly allocated staging directory after checking its full path.
        if staging.parent == destination.parent.resolve() and staging.name.startswith('.scriptneko-migration-') and not staging.is_symlink() and not staging.is_junction():
            shutil.rmtree(staging)
        raise
