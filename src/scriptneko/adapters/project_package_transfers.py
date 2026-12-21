"""Authorized, durable project transfer orchestration.

ZIP codecs never know HTTP or runtime services. This adapter owns the short
installation snapshot boundary, bounded uploads, private staging and recovery
of filesystem publication around a caller-owned SQLite transaction.
"""
from hashlib import sha256
import json
from math import ceil
import re
import shutil
from threading import Condition, RLock
from uuid import uuid4
import zipfile

from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.adapters.persistence.sqlite import connect, mutation_boundary
from scriptneko.adapters.recipe_storage import atomic_write
from scriptneko.project_packages import PackageEngine, PackageError
from scriptneko.project_packages.archive import file_digest, json_bytes, strict_json, tree_snapshot
from scriptneko.project_packages.engine import table_exists
from scriptneko.project_packages.schema import SECTIONS
from scriptneko.sdk.project_transfer import ProjectTransferContext
from scriptneko.services.projects import ProjectError, ProjectsService
from . import native_package_bridge

PART_BYTES = 8 * 1024 * 1024
IDENTITY = re.compile(r'^[a-f0-9]{32}$')
OWNER_FILE = '.scriptneko-package-owner.json'
MAX_PUBLICATION_BYTES = 128 * 1024 * 1024


def _identity(value):
    if not isinstance(value, str) or not IDENTITY.fullmatch(value):
        raise ProjectError('invalid', 'Expected a 32-character operation identity')
    return value


def _context(record):
    values = {key: dict(record.get(key, [])) for key in (
        'document_ids', 'entry_ids', 'character_ids', 'revision_ids', 'version_ids')}
    values['row_ids'] = {key: dict(items) for key, items in record.get('row_ids', {}).items()}
    return ProjectTransferContext(record['source_project_id'], record['target_project_id'], **values)


class ProjectPackageTransfers:
    def __init__(self, runtime, *, engine=None):
        self.runtime = runtime
        self.database = runtime.paths.database
        self.directory = runtime.paths.root / 'package-transfers'
        self.directory.mkdir(mode=0o700, exist_ok=True)
        self.engine = engine or PackageEngine()
        self.executor = runtime.executor(2)
        self.condition = Condition()
        self.lock = RLock()
        self.operation_locks = {}

    def _lock(self, identity):
        _identity(identity)
        with self.lock:
            return self.operation_locks.setdefault(identity, RLock())

    def _directory(self, identity):
        target = self.directory / _identity(identity)
        if target.resolve().parent != self.directory.resolve() or target.is_symlink() or target.is_junction():
            raise ProjectError('invalid', 'Unsafe operation directory')
        return target

    def _remove_private(self, path):
        root, resolved = self.directory.resolve(), path.resolve()
        if resolved == root or not resolved.is_relative_to(root) or path.is_symlink() or path.is_junction():
            raise ProjectError('conflict', 'Unsafe temporary package path')
        if not path.exists():
            return
        if path.is_dir():
            if any(item.is_symlink() or item.is_junction() for item in path.rglob('*')):
                raise ProjectError('conflict', 'Linked operation storage cannot be removed')
            shutil.rmtree(path)
        else:
            path.unlink()

    def _cleanup_completed(self, identity, kind):
        directory = self._directory(identity)
        if not directory.exists():
            return
        for path in directory.iterdir():
            if kind == 'export' and path.name == 'project.zip':
                continue
            self._remove_private(path)

    def _expire(self):
        with connect(self.database) as conn:
            identities = [row[0] for row in conn.execute("SELECT id FROM project_package_operations WHERE updated_at<datetime('now','-7 days') AND status IN ('uploading','preview','completed','failed')")]
        for identity in identities:
            with self._lock(identity), connect(self.database) as conn:
                conn.execute('BEGIN IMMEDIATE')
                row = conn.execute("SELECT 1 FROM project_package_operations WHERE id=? AND updated_at<datetime('now','-7 days') AND status IN ('uploading','preview','completed','failed')", (identity,)).fetchone()
                if not row or (self._directory(identity) / 'publication.json').exists():
                    continue
                self._remove_private(self._directory(identity))
                conn.execute("UPDATE project_package_operations SET status=CASE WHEN kind='import' AND status='completed' THEN 'completed' ELSE 'expired' END,summary=NULL,revision=revision+1,updated_at=CURRENT_TIMESTAMP WHERE id=?", (identity,))
                conn.commit()

    def _authorize(self, conn, actor_id):
        ProjectsService._actor(ProjectsRepository(conn), actor_id, admin=True)

    def _row(self, conn, actor_id, identity):
        self._authorize(conn, actor_id)
        row = conn.execute('SELECT * FROM project_package_operations WHERE id=? AND actor_id=?',
                           (_identity(identity), actor_id)).fetchone()
        if row is None:
            raise ProjectError('not_found', 'Package operation not found')
        return row

    @staticmethod
    def _public(row):
        result = {key: row[key] for key in ('id', 'kind', 'status', 'revision', 'phase', 'progress', 'error_code')}
        for key in ('summary', 'result'):
            result[key] = json.loads(row[key]) if row[key] is not None else None
        return result

    def get(self, actor_id, identity):
        with connect(self.database) as conn:
            return self._public(self._row(conn, actor_id, identity))

    def extensions(self, actor_id, project_id):
        with connect(self.database) as conn:
            ProjectsService._project(ProjectsRepository(conn), actor_id, project_id, admin=True)
            rows = conn.execute('SELECT plugin_id,envelope,status,requires_apply FROM package_extension_payloads WHERE project_id=? ORDER BY plugin_id', (project_id,))
            return [dict(plugin_id=row['plugin_id'], **{key: json.loads(row['envelope'])[key]
                for key in ('plugin_version', 'data_version')},
                status='inactive' if row['status'] == 'inactive' else 'pending' if row['requires_apply'] else 'active') for row in rows]

    def ai_history(self, actor_id, project_id, limit=25, offset=0):
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ProjectError('invalid', 'Archive pagination is invalid')
        with connect(self.database) as conn:
            conn.execute('BEGIN')
            ProjectsService._project(ProjectsRepository(conn), actor_id, project_id, admin=True)
            total = conn.execute('SELECT COUNT(*) FROM package_ai_history WHERE project_id=?', (project_id,)).fetchone()[0]
            rows = conn.execute("SELECT position,json_extract(payload,'$.job') AS job,json_array_length(payload,'$.attempts') AS attempts FROM package_ai_history WHERE project_id=? ORDER BY position LIMIT ? OFFSET ?", (project_id, limit, offset))
            return dict(success=True, items=[dict(position=row['position'], job=json.loads(row['job']), attempts=row['attempts']) for row in rows],
                        total=total, limit=limit, offset=offset)

    def ai_history_detail(self, actor_id, project_id, position):
        with connect(self.database) as conn:
            conn.execute('BEGIN')
            ProjectsService._project(ProjectsRepository(conn), actor_id, project_id, admin=True)
            row = conn.execute('SELECT payload FROM package_ai_history WHERE project_id=? AND position=?', (project_id, position)).fetchone()
            if row is None:
                raise ProjectError('not_found', 'Archived AI history not found')
            value = json.loads(row[0])
            identity = value['participant']
            person = conn.execute('SELECT label FROM package_people WHERE project_id=? AND id=?', (project_id, identity[7:])).fetchone() if identity else None
            return dict(success=True, history=value, username=person[0] if person else None)

    def restore_extensions(self, actor_id, project_id, command):
        if (not isinstance(command, dict) or set(command) != {'plugin_ids'}
                or not isinstance(command['plugin_ids'], list) or not 1 <= len(command['plugin_ids']) <= 100
                or any(not isinstance(value, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', value) for value in command['plugin_ids'])
                or len(set(command['plugin_ids'])) != len(command['plugin_ids'])):
            raise ProjectError('invalid', 'Expected unique portable plugin identities')
        warnings = []
        with mutation_boundary(self.database), self.runtime.plugins.project_transfer_boundary(), connect(self.database) as conn:
            conn.execute('BEGIN IMMEDIATE')
            ProjectsService._project(ProjectsRepository(conn), actor_id, project_id, admin=True)
            for plugin_id in command['plugin_ids']:
                row = conn.execute('SELECT * FROM package_extension_payloads WHERE project_id=? AND plugin_id=?', (project_id, plugin_id)).fetchone()
                if row is None:
                    raise ProjectError('not_found', 'Portable plugin content not found')
                if row['status'] != 'inactive' and not row['requires_apply']:
                    continue  # An explicit replay never replaces an active scope.
                plans = self.runtime.plugins.prepare_project_extensions([json.loads(row['envelope'])], _context(json.loads(row['context'])))
                plan = plans[0]
                warnings.extend(plan['warnings'])
                if plan['status'] == 'ready':
                    state = dict(data=plan['state'], target_plugin_version=plan['target_plugin_version'],
                                 target_data_version=plan['target_data_version'])
                    conn.execute("UPDATE package_extension_payloads SET status='ready',state=?,requires_apply=1 WHERE project_id=? AND plugin_id=?",
                                 (json.dumps(state), project_id, plugin_id))
            conn.commit()
        self.reconcile_extensions(project_id)
        return dict(success=True, items=self.extensions(actor_id, project_id), warnings=warnings)

    def _update(self, identity, **values):
        allowed = {'status', 'phase', 'progress', 'summary', 'result', 'error_code', 'request'}
        if values.keys() - allowed:
            raise ValueError('Unknown operation update field')
        values = {key: json.dumps(value, ensure_ascii=False, allow_nan=False) if key in ('summary', 'result', 'request')
                  and value is not None else value for key, value in values.items()}
        with connect(self.database) as conn:
            columns = ','.join(key + '=?' for key in values)
            conn.execute('UPDATE project_package_operations SET ' + columns +
                         ',revision=revision+1,updated_at=CURRENT_TIMESTAMP WHERE id=?', (*values.values(), identity))
            conn.commit()
        with self.condition:
            self.condition.notify_all()

    def _create(self, actor_id, identity, kind, values, status):
        with connect(self.database) as conn:
            self._authorize(conn, actor_id)
        self._expire()
        fingerprint = sha256(json_bytes(values)).hexdigest()
        with connect(self.database) as conn:
            conn.execute('BEGIN IMMEDIATE')
            self._authorize(conn, actor_id)
            existing = conn.execute('SELECT * FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            if existing:
                if existing['actor_id'] != actor_id or existing['kind'] != kind or existing['fingerprint'] != fingerprint:
                    raise ProjectError('conflict', 'Operation identity already belongs to another request')
                return self._public(existing), False
            # Admission covers the actual project footprint, not the largest
            # legal ZIP. Uploads reserve parts + assembled ZIP first; validated
            # imports reserve their declared, checked expanded inventory later.
            extra = values['size'] * 2 if kind == 'import' else self._export_budget(conn, actor_id, values['project_id'])
            self._check_budget(conn, extra, admitting=True)
            values = dict(values, _reservation_bytes=extra)
            conn.execute('INSERT INTO project_package_operations(id,actor_id,kind,status,request,fingerprint,phase) VALUES (?,?,?,?,?,?,?)',
                         (identity, actor_id, kind, status, json.dumps(values), fingerprint, status))
            self._directory(identity).mkdir(mode=0o700, exist_ok=True)
            conn.commit()
            return self._public(self._row(conn, actor_id, identity)), True

    def _stored_bytes(self, identity):
        directory = self._directory(identity)
        if not directory.exists():
            return 0
        total = 0
        for path in directory.rglob('*'):
            if path.is_symlink() or path.is_junction():
                raise ProjectError('conflict', 'Linked package storage cannot be budgeted')
            if path.is_file():
                try:
                    total += path.stat().st_size
                except FileNotFoundError:
                    # Cleanup can remove a snapshot after completion is visible.
                    # Keep counting the retained ZIP and all other entries.
                    continue
        return total

    def _export_budget(self, conn, actor_id, project_id):
        project = ProjectsService._project(ProjectsRepository(conn), actor_id, project_id, admin=True)
        root = self.runtime.paths.projects / project.folder
        size = 0
        for path in root.rglob('*'):
            if path.is_symlink() or path.is_junction():
                raise ProjectError('conflict', 'Linked project files cannot be exported')
            if path.is_file():
                size += path.stat().st_size
        # The same static section/scope allowlist as capture(), including task
        # files, covers and portraits. length(BLOB) does not materialize bytes.
        for section in SECTIONS:
            if section.blob_fields and table_exists(conn, section.table):
                expression = '+'.join('COALESCE(length(' + field + '),0)' for field in section.blob_fields)
                size += conn.execute('SELECT COALESCE(SUM(' + expression + '),0) FROM ' + section.table +
                    ' WHERE ' + section.scope, (project_id,) * section.scope.count('?')).fetchone()[0]
        native = native_package_bridge.capture_source(self.runtime, conn, project_id)
        if native is not None:
            originals = native['workspace'] / 'originals'
            if not originals.is_dir() or originals.is_symlink() or originals.is_junction():
                raise ProjectError('conflict', 'Native archive baseline is unavailable')
            for path in originals.iterdir():
                if not path.is_file() or path.is_symlink() or path.is_junction():
                    raise ProjectError('conflict', 'Invalid native archive baseline')
                size += path.stat().st_size
        # JSON has independent caps; reserving them is bounded and does not
        # require materializing the entire database during admission.
        size += min(self.engine.limits.max_bytes,
                    self.engine.limits.max_data_bytes + self.engine.limits.max_manifest_bytes)
        # Frozen source tree + ZIP (including incompressible binary assets).
        return size * 2

    def _check_budget(self, conn, extra, *, identity=None, admitting=False):
        rows = conn.execute('SELECT id,kind,status,request FROM project_package_operations').fetchall()
        active = {'uploading', 'validating', 'preview', 'importing', 'queued', 'exporting'}
        own_used = self._stored_bytes(identity) if identity is not None else 0
        reserved, remaining, pending = max(extra, own_used), max(0, extra - own_used), 0
        for row in rows:
            if row['id'] == identity:
                continue
            used = self._stored_bytes(row['id'])
            if row['status'] in active:
                pending += 1
                request = json.loads(row['request'])
                estimate = request.get('_reservation_bytes')
                # Explicit upgrade of durable local receipts created before
                # inventory-based admission. Public request fields are unchanged.
                if type(estimate) is not int or estimate < 0:
                    estimate = request['size'] * 2 if row['kind'] == 'import' else self.engine.limits.max_bytes * 2
                reserved += max(used, estimate)
                remaining += max(0, estimate - used)
            else:
                # Completed downloads and failed/interrupted files still consume
                # quota, but disk_usage already accounts for their occupied bytes.
                reserved += used
        if (admitting and pending >= 16) or reserved > self.engine.limits.max_pending_bytes:
            raise ProjectError('too_large', 'Pending package operations exceed installation quota')
        if shutil.disk_usage(self.directory).free < remaining + self.engine.limits.min_free_bytes:
            raise ProjectError('too_large', 'Insufficient disk space for reserved package transfers')

    def _reserve(self, identity, amount):
        with connect(self.database) as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT actor_id,request FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            self._authorize(conn, row['actor_id'])
            self._check_budget(conn, amount, identity=identity)
            values = json.loads(row['request'])
            values['_reservation_bytes'] = amount
            conn.execute('UPDATE project_package_operations SET request=?,revision=revision+1,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                         (json.dumps(values), identity))
            conn.commit()

    def export(self, actor_id, project_id, command):
        if not isinstance(command, dict) or command.keys() - {'operation_id', 'include_chat', 'include_ai_history'}:
            raise ProjectError('invalid', 'Unsupported package export fields')
        identity = _identity(command.get('operation_id'))
        values = dict(project_id=project_id, include_chat=command.get('include_chat', False),
                      include_ai_history=command.get('include_ai_history', False))
        if any(type(values[key]) is not bool for key in ('include_chat', 'include_ai_history')):
            raise ProjectError('invalid', 'Export options must be Boolean')
        with connect(self.database) as conn:
            ProjectsService._project(ProjectsRepository(conn), actor_id, project_id, admin=True)
        result, created = self._create(actor_id, identity, 'export', values, 'queued')
        if created:
            self.executor.submit(self._run, identity, self._export)
        return result

    def upload(self, actor_id, command):
        if not isinstance(command, dict) or set(command) != {'operation_id', 'filename', 'size'}:
            raise ProjectError('invalid', 'Expected operation_id, filename and size')
        identity = _identity(command['operation_id'])
        name, size = command['filename'], command['size']
        if (not isinstance(name, str) or not name.lower().endswith('.zip') or len(name) > 255
                or '/' in name or '\\' in name or any(ord(char) < 32 for char in name)):
            raise ProjectError('invalid', 'Expected a ZIP filename')
        if type(size) is not int or not 1 <= size <= self.engine.limits.max_compressed_bytes:
            raise ProjectError('too_large', 'Package size exceeds supported limits')
        return self._create(actor_id, identity, 'import', dict(filename=name, size=size), 'uploading')[0]

    def part(self, actor_id, identity, position, content, expected_digest=None):
        with self._lock(identity), connect(self.database) as conn:
            row = self._row(conn, actor_id, identity)
            values = json.loads(row['request'])
            if row['kind'] != 'import' or row['status'] != 'uploading':
                raise ProjectError('conflict', 'Upload has already been sealed')
            if type(position) is not int or not 0 <= position < ceil(values['size'] / PART_BYTES):
                raise ProjectError('invalid', 'Invalid upload part')
            size = min(PART_BYTES, values['size'] - position * PART_BYTES)
            if not isinstance(content, bytes) or len(content) != size:
                raise ProjectError('invalid', 'Upload part size mismatch')
            digest = sha256(content).hexdigest()
            if expected_digest is not None and expected_digest != digest:
                raise ProjectError('invalid', 'Upload part checksum mismatch')
            previous = conn.execute('SELECT * FROM project_package_parts WHERE operation_id=? AND position=?', (identity, position)).fetchone()
            if previous and (previous['digest'] != digest or previous['size'] != size):
                raise ProjectError('conflict', 'Upload part has different content')
            path = self._directory(identity) / ('part-' + str(position))
            if path.exists() and file_digest(path) != digest:
                raise ProjectError('conflict', 'Upload part storage changed')
            atomic_write(path, content)
            conn.execute('INSERT OR IGNORE INTO project_package_parts(operation_id,position,size,digest) VALUES (?,?,?,?)',
                         (identity, position, size, digest))
            conn.commit()
            uploaded = conn.execute('SELECT COALESCE(SUM(size),0) FROM project_package_parts WHERE operation_id=?', (identity,)).fetchone()[0]
            self._update(identity, progress=round(uploaded / values['size'] * 35), phase='uploading')
        return self.get(actor_id, identity)

    def validate(self, actor_id, identity):
        with self._lock(identity), connect(self.database) as conn:
            row = self._row(conn, actor_id, identity)
            if row['kind'] != 'import':
                raise ProjectError('conflict', 'Expected an import operation')
            if row['status'] in ('validating', 'preview', 'importing', 'completed'):
                return self._public(row)
            if row['status'] != 'uploading':
                raise ProjectError('conflict', 'Package cannot be validated in its current state')
            size = json.loads(row['request'])['size']
            parts = conn.execute('SELECT SUM(size),COUNT(*) FROM project_package_parts WHERE operation_id=?', (identity,)).fetchone()
            if parts[0] != size or parts[1] != ceil(size / PART_BYTES):
                raise ProjectError('conflict', 'Upload is incomplete')
            self._update(identity, status='validating', phase='validating', progress=40)
            self.executor.submit(self._run, identity, self._validate)
        return self.get(actor_id, identity)

    def apply(self, actor_id, identity, command):
        if not isinstance(command, dict) or command.keys() - {'name', 'actor_map'}:
            raise ProjectError('invalid', 'Unsupported import choices')
        name = command.get('name')
        if name is not None and (not isinstance(name, str) or not name.strip() or len(name) > 200):
            raise ProjectError('invalid', 'Project name must contain 1–200 characters')
        actors = command.get('actor_map', {})
        if not isinstance(actors, dict) or any(not isinstance(key, str) or type(value) is not int or value < 1 for key, value in actors.items()):
            raise ProjectError('invalid', 'Participant mappings require local account identities')
        choices = dict(name=name.strip() if name else None, actor_map=actors)
        with self._lock(identity), connect(self.database) as conn:
            row = self._row(conn, actor_id, identity)
            values = json.loads(row['request'])
            if 'apply' in values and values['apply'] != choices:
                raise ProjectError('conflict', 'Import was already confirmed with different choices')
            if row['status'] in ('importing', 'completed'):
                return self._public(row)
            if row['kind'] != 'import' or row['status'] != 'preview':
                raise ProjectError('conflict', 'Validate the package before importing')
            summary = json.loads(row['summary'])
            known = {item['id'] for item in summary['participants']}
            if actors.keys() - known:
                raise ProjectError('invalid', 'Unknown participant in account mapping')
            for account in actors.values():
                active = conn.execute('SELECT is_active FROM translator_users WHERE id=?', (account,)).fetchone()
                if not active or not active[0]:
                    raise ProjectError('invalid', 'Participant mapping requires an active local account')
            values['apply'] = choices
            self._update(identity, request=values, status='importing', phase='staging', progress=55)
            self.executor.submit(self._run, identity, self._import)
        return self.get(actor_id, identity)

    def content(self, actor_id, identity):
        row = self.get(actor_id, identity)
        if row['kind'] != 'export' or row['status'] != 'completed':
            raise ProjectError('conflict', 'Export is not complete')
        path = self._directory(identity) / 'project.zip'
        if not path.is_file() or file_digest(path) != row['result']['sha256']:
            raise ProjectError('conflict', 'Export file checksum changed')
        return path, row['result']['filename']

    def events(self, actor_id, identity, revision=0, *, authorize=lambda: True):
        """Condition-driven progress; authorize every event and idle heartbeat."""
        while not self.runtime.closing.is_set():
            if not authorize():
                yield 'event: revoked\ndata: {"code":"unauthenticated"}\n\n'
                return
            with self.condition:
                operation = self.get(actor_id, identity)
                changed = operation['revision'] != revision
                if not changed:
                    self.condition.wait(25)
            if not authorize():
                yield 'event: revoked\ndata: {"code":"unauthenticated"}\n\n'
                return
            operation = self.get(actor_id, identity)
            if operation['revision'] != revision:
                revision = operation['revision']
                yield 'id: ' + str(revision) + '\nevent: progress\ndata: ' + json.dumps(operation, ensure_ascii=False) + '\n\n'
                if operation['status'] in ('preview', 'completed', 'failed', 'expired'):
                    return
            else:
                yield ': heartbeat\n\n'

    def discard(self, actor_id, identity):
        with self._lock(identity), connect(self.database) as conn:
            row = self._row(conn, actor_id, identity)
            if row['status'] in ('queued', 'exporting', 'validating', 'importing'):
                raise ProjectError('conflict', 'An active package operation cannot be discarded')
            self._recover_publication(identity)
            path = self._directory(identity)
            self._remove_private(path)
            conn.execute("UPDATE project_package_operations SET status=CASE WHEN kind='import' AND status='completed' THEN 'completed' ELSE 'expired' END,summary=NULL,revision=revision+1,updated_at=CURRENT_TIMESTAMP WHERE id=?", (identity,))
            conn.commit()
        return dict(success=True)

    def _run(self, identity, work):
        with self._lock(identity):
            try:
                work(identity)
            except Exception as error:
                with connect(self.database) as conn:
                    row = conn.execute('SELECT status FROM project_package_operations WHERE id=?', (identity,)).fetchone()
                if row and row[0] != 'completed':
                    code = getattr(error, 'code', 'unavailable')
                    self._update(identity, status='failed', phase='failed', error_code=code)
                self.runtime.error_logger.error(json.dumps(dict(event='project_package_failed', operation_id=identity,
                                                                code=getattr(error, 'code', 'unavailable'))))

    def _authorized_operation(self, identity):
        with connect(self.database) as conn:
            row = conn.execute('SELECT * FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            self._authorize(conn, row['actor_id'])
            return dict(row), json.loads(row['request'])

    def _extensions(self, conn, project_id):
        retained = list(conn.execute('SELECT * FROM package_extension_payloads WHERE project_id=?', (project_id,)))
        inactive = {row['plugin_id']: row for row in retained if row['status'] == 'inactive' or row['requires_apply']}
        # Published project scopes are exported only through their allowlisted
        # plugin callback. Inactive payloads retain their original ID context.
        current = self.runtime.plugins.project_extensions(project_id, retained_plugin_ids=inactive)
        values = {item['plugin_id']: item for item in current}
        contexts = []
        for plugin_id, row in inactive.items():
            if plugin_id in values:
                raise PackageError('conflict', 'Plugin has both active and retained portable project content')
            values[plugin_id] = json.loads(row['envelope'])
            contexts.append(json.loads(row['context']))
        return list(values.values()), contexts

    def _export(self, identity):
        row, values = self._authorized_operation(identity)
        self._update(identity, status='exporting', phase='snapshot', progress=10)
        directory = self._directory(identity)
        with mutation_boundary(self.database), self.runtime.plugins.project_transfer_boundary(), self.runtime.recipe_store.lock:
            self.reconcile_extensions(values['project_id'])
            with connect(self.database) as conn:
                conn.execute('BEGIN')
                project = ProjectsService._project(ProjectsRepository(conn), row['actor_id'], values['project_id'], admin=True)
                extensions, contexts = self._extensions(conn, project.id)
                recipes = {item['name']: item for item in self.runtime.recipe_store.definitions()}
                snapshot = self.engine.capture(conn, project.id, directory / 'snapshot',
                    project_root=self.runtime.paths.projects / project.folder,
                    attachment_root=self.runtime.paths.projects / project.folder / 'attachments',
                    recipes=recipes, effective_prompt=self.runtime.config.get('default_project_prompt'),
                    include_chat=values['include_chat'], include_ai_history=values['include_ai_history'],
                    extensions=extensions, extension_contexts=contexts,
                    native_source=native_package_bridge.capture_source(self.runtime, conn, project.id))
        self._update(identity, phase='compressing', progress=60)
        exported = self.engine.pack(snapshot, directory / 'project.zip')
        self._authorized_operation(identity)  # Revoked author cannot receive a new export.
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', project.metadata['name']).strip(' .') or 'project'
        self._update(identity, status='completed', phase='completed', progress=100,
                     result=dict(filename=name[:180] + '_scriptneko.zip', sha256=exported.digest,
                                 size=exported.path.stat().st_size, project_id=project.id,
                                 project_name=project.metadata['name'], options=exported.manifest['options'],
                                 created_at=exported.manifest['created_at']),
                     summary=dict(counts=exported.manifest['counts']))
        self._cleanup_completed(identity, 'export')

    def _validate(self, identity):
        row, values = self._authorized_operation(identity)
        directory = self._directory(identity)
        temporary, archive = directory / 'incoming.tmp', directory / 'incoming.zip'
        with connect(self.database) as conn:
            parts = list(conn.execute('SELECT * FROM project_package_parts WHERE operation_id=? ORDER BY position', (identity,)))
        size = 0
        with temporary.open('wb') as destination:
            for part in parts:
                path = directory / ('part-' + str(part['position']))
                if path.stat().st_size != part['size'] or file_digest(path) != part['digest']:
                    raise PackageError('invalid', 'Uploaded package part changed')
                with path.open('rb') as source:
                    shutil.copyfileobj(source, destination, 64 * 1024)
                size += part['size']
        if size != values['size']:
            raise PackageError('invalid', 'Uploaded package size changed')
        temporary.replace(archive)
        package = self.engine.preview(archive)
        self._reserve(identity, values['size'] + package.staging_bytes * 2)
        summary = package.summary()
        summary['warnings'] = []
        for recipe in package.recipes.values():
            try:
                self.runtime.templates.registry.get(recipe['template_type'])
            except Exception:
                summary['warnings'].append(dict(code='format_unavailable', name=recipe['template_type']))
        # Validation invokes only already loaded pure extension validators;
        # import/remap needs the final IDs allocated inside the transaction.
        for extension in package.extensions:
            summary['warnings'].append(dict(code='extension_requires_review', name=extension['plugin_id']))
        self._authorized_operation(identity)
        self._update(identity, status='preview', phase='preview', progress=50, summary=summary)
        for path in directory.glob('part-*'):
            self._remove_private(path)

    def _plans(self, package, imported):
        plans = []
        for extension in package.extensions:
            record = imported.extension_contexts[extension['plugin_id']]
            plans.extend(self.runtime.plugins.prepare_project_extensions([extension], _context(record)))
        return plans

    def _store_plans(self, conn, project_id, plans, contexts):
        for plan in plans:
            envelope = plan['envelope']
            state = None if plan['status'] == 'inactive' else dict(data=plan['state'],
                target_plugin_version=plan['target_plugin_version'], target_data_version=plan['target_data_version'])
            conn.execute('INSERT INTO package_extension_payloads(project_id,plugin_id,envelope,status,state,context,requires_apply) VALUES (?,?,?,?,?,?,?)',
                (project_id, envelope['plugin_id'], json.dumps(envelope), plan['status'],
                 json.dumps(state) if state is not None else None, json.dumps(contexts[envelope['plugin_id']]),
                 int(plan['status'] == 'ready')))

    def _import(self, identity):
        row, values = self._authorized_operation(identity)
        directory = self._directory(identity)
        for path in directory.glob('recovered-*'):
            self._remove_private(path)
        package = self.engine.preview(directory / 'incoming.zip')
        if package.digest != json.loads(row['summary'])['digest']:
            raise PackageError('conflict', 'Package changed after preview')
        project_id = uuid4().hex
        folder = 'project-' + project_id
        target = self.runtime.paths.projects / folder
        journal_path = directory / 'publication.json'
        with mutation_boundary(self.database), self.runtime.plugins.project_transfer_boundary(), self.runtime.recipe_store.lock:
            try:
                with connect(self.database) as conn:
                    conn.execute('BEGIN IMMEDIATE')
                    self._authorize(conn, row['actor_id'])
                    mapping, recipes = self.runtime.recipe_store.plan_package(package.recipes, identity)
                    imported = self.engine.apply(conn, package, project_id=project_id, folder=folder,
                                                 actor_map=values['apply']['actor_map'], recipe_map=mapping)
                    if values['apply']['name'] is not None:
                        imported.metadata['name'] = values['apply']['name']
                        conn.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(imported.metadata), project_id))
                    plans = self._plans(package, imported)
                    self._store_plans(conn, project_id, plans, imported.extension_contexts)
                    stage_path = directory / ('stage-' + project_id)
                    staged = self.engine.stage(package, stage_path, id_maps=imported.id_maps, native=imported.native)
                    owner = dict(operation_id=identity, project_id=project_id, nonce=uuid4().hex)
                    atomic_write(staged.project / OWNER_FILE, json_bytes(owner))
                    native = native_package_bridge.prepare(self.runtime, conn, imported, staged.native, row['actor_id'], owner)
                    journal = dict(journal_version=2, project_id=project_id, folder=folder, owner=owner, native=native,
                        snapshot=tree_snapshot(staged.project),
                        recipes=[{key: item[key] for key in ('filename', 'digest')} for item in recipes])
                    atomic_write(journal_path, json_bytes(journal))
                    if target.exists() or target.is_symlink():
                        raise PackageError('conflict', 'New project folder already exists')
                    staged.project.rename(target)
                    native_package_bridge.publish(self.runtime, staged.native, native)
                    self.runtime.recipe_store.publish_package(recipes)
                    result = dict(project_id=project_id, folder=folder, name=imported.metadata['name'],
                                  url='/editor/' + folder + '/?project_id=' + project_id + '#tab=editor',
                                  counts=imported.counts,
                                  warnings=[warning for plan in plans for warning in plan['warnings']])
                    # This is the import receipt: the complete graph and result
                    # become visible in one commit. Retrying cannot create two.
                    conn.execute("UPDATE project_package_operations SET status='completed',phase='completed',progress=100,result=?,revision=revision+1,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                                 (json.dumps(result), identity))
                    conn.commit()
            except BaseException:
                self._recover_publication(identity)
                raise
            self.runtime.templates.load_definitions()
        self.reconcile_extensions(project_id)
        journal_path.unlink(missing_ok=True)
        self._cleanup_completed(identity, 'import')
        with self.condition:
            self.condition.notify_all()

    def _recover_publication(self, identity):
        """Move only an uncommitted, byte-identical owned publication back.

        An unexpected folder/file is retained for inspection, never deleted or
        overwritten. SQLite receipt is authoritative after an ambiguous commit.
        """
        directory = self._directory(identity)
        path = directory / 'publication.json'
        if not path.exists():
            return
        if path.stat().st_size > MAX_PUBLICATION_BYTES:
            raise PackageError('conflict', 'Publication journal exceeds its metadata budget')
        journal = strict_json(path.read_bytes(), maximum=MAX_PUBLICATION_BYTES)
        # Explicit upgrade of the old on-disk recovery journal. This is not a
        # public API alias; it preserves a pending filesystem transaction.
        if isinstance(journal, dict) and set(journal) == {'project_id', 'folder', 'owner', 'snapshot', 'recipes'}:
            journal = journal | {'journal_version': 2, 'native': None}
            atomic_write(path, json_bytes(journal))
        if (not isinstance(journal, dict) or set(journal) != {'journal_version', 'project_id', 'folder', 'owner', 'snapshot', 'recipes', 'native'}
                or type(journal['journal_version']) is not int or journal['journal_version'] != 2):
            raise PackageError('conflict', 'Invalid publication journal')
        project_id = _identity(journal['project_id'])
        if journal['folder'] != 'project-' + project_id:
            raise PackageError('conflict', 'Invalid publication journal')
        owner = journal['owner']
        if (not isinstance(owner, dict) or set(owner) != {'operation_id', 'project_id', 'nonce'}
                or owner['operation_id'] != identity or owner['project_id'] != project_id
                or not isinstance(owner['nonce'], str) or not IDENTITY.fullmatch(owner['nonce'])):
            raise PackageError('conflict', 'Publication ownership does not match this operation')
        if journal['native'] is not None and (not isinstance(journal['native'], dict) or journal['native'].get('owner') != owner):
            raise PackageError('conflict', 'Native publication ownership does not match this operation')
        with connect(self.database) as conn:
            committed = conn.execute('SELECT 1 FROM projects WHERE id=? AND folder=?', (project_id, journal['folder'])).fetchone()
            row = conn.execute('SELECT status,result FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            if row and row['status'] == 'completed':
                if json.loads(row['result'])['project_id'] != project_id:
                    raise PackageError('conflict', 'Publication receipt does not match the project')
                native_package_bridge.recover(self.runtime, journal['native'], directory, committed=True)
                return
            if committed:
                raise PackageError('conflict', 'Published project has no matching import receipt')
        target = self.runtime.paths.projects / journal['folder']
        if target.resolve().parent != self.runtime.paths.projects.resolve() or target.is_symlink() or target.is_junction():
            raise PackageError('conflict', 'Unsafe publication folder')
        if target.exists():
            owner_path = target / OWNER_FILE
            if not owner_path.is_file() or strict_json(owner_path.read_bytes()) != journal['owner'] or tree_snapshot(target) != journal['snapshot']:
                raise PackageError('conflict', 'Uncommitted project changed; retained for inspection')
            target.rename(directory / ('recovered-' + project_id))
        native_package_bridge.recover(self.runtime, journal['native'], directory, committed=False)
        for item in journal['recipes']:
            if not re.fullmatch('recipe-' + identity + r'-[0-9]+\.json', item['filename']):
                raise PackageError('conflict', 'Unsafe recipe journal')
            recipe = self.runtime.recipe_store.directory / item['filename']
            if recipe.exists():
                if recipe.is_symlink() or file_digest(recipe) != item['digest']:
                    raise PackageError('conflict', 'Uncommitted recipe changed; retained for inspection')
                recipe.unlink()
        path.unlink()

    def reconcile_extensions(self, project_id=None):
        where, args = (' AND project_id=?', (project_id,)) if project_id else ('', ())
        with mutation_boundary(self.database), self.runtime.plugins.project_transfer_boundary(), connect(self.database) as conn:
            rows = list(conn.execute('SELECT * FROM package_extension_payloads WHERE requires_apply=1' + where, args))
            for row in rows:
                state = json.loads(row['state'])
                plan = dict(envelope=json.loads(row['envelope']), status='ready', state=state['data'], warnings=[],
                            target_plugin_version=state['target_plugin_version'], target_data_version=state['target_data_version'])
                try:
                    applied = self.runtime.plugins.publish_project_extensions([plan], row['project_id'])
                except Exception:
                    self.runtime.error_logger.error(json.dumps(dict(event='package_extension_pending', plugin_id=row['plugin_id'])))
                    continue
                if row['plugin_id'] in applied:
                    conn.execute('UPDATE package_extension_payloads SET requires_apply=0 WHERE project_id=? AND plugin_id=?',
                                 (row['project_id'], row['plugin_id']))
            conn.commit()

    def recover(self):
        with mutation_boundary(self.database), self.runtime.plugins.project_transfer_boundary(), self.runtime.recipe_store.lock:
            with connect(self.database) as conn:
                rows = [dict(row) for row in conn.execute('SELECT * FROM project_package_operations')]
            for row in rows:
                identity = row['id']
                try:
                    self._recover_publication(identity)
                except Exception:
                    self._update(identity, status='failed', phase='failed', error_code='conflict')
                    continue
                if row['status'] == 'completed':
                    self._cleanup_completed(identity, row['kind'])
                if row['status'] in ('queued', 'exporting'):
                    # Detached snapshots may be partial after interruption.
                    # Preserve them and allocate a clean path on the next run.
                    old = self._directory(identity) / 'snapshot'
                    if old.exists():
                        old.rename(old.with_name('interrupted-' + uuid4().hex))
                    self.executor.submit(self._run, identity, self._export)
                elif row['status'] == 'validating':
                    self.executor.submit(self._run, identity, self._validate)
                elif row['status'] == 'importing':
                    self.executor.submit(self._run, identity, self._import)
            self.reconcile_extensions()
        # Private upload/download artifacts expire after seven idle days. Never
        # discard unresolved publication evidence or touch an imported project.
        self._expire()
