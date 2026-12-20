"""Read-only project queries on a caller-owned connection and transaction."""
from .projects import ProjectsUnitOfWork
from .edits import EditsRepository
from scriptneko.services.edits import ENTRY_FIELDS
from .package_people import label_sql


def search_conditions(query, scope=None):
    scope = scope or {'source', 'target'}
    # Search is literal substring matching, not user-provided LIKE syntax.
    escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    pattern = f'%{escaped}%'
    fields = ['e.unit_id', 'e.speaker']
    fields += [f'e.{name}_text' for name in ('source', 'target') if name in scope]
    return ' OR '.join(f"{field} LIKE ? ESCAPE '\\'" for field in fields), [pattern] * len(fields)


def filter_conditions(project_id: str, file_key=None, edited_by=None, with_comments=False,
                                 with_attachments=False, unapproved=False, char_limit=None):
    """Shared WHERE-clause builder for the advanced dialogue filters (used both for
    entry-level matching within one open file, and file-level filtering of the sidebar)."""
    conditions = ['d.project_id = ?']
    params = [project_id]
    if file_key:
        conditions.append('d.file_key = ?')
        params.append(file_key)
    if edited_by:
        conditions.append(f'''e.id IN (
            SELECT h.entry_id FROM translator_editor_history h
            LEFT JOIN translator_users u ON h.user_id = u.id
            WHERE {label_sql('translator_editor_history', 'h', 'user_id', 'u.username')} = ?
        )''')
        params.append(edited_by)
    if with_comments:
        conditions.append("EXISTS (SELECT 1 FROM translator_comments c WHERE c.kind='editor' AND c.entry_id=e.id)")
    if with_attachments:
        conditions.append('''e.id IN (
            SELECT a.entry_id FROM translator_editor_attachments a
        )''')
    if unapproved:
        conditions.append("(e.target_text IS NULL OR TRIM(e.target_text, char(9)||char(10)||char(11)||char(12)||char(13)||' ') = '')")
    if char_limit is not None:
        conditions.append('LENGTH(e.target_text) > ?')
        params.append(char_limit)
    return conditions, params



class DialogueQueriesRepository:
    def __init__(self, connection):
        self.conn = connection

    def authorize(self, actor, project_id):
        return EditsRepository(self.conn).authorize(actor, project_id, 'editor')

    def document(self, project_id, document_id):
        row = self.conn.execute('SELECT file_key FROM documents WHERE id=? AND project_id=?',
                                (document_id, project_id)).fetchone()
        return dict(row) if row else None

    def clock(self):
        return tuple(self.conn.execute('SELECT epoch,revision FROM dialogue_query_clock WHERE id=1').fetchone())

    def page(self, project_id, kind, options, limit, offset):
        if kind == 'search':
            if len(options['query']) < 3:
                return [], 0
            where, values = search_conditions(options['query'], options['scope'])
            conditions, params = ['d.project_id=?', '(' + where + ')'], [project_id, *values]
        else:
            conditions, params = filter_conditions(project_id, **options)
        joins = """FROM translator_editor_entries e
            JOIN documents d ON d.id=e.document_id
            JOIN projects p ON p.id=d.project_id
            LEFT JOIN translator_users u ON u.id=e.last_edited_by"""
        where = ' WHERE p.metadata IS NOT NULL AND ' + ' AND '.join(conditions)
        order = ' ORDER BY d.file_key,e.unit_order,e.id'
        if kind == 'matching-files':
            select = 'SELECT DISTINCT d.id AS document_id,d.file_key '
            order = ' ORDER BY d.file_key,d.id'
        elif kind == 'matches':
            select = 'SELECT e.id,e.document_id,d.file_key '
        elif kind == 'hook-index':
            select = 'SELECT e.id,e.document_id,d.file_key,e.unit_order,e.speaker,e.source_text,e.target_text '
        else:
            fields = ['e.' + field for field in ENTRY_FIELDS if field not in {'project_id', 'file_key'}]
            select = 'SELECT ' + ','.join(fields) + ',p.id AS project_id,d.file_key,' + label_sql('translator_editor_entries', 'e', 'last_edited_by', 'u.username') + ' AS editor_name '
        total = self.conn.execute('SELECT COUNT(*) FROM (' + select + joins + where + ')', params).fetchone()[0]
        rows = self.conn.execute(select + joins + where + order + ' LIMIT ? OFFSET ?', [*params, limit, offset])
        return [dict(row) for row in rows], total


class DialogueQueriesWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.queries = DialogueQueriesRepository(self.connection)
        return self
