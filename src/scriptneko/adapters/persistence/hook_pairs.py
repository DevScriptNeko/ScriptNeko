"""Ordered translated entries for hook/native navigation, not browser hook index."""
from .sqlite import connect

_ORDERED_PAIRS = '''
                FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
                JOIN projects p ON p.id=d.project_id
                WHERE p.id=? AND p.metadata IS NOT NULL
                  AND e.target_text IS NOT NULL AND e.target_text!='' AND e.target_text!=e.source_text
                  AND e.source_text IS NOT NULL AND e.source_text!=''
                ORDER BY d.file_key,e.unit_order,e.id'''


class HookPairs:
    def __init__(self, database):
        self.database = database

    def __call__(self, project_id):
        with connect(self.database) as connection:
            return [dict(row) for row in connection.execute(
                'SELECT e.id,d.file_key,e.unit_order,e.source_text,e.target_text ' + _ORDERED_PAIRS,
                (project_id,))]

    def ids(self, project_id):
        """Load native navigation without constructing the fuzzy matching index."""
        with connect(self.database) as connection:
            return tuple(row['id'] for row in connection.execute('SELECT e.id ' + _ORDERED_PAIRS, (project_id,)))
