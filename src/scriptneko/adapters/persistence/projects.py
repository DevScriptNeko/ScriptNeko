"""SQLite repositories; statements run on their caller's unit of work."""
import json
import sqlite3
import unicodedata
from uuid import uuid4
from scriptneko.domain.ai_assistant_limits import DEFAULT_ACCOUNT_LIMITS
from scriptneko.services.projects import Project, ProjectError, validate_recipe_assignments
from .sqlite import UnitOfWork


def project(row):
    if not row or row['metadata'] is None:
        return None
    from scriptneko.services.project_covers import cover_descriptor
    cover = cover_descriptor(row['id'], dict(version=row['cover_version'], mime=row['cover_mime'],
                                             digest=row['cover_digest'], size=row['cover_size'])) if row['cover_version'] else None
    return Project(row['id'], row['folder'], json.loads(row['metadata']), cover)


PROJECT_SELECT = '''SELECT p.*,c.version AS cover_version,c.mime AS cover_mime,
    c.digest AS cover_digest,length(c.content) AS cover_size FROM projects p
    LEFT JOIN project_covers c ON c.project_id=p.id'''


class ProjectsRepository:
    def __init__(self, connection):
        self.conn = connection

    def user(self, user_id):
        return self.conn.execute('SELECT id,role,is_active FROM translator_users WHERE id=?', (user_id,)).fetchone()

    def effective_roles(self,project_id,user_id):
        from .edits import effective_roles
        return effective_roles(self.conn,user_id,project_id)

    def get(self, identity):
        return project(self.conn.execute(PROJECT_SELECT + ' WHERE p.id=?', (identity,)).fetchone())

    def at_location(self, folder):
        """Exact location resolver for HTML routing and import collision checks."""
        return project(self.conn.execute(PROJECT_SELECT + ' WHERE p.folder=?', (folder,)).fetchone())

    def list(self, user_id, limit, offset):
        where, args = 'p.metadata IS NOT NULL', []
        if user_id is not None:
            where += ' AND EXISTS (SELECT 1 FROM translator_project_access a WHERE a.project_id=p.id AND a.user_id=?)'
            args.append(user_id)
        total = self.conn.execute(f'SELECT COUNT(*) FROM projects p WHERE {where}', args).fetchone()[0]
        rows = self.conn.execute(PROJECT_SELECT + f' WHERE {where} ORDER BY p.folder,p.id LIMIT ? OFFSET ?', (*args, limit, offset))
        return [project(row) for row in rows], total

    def has_access(self, user_id, project_id):
        return self.conn.execute('SELECT 1 FROM translator_project_access WHERE user_id=? AND project_id=?', (user_id, project_id)).fetchone() is not None

    def has_entries(self, project_id):
        return self.conn.execute('''SELECT 1 FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=? LIMIT 1''', (project_id,)).fetchone() is not None

    def create(self, metadata):
        validate_recipe_assignments(metadata)
        metadata = {"allow_graphics": True} | metadata
        metadata = metadata | {'_configuration': {'version': 3, 'prompt': '', 'characters': [], 'story_context': ''},
                               '_glossaries': {'version': 2, 'pairs': {}}}
        identity = uuid4().hex
        try:
            self.conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                              (identity, metadata['folder'], metadata['folder'].casefold(), json.dumps(metadata, ensure_ascii=False)))
        except sqlite3.IntegrityError as exc:
            raise ProjectError('conflict', 'Project storage folder already registered, including retained historical projects') from exc
        return self.get(identity)

    def patch(self, identity, values, remove=()):
        existing = self.get(identity)
        if not existing:
            raise ProjectError('not_found', 'Project not found')
        data = existing.metadata | values
        data['folder'] = existing.folder  # Storage alias cannot be renamed by settings.
        for key in remove:
            data.pop(key, None)
        validate_recipe_assignments(data)
        if '_configuration' in values or '_configuration' in remove:
            old_context, new_context = existing.metadata.get('_configuration'), data.get('_configuration')
            before = old_context.get('characters', []) if isinstance(old_context, dict) else []
            after = new_context.get('characters', []) if isinstance(new_context, dict) else []
            before = before if isinstance(before, list) else []
            after = after if isinstance(after, list) else []
            removed = {row['id'] for row in before if isinstance(row, dict) and 'id' in row} - {row['id'] for row in after if isinstance(row, dict) and 'id' in row}
            for character_id in removed:
                # Tombstones preserve the clock if an identity is later restored.
                self.conn.execute('''UPDATE character_portraits SET version=version+1,content=NULL,mime=NULL,digest=NULL
                    WHERE project_id=? AND character_id=? AND content IS NOT NULL''', (identity, character_id))
        self.conn.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(data, ensure_ascii=False), identity))
        return self.get(identity)

    def context_version(self, identity):
        row = self.conn.execute('SELECT version FROM project_context_versions WHERE project_id=?', (identity,)).fetchone()
        return row['version'] if row else 0

    def members(self, project_id):
        rows = self.conn.execute('''SELECT u.id,u.username,u.role,u.is_active,a.allow_ai_chat,a.ai_chat_revision,
            a.ai_chat_daily_tokens,a.ai_chat_daily_calls,a.ai_chat_monthly_tokens
            FROM translator_project_access a JOIN translator_users u ON u.id=a.user_id
            WHERE a.project_id=? ORDER BY u.id''', (project_id,))
        return [self.member_public(dict(row)) | {'is_active': bool(row['is_active'])} for row in rows]

    @staticmethod
    def member_public(value):
        value['allow_ai_chat'] = bool(value['allow_ai_chat'])
        value['ai_chat_limits'] = {key:value.pop('ai_chat_'+key)
                                   for key in ('daily_tokens','daily_calls','monthly_tokens')}
        return value

    def ai_chat_member(self, project_id, user_id):
        row = self.conn.execute('''SELECT a.allow_ai_chat,a.ai_chat_revision,
            a.ai_chat_daily_tokens,a.ai_chat_daily_calls,a.ai_chat_monthly_tokens
            FROM translator_project_access a WHERE a.project_id=? AND a.user_id=?''', (project_id,user_id)).fetchone()
        return self.member_public(dict(row)) if row else None

    def ai_chat_operation(self, actor_id, operation_id):
        row = self.conn.execute('SELECT fingerprint,result FROM project_ai_chat_operations WHERE actor_id=? AND operation_id=?', (actor_id,operation_id)).fetchone()
        return dict(fingerprint=row['fingerprint'],result=json.loads(row['result'])) if row else None

    def ai_chat_update(self, project_id, user_id, enabled, limits):
        self.conn.execute('''UPDATE translator_project_access SET allow_ai_chat=?,ai_chat_revision=ai_chat_revision+1,
            ai_chat_daily_tokens=?,ai_chat_daily_calls=?,ai_chat_monthly_tokens=? WHERE project_id=? AND user_id=?''',
            (enabled,limits['daily_tokens'],limits['daily_calls'],limits['monthly_tokens'],project_id,user_id))
        self.conn.execute('''INSERT INTO project_ai_chat_member_versions
            SELECT project_id,user_id,ai_chat_revision FROM translator_project_access WHERE project_id=? AND user_id=?
            ON CONFLICT(project_id,user_id) DO UPDATE SET revision=excluded.revision''', (project_id,user_id))

    def ai_chat_record(self, actor_id, operation_id, project_id, user_id, fingerprint, result):
        self.conn.execute('INSERT INTO project_ai_chat_operations VALUES (?,?,?,?,?,?)',
            (actor_id,operation_id,project_id,user_id,fingerprint,json.dumps(result,ensure_ascii=False,allow_nan=False)))

    def grant(self, project_id, user_id, granted_by):
        if self.has_access(user_id,project_id):
            return
        self.conn.execute('''INSERT INTO project_ai_chat_member_versions VALUES (?,?,0)
            ON CONFLICT(project_id,user_id) DO UPDATE SET revision=revision+1''', (project_id,user_id))
        # Seed only a new membership. Existing rows keep their chosen quotas,
        # including installations whose historical SQL defaults are lower.
        self.conn.execute('''INSERT INTO translator_project_access
            (user_id,project_id,granted_by,ai_chat_revision,ai_chat_daily_tokens,ai_chat_daily_calls,ai_chat_monthly_tokens)
            SELECT ?,?,?,revision,?,?,? FROM project_ai_chat_member_versions WHERE project_id=? AND user_id=?''',
            (user_id,project_id,granted_by,DEFAULT_ACCOUNT_LIMITS['daily_tokens'],
             DEFAULT_ACCOUNT_LIMITS['daily_calls'],DEFAULT_ACCOUNT_LIMITS['monthly_tokens'],project_id,user_id))

    def revoke(self, project_id, user_id):
        # Project-package import creates membership with safe default fields.
        # It need not export this local authority clock, so initialize it on
        # revoke as well as grant/update before removing the canonical row.
        self.conn.execute('''INSERT INTO project_ai_chat_member_versions
            SELECT project_id,user_id,ai_chat_revision+1 FROM translator_project_access
            WHERE project_id=? AND user_id=?
            ON CONFLICT(project_id,user_id) DO UPDATE
                SET revision=MAX(project_ai_chat_member_versions.revision+1,excluded.revision)''',
            (project_id,user_id))
        self.conn.execute('DELETE FROM translator_project_access WHERE user_id=? AND project_id=?', (user_id, project_id))

    def roles(self, project_id, user_id):
        return [row['role'] for row in self.conn.execute(
            'SELECT role FROM translator_user_project_roles WHERE user_id=? AND project_id=? ORDER BY role',
            (user_id, project_id))]

    def set_roles(self, project_id, user_id, roles):
        self.conn.execute('DELETE FROM translator_user_project_roles WHERE user_id=? AND project_id=?', (user_id, project_id))
        self.conn.executemany('INSERT INTO translator_user_project_roles(user_id,project_id,role) VALUES (?,?,?)',
                              [(user_id, project_id, role) for role in sorted(set(roles))])

    def has_unfinished_jobs(self, project_id):
        return self.conn.execute("SELECT 1 FROM translation_jobs WHERE project_id=? AND state NOT IN ('completed','cancelled') LIMIT 1", (project_id,)).fetchone() is not None

    def retire(self, project):
        # Keep identities and historical rows; revoke current membership/roles.
        self.conn.execute('UPDATE projects SET metadata=NULL WHERE id=?', (project.id,))
        self.conn.execute('DELETE FROM translator_project_access WHERE project_id=?', (project.id,))
        self.conn.execute('DELETE FROM translator_user_project_roles WHERE project_id=?', (project.id,))
        self.conn.execute('DELETE FROM project_covers WHERE project_id=?', (project.id,))
        self.conn.execute('DELETE FROM character_portraits WHERE project_id=?', (project.id,))
        self.conn.execute('DELETE FROM project_enrichment_previews WHERE project_id=?', (project.id,))

    def retirement_state(self, identity):
        row = self.conn.execute('SELECT folder, metadata IS NULL AS retired FROM projects WHERE id=?', (identity,)).fetchone()
        return dict(row) if row else None


class ProjectsUnitOfWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.projects = ProjectsRepository(self.connection)
        from .glossary import GlossaryRepository
        self.glossary = GlossaryRepository(self.connection)
        return self


class ProjectCatalog:
    """Read-only metadata for trusted host adapters, not a public projection.

    Writes belong to project use cases and their transaction-bound repositories.
    Returned dictionaries are detached snapshots, never shared mutable state.
    """
    def __init__(self, unit_of_work):
        self.unit_of_work = unit_of_work

    def list(self):
        with self.unit_of_work() as work:
            rows, _ = work.projects.list(None, -1, 0)
            return [p.metadata | {'id': p.id} for p in rows]

    def get(self, project_id):
        with self.unit_of_work() as work:
            result = work.projects.get(project_id)
            return result.metadata | {'id': result.id} if result else None

class DocumentsRepository:
    def __init__(self, connection):
        self.conn = connection

    def id_for(self, project_id, file_key):
        """Read an existing document in the given project without publication."""
        row = self.conn.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?',
                                (project_id, file_key)).fetchone()
        return row['id'] if row else None

    def ensure(self, project_id, file_key):
        from scriptneko.paths import components
        from scriptneko.services.edits import EditError
        try:
            if not isinstance(file_key, str) or not 1 <= len(file_key) <= 1024:
                raise ValueError()
            file_key.encode('utf-8')
            if '/'.join(components(file_key)) != file_key:
                raise ValueError()
        except (ValueError, UnicodeEncodeError):
            raise EditError('invalid', 'Portable relative document key required') from None
        existing = self.id_for(project_id, file_key)
        if existing is not None:
            return existing
        # Reject ambiguous portable locations; never rewrite an existing key.
        portable = unicodedata.normalize('NFC', file_key).casefold()
        for row in self.conn.execute('SELECT file_key FROM documents WHERE project_id=?', (project_id,)):
            if unicodedata.normalize('NFC', row['file_key']).casefold() == portable:
                raise EditError('conflict', 'Document key collides with an existing portable location')
        self.conn.execute('INSERT OR IGNORE INTO documents(id,project_id,file_key) VALUES (?,?,?)', (uuid4().hex, project_id, file_key))
        return self.conn.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?', (project_id, file_key)).fetchone()['id']

    def location(self, document_id):
        row = self.conn.execute('''SELECT p.id AS project_id,p.folder,d.file_key FROM documents d
            JOIN projects p ON p.id=d.project_id WHERE d.id=? AND p.metadata IS NOT NULL''', (document_id,)).fetchone()
        return dict(row) if row else None
