"""Offline project-identity inspection of a verified recovery snapshot.

Never opens the source database, starts the host, applies migrations or dispatches
work. Recovery owns the installation lease and consolidates copied SQLite WAL.
The new backup is retained even when the report identifies migration blockers.
"""
from contextlib import closing
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile

from .recovery import MANIFEST, create_backup, verify_backup
from scriptneko.adapters.persistence.project_identity_migration import identity_preflight


def preflight(source, archive, *, code_files, version):
    """Create a new recovery bundle and inspect its database in a private copy.

ready is a read-only assessment of the supported current database relations,
not authorization to upgrade the live installation or proof of later K07 gates.
Failures never delete the backup or expose exception text from private data.
"""
    archive = Path(archive).absolute()
    create_backup(source, archive, code_files=code_files, version=version)
    verified = verify_backup(archive)
    with archive.open('rb') as stream:
        archive_hash = file_digest(stream, 'sha256').hexdigest()
    with tempfile.TemporaryDirectory(prefix='.scriptneko-preflight-', dir=archive.parent) as scratch:
        database = Path(scratch).resolve() / 'translator.db'
        with zipfile.ZipFile(archive) as bundle:
            manifest = json.loads(bundle.read(MANIFEST))
            with bundle.open('data/translator.db') as incoming, database.open('xb') as out:
                # Stream large installations without reading the database into RAM.
                shutil.copyfileobj(incoming, out)
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            result = identity_preflight(conn)
    result['recovery'] = {
        'format': verified['format'],
        'files': verified['files'],
        'backup_sha256': archive_hash,
        'database_sha256': manifest['files']['data/translator.db']['sha256'],
        'installation_id_sha256': manifest['files'].get('data/installation-id', {}).get('sha256'),
    }
    return result


def publish_report(result, destination):
    """Publish complete JSON exclusively; a failed write cannot look complete."""
    destination = Path(destination).absolute()
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='.scriptneko-report-',
                                     dir=destination.parent, delete=False) as stream:
        staging = Path(stream.name)
        try:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            staging.unlink()
            raise
    try:
        os.link(staging, destination)
    finally:
        staging.unlink()
