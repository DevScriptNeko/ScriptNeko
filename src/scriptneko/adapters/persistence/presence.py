"""Read-only identity and selection lookup for live presence."""
from .projects import ProjectsUnitOfWork


class PresenceRepository:
    def __init__(self, connection):
        self.conn = connection

    def account(self, user_id):
        return self.conn.execute('SELECT id,username,role,is_active,password_hash FROM translator_users WHERE id=?', (user_id,)).fetchone()

    def selection(self, project_id, document_id, entry_id):
        document = self.conn.execute('SELECT file_key FROM documents WHERE id=? AND project_id=?', (document_id, project_id)).fetchone()
        if not document:
            return None
        if entry_id is not None and not self.conn.execute('''SELECT 1 FROM translator_editor_entries
            WHERE document_id=? AND id=?''', (document_id, entry_id)).fetchone():
            return None
        return dict(document_id=document_id, file_key=document['file_key'], entry_id=entry_id)


class PresenceWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        from .sessions import SessionsRepository
        self.sessions = SessionsRepository(self.connection)
        self.presence = PresenceRepository(self.connection)
        return self
