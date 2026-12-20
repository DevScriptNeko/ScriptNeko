"""Trusted disposable test data, deliberately outside production/SDK packages.

Repositories perform ordinary writes; direct SQL constructs historical or
invalid states needed by security tests. Every instance owns an explicit path.
"""
from pathlib import Path
from functools import lru_cache
import json
from werkzeug.security import generate_password_hash, check_password_hash
from scriptneko.adapters.persistence.accounts import AccountsUnitOfWork
from scriptneko.adapters.persistence.projects import DocumentsRepository, ProjectsUnitOfWork
from scriptneko.adapters.persistence.sessions import SessionsWork
from scriptneko.adapters.persistence.sqlite import connect


_SEED_PASSWORDS = frozenset({'fixture-only-password', 'fixture-only-member-password'})


@lru_cache(maxsize=2)
def _seed_password_hash(password):
    # Reuse actual default hashes only for the two public disposable seed
    # credentials. Production hashing and all other test credentials stay fresh.
    return generate_password_hash(password)


def _password_hash(password):
    return (_seed_password_hash(password) if password in _SEED_PASSWORDS
            else generate_password_hash(password))


def fixture_project_id(runtime, folder):
    """Exact location lookup for explicit disposable setup, including absence."""
    with connect(runtime.paths.database) as conn:
        row = conn.execute('SELECT id FROM projects WHERE folder=?', (folder,)).fetchone()
        return row['id'] if row else None


def fixture_source(runtime, path):
    relative = Path(path).absolute().relative_to(runtime.paths.projects.resolve())
    identity = fixture_project_id(runtime, relative.parts[0])
    if identity is None:
        raise ValueError('Missing fixture source project')
    return identity, Path(*relative.parts[1:]).as_posix()


def seed_job(conn, sql, args=()):
    """Evaluate a trusted fixture's literal values, then seed canonical columns.

    Historical migration fixtures execute their original SQL directly. This
    helper is only for current-schema domain/query fixtures, never runtime.
    """
    import re
    match = re.fullmatch(r'\s*INSERT INTO translation_jobs\s*\(([^)]+)\)\s*VALUES\s*\((.*)\)\s*', sql, re.S | re.I)
    if not match:
        raise ValueError('Literal single-row job fixture required')
    fields = [field.strip() for field in match[1].split(',')]
    allowed = {'id', 'folder', 'file_key', 'project_id', 'actor_id', 'provider', 'source_hash', 'snapshot',
               'state', 'created_at', 'updated_at', 'control_revision', 'cancel_requested', 'lease_owner', 'lease_until', 'next_run', 'error_code', 'error_message'}
    if set(fields) - allowed:
        raise ValueError('Unknown fixture field')
    values = conn.execute('SELECT ' + match[2], args).fetchone()
    row = dict(zip(fields, values, strict=True))
    document_id = DocumentsRepository(conn).ensure(row['project_id'], row['file_key'])
    row.update(document_id=document_id, source_context=json.dumps(dict(version=1, document_id=document_id)))
    return conn.execute('INSERT INTO translation_jobs(' + ','.join(row) + ') VALUES (' + ','.join('?' for _ in row) + ')', tuple(row.values()))


def seed_jobs(conn, sql, rows):
    for args in rows:
        seed_job(conn, sql, args)


def context_snapshot(conn, project_id, document_id=None, entry_id=None, *, task_id=None, notification=False):
    """Construct private context for an explicitly scoped, disposable test row."""
    project = conn.execute('SELECT folder FROM projects WHERE id=?', (project_id,)).fetchone()
    if project is None:
        raise ValueError('Missing fixture project')
    document = conn.execute('SELECT file_key FROM documents WHERE id=?', (document_id,)).fetchone()
    entry = conn.execute('SELECT unit_id FROM translator_editor_entries WHERE id=?', (entry_id,)).fetchone()
    value = dict(version=1, project_id=project_id, folder=project['folder'],
                 document_id=document_id, entry_id=entry_id,
                 file_key=document['file_key'] if document else None,
                 unit_id=entry['unit_id'] if entry else None)
    if notification:
        value['task_id'] = task_id
    return json.dumps(value, separators=(',', ':'))


def insert_task(conn, project_id, *, document_id=None, entry_id=None, **values):
    """Seed current task metadata; normal command tests exercise the service."""
    fields = {'id', 'title', 'body', 'status', 'category', 'assigned_to',
              'assign_everyone', 'created_by', 'created_at', 'updated_at', 'revision'}
    if set(values) - fields or 'title' not in values:
        raise ValueError('Explicit task metadata and title required')
    row = dict(project_id=project_id, document_id=document_id, entry_id=entry_id,
               context_snapshot=context_snapshot(conn, project_id, document_id, entry_id), **values)
    return conn.execute('INSERT INTO translator_tasks (' + ','.join(row)
                        + ') VALUES (' + ','.join('?' for _ in row) + ')', tuple(row.values()))


def insert_entry(conn, folder, file_key, **values):
    """Seed one disposable entry in an explicitly registered document.

    The exact folder lookup describes test setup, never a runtime identity
    resolver. Unknown projects or entry fields are fixture errors.
    """
    fields = {'id', 'unit_id', 'source_text', 'target_text', 'speaker', 'unit_order',
              'last_edited_by', 'last_modified', 'is_locked', 'last_edited_ip',
              'lock_note', 'entry_status', 'revision'}
    if set(values) - fields or 'unit_id' not in values:
        raise ValueError('Explicit entry fields and unit_id required')
    project = conn.execute('SELECT id FROM projects WHERE folder=?', (folder,)).fetchone()
    if project is None:
        raise ValueError('Missing fixture project')
    document_id = DocumentsRepository(conn).ensure(project['id'], file_key)
    columns = ('document_id', *values)
    return conn.execute('INSERT INTO translator_editor_entries (' + ','.join(columns)
                        + ') VALUES (' + ','.join('?' for _ in columns) + ')',
                        (document_id, *values.values()))


def current_runtime():
    """Test convenience only; requires the selected application's Flask context."""
    from flask import current_app
    return current_app.extensions['scriptneko']


class FixtureData:
    def __init__(self, database):
        self.database = Path(database)

    def connection(self):
        """Caller uses a context manager to commit/rollback and close."""
        return connect(self.database)

    def patch_project_metadata(self, folder, values, remove=()):
        """Seed historical/invalid states; normal edits use the feature's service."""
        with ProjectsUnitOfWork(self.database, write=True) as work:
            existing = work.projects.at_location(folder)
            if not existing:
                raise ValueError('Missing fixture project')
            work.projects.patch(existing.id, values, remove)
            work.commit()

    def user(self, username, password, role, created_by=None):
        with AccountsUnitOfWork(self.database, write=True) as work:
            uid = work.accounts.create(username, _password_hash(password), role, created_by)
            work.commit()
            return uid

    def adopt_context(self, folder, projects_root):
        """Explicit historical fixture import; never invoked by production reads."""
        from scriptneko.bootstrap.context_migration import import_project
        with ProjectsUnitOfWork(self.database, write=True) as work:
            project = work.projects.at_location(folder)
            project = work.projects.patch(project.id, {}, remove=('_configuration', '_glossaries'))
            issues = import_project(work, projects_root, project)
            if issues:
                raise ValueError(issues)
            work.commit()

    def users(self):
        with AccountsUnitOfWork(self.database) as work:
            return work.accounts.list(-1, 0)[0]

    def active(self, uid, value):
        with AccountsUnitOfWork(self.database, write=True) as work:
            work.accounts.activate(uid, value)
            work.commit()

    def account_role(self, uid, role):
        with self.connection() as conn:
            conn.execute('UPDATE translator_users SET role=? WHERE id=?', (role, uid))

    def grant(self, uid, folder, granted_by):
        with ProjectsUnitOfWork(self.database, write=True) as work:
            work.projects.grant(self._project_id(work, folder), uid, granted_by)
            work.commit()

    def revoke(self, uid, folder):
        with ProjectsUnitOfWork(self.database, write=True) as work:
            work.projects.revoke(self._project_id(work, folder), uid)
            work.commit()

    def project_roles(self, uid, folder):
        with ProjectsUnitOfWork(self.database) as work:
            return work.projects.roles(self._project_id(work, folder), uid)

    def assign_roles(self, uid, folder, roles):
        with ProjectsUnitOfWork(self.database, write=True) as work:
            work.projects.set_roles(self._project_id(work, folder), uid, roles)
            work.commit()

    def document(self, folder, file_key):
        """Explicit disposable catalog setup; return canonical project/document IDs."""
        with ProjectsUnitOfWork(self.database, write=True) as work:
            project_id = self._project_id(work, folder)
            document_id = DocumentsRepository(work.connection).ensure(project_id, file_key)
            work.commit()
            return project_id, document_id

    def project_id(self, folder):
        """Resolve the exact project registered in this disposable database."""
        with ProjectsUnitOfWork(self.database) as work:
            return self._project_id(work, folder)

    @staticmethod
    def _project_id(work, folder):
        """Exact test location lookup, including retained retirement evidence."""
        project = work.connection.execute('SELECT id FROM projects WHERE folder=?', (folder,)).fetchone()
        if project is None:
            raise ValueError('Missing fixture project')
        return project['id']

    def global_roles(self, uid):
        with self.connection() as conn:
            return [row['role'] for row in conn.execute(
                'SELECT role FROM translator_user_roles WHERE user_id=? ORDER BY role', (uid,))]

    def seed_global_roles(self, uid, roles):
        with self.connection() as conn:
            conn.execute('DELETE FROM translator_user_roles WHERE user_id=?', (uid,))
            conn.executemany('INSERT INTO translator_user_roles(user_id,role) VALUES (?,?)',
                             [(uid, role) for role in sorted(set(roles))])

    def verify_password(self, username, password):
        with SessionsWork(self.database) as work:
            user = work.sessions.named(username)
        return user if user and user['is_active'] and check_password_hash(user['password_hash'], password) else None
