"""Workflow state and authority on one caller-owned SQLite transaction."""
import json
from .edits import EditsRepository
from .projects import ProjectsUnitOfWork, DocumentsRepository
from .package_people import label_sql, clear_attribution


class FileWorkflowRepository:
    def __init__(self, connection):
        self.conn = connection

    def authorize(self, actor, project_id, *, module='dialogues'):
        return EditsRepository(self.conn).authorize(actor, project_id, 'editor', module=module)

    def document(self, project_id, document_id):
        row = self.conn.execute("""SELECT d.id AS document_id,d.file_key FROM documents d
            JOIN projects p ON p.id=d.project_id WHERE d.id=? AND p.id=? AND p.metadata IS NOT NULL""",
            (document_id,project_id)).fetchone()
        return dict(row) if row else None

    def find(self, project_id, key):
        row = self.conn.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?',(project_id,key)).fetchone()
        return row['id'] if row else None

    def ensure(self, project_id, key):
        return DocumentsRepository(self.conn).ensure(project_id,key)

    def members(self, project_id):
        users = [dict(r) for r in self.conn.execute("""SELECT u.id,u.username,u.role,u.is_active
            FROM translator_project_access a JOIN translator_users u ON u.id=a.user_id
            WHERE a.project_id=? ORDER BY u.username COLLATE NOCASE,u.id""",(project_id,))]
        project_roles = {}
        global_roles = {}
        for row in self.conn.execute('SELECT user_id,role FROM translator_user_project_roles WHERE project_id=? ORDER BY role',(project_id,)):
            project_roles.setdefault(row['user_id'],[]).append(row['role'])
        for row in self.conn.execute("""SELECT r.user_id,r.role FROM translator_user_roles r JOIN translator_project_access a ON a.user_id=r.user_id WHERE a.project_id=? ORDER BY r.role""",(project_id,)):
            global_roles.setdefault(row['user_id'],[]).append(row['role'])
        for user in users:
            user['roles'] = project_roles.get(user['id'],[])
            user['effective_roles'] = user['roles'] or global_roles.get(user['id']) or ['translator']
        return users

    def snapshot(self, document):
        row = self.conn.execute(f"""SELECT COALESCE(s.pipeline_status,'untranslated') AS pipeline_status,
            COALESCE(r.revision,0) AS revision,u.id AS user_id,{label_sql('translator_file_assignments', 'a', 'user_id', 'u.username')} AS username
            FROM documents d
            LEFT JOIN translator_editor_file_status s ON s.document_id=d.id
            LEFT JOIN translator_file_assignments a ON a.document_id=d.id
            LEFT JOIN translator_users u ON u.id=a.user_id
            LEFT JOIN document_workflow_revisions r ON r.document_id=d.id WHERE d.id=?""",
            (document['document_id'],)).fetchone()
        return dict(document_id=document['document_id'],file_key=document['file_key'],
                    pipeline_status=row['pipeline_status'] or 'untranslated',revision=row['revision'],
                    assigned_to=dict(user_id=row['user_id'],username=row['username']) if row['username'] is not None else None)

    def set_status(self, document_id, status, user_id):
        clear_attribution(self.conn, 'translator_editor_file_status', document_id, 'updated_by')
        self.conn.execute('''INSERT INTO translator_editor_file_status
            (document_id,status,pipeline_status,updated_by) VALUES (?,?,?,?)
            ON CONFLICT(document_id) DO UPDATE SET status=excluded.status,
                pipeline_status=excluded.pipeline_status,updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP''',
            (document_id,'complete' if status == 'approved' else 'incomplete',status,user_id))

    def assign(self, document_id, user_id, assigned_by):
        for field in ('user_id', 'assigned_by'):
            clear_attribution(self.conn, 'translator_file_assignments', document_id, field)
        if user_id is None:
            self.conn.execute('DELETE FROM translator_file_assignments WHERE document_id=?', (document_id,))
        else:
            self.conn.execute('''INSERT INTO translator_file_assignments(document_id,user_id,assigned_by)
                VALUES (?,?,?) ON CONFLICT(document_id) DO UPDATE SET user_id=excluded.user_id,
                    assigned_by=excluded.assigned_by,assigned_at=CURRENT_TIMESTAMP''', (document_id,user_id,assigned_by))

    def advance(self, document_id):
        self.conn.execute("""INSERT INTO document_workflow_revisions(document_id,revision) VALUES (?,1)
            ON CONFLICT(document_id) DO UPDATE SET revision=revision+1""",(document_id,))

    def receipt(self, actor, operation):
        row = self.conn.execute('SELECT fingerprint,result FROM file_workflow_operations WHERE actor_key=? AND operation_id=?',(actor,operation)).fetchone()
        return dict(fingerprint=row['fingerprint'],result=json.loads(row['result'])) if row else None

    def record(self, actor, operation, fingerprint, result):
        self.conn.execute('INSERT INTO file_workflow_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)',
                          (actor,operation,fingerprint,json.dumps(result)))


class FileWorkflowWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.workflow = FileWorkflowRepository(self.connection)
        return self
