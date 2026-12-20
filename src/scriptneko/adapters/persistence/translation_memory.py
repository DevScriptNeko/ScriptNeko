"""Translation memory reads within the caller's authorization snapshot."""
from .projects import ProjectsUnitOfWork
from .edits import EditsRepository
from .languages import language_pair


class MemoryRepository:
    def __init__(self, connection, surface):
        self.conn, self.surface = connection, surface

    def authorize(self, actor, project_id):
        return EditsRepository(self.conn).authorize(actor, project_id, self.surface)

    def context(self, project_id):
        pair = language_pair(self.conn, project_id)
        row = self.conn.execute('SELECT revision FROM tm_generations WHERE project_id=?', (project_id,)).fetchone()
        return pair.source, pair.target, row[0] if row else 0

    def rows(self, project_id, context):
        return self.conn.execute('''SELECT source_text,target_text,usage_count
            FROM translator_translation_memory WHERE project_id=? AND source_locale=? AND target_locale=?
            ORDER BY id''', (project_id, *context[:2]))

    def exact(self, project_id, context, source):
        row = self.conn.execute('''SELECT source_text,target_text,usage_count
            FROM translator_translation_memory WHERE project_id=? AND source_locale=? AND target_locale=? AND source_text=?''',
            (project_id, *context[:2], source)).fetchone()
        return dict(row) if row else None


class MemoryWork(ProjectsUnitOfWork):
    def __init__(self, path, *, surface='editor'):
        super().__init__(path)
        self.surface = surface

    def __enter__(self):
        super().__enter__()
        self.memory = MemoryRepository(self.connection, self.surface)
        return self
