"""Attempt projection on the same snapshot as current administrator credentials."""
import re
from .self_account import CredentialsUnitOfWork

ERROR_CODES = {'timeout', 'network', 'rate_limit', 'unavailable', 'invalid', 'input',
               'conflict', 'locked', 'forbidden', 'source_changed', 'provider_changed', 'uncertain', 'provider'}


class AttemptsRepository:
    def __init__(self, connection):
        self.connection = connection

    def project_exists(self, project_id):
        return self.connection.execute('SELECT 1 FROM projects WHERE id=? AND metadata IS NOT NULL', (project_id,)).fetchone() is not None

    def _scope(self, project_id, key):
        if key is None:
            # Begin at indexed project documents and detached job identities.
            # Do not scan the global attempt table to discover project scope.
            return '''SELECT j.id,j.provider,d.file_key
                FROM documents d CROSS JOIN translation_jobs j
                WHERE d.project_id=? AND j.document_id=d.id AND j.project_id=d.project_id
                UNION ALL SELECT j.id,j.provider,j.file_key FROM translation_jobs j
                WHERE j.document_id IS NULL AND j.project_id=?''', (project_id, project_id)
        else:
            # A live document owns its history by identity, including renames.
            # Detached history must not attach to a replacement at the same key.
            document = self.connection.execute(
                'SELECT id FROM documents WHERE project_id=? AND file_key=?',
                (project_id, key)).fetchone()
            if document is not None:
                return '''SELECT j.id,j.provider,? AS file_key FROM translation_jobs j
                    WHERE j.document_id=? AND j.project_id=?''', (key, document['id'], project_id)
            else:
                return '''SELECT j.id,j.provider,j.file_key FROM translation_jobs j
                    WHERE j.document_id IS NULL AND j.project_id=? AND j.file_key=?''', (project_id, key)

    def page(self, project_id, key, page, per_page, status):
        scope, args = self._scope(project_id, key)
        prefix = 'WITH scoped_jobs AS (' + scope + ') '
        condition = {'all': '', 'success': " AND a.state='received'", 'error': " AND a.state IN ('failed','uncertain')"}[status]
        # CROSS JOIN keeps scope before its indexed children even without ANALYZE.
        query = ''' FROM scoped_jobs j CROSS JOIN translation_batches b
            CROSS JOIN translation_attempts a WHERE b.job_id=j.id AND a.batch_id=b.id''' + condition
        total = self.connection.execute(prefix + 'SELECT COUNT(*)' + query, args).fetchone()[0]
        # Never select provider responses, job error_message, snapshots or results.
        rows = self.connection.execute(prefix + '''SELECT a.id,a.number,a.state,a.started_at,a.finished_at,a.error_code,
            j.id AS job_id,j.file_key,j.provider,
            b.position AS batch_position''' + query + ' ORDER BY a.started_at DESC,a.id DESC LIMIT ? OFFSET ?',
            (*args, per_page, (page - 1) * per_page)).fetchall()
        items=[]
        for row in rows:
            item=dict(row)
            item['provider']=item['provider'] if re.fullmatch('[a-z][a-z0-9_.:-]{0,127}', item['provider']) else 'unknown'
            item['error_code']=item['error_code'] if item['error_code'] in ERROR_CODES or item['error_code'] is None else 'unknown'
            items.append(item)
        return dict(project_id=project_id, file_key=key, page=page, per_page=per_page,
                    filter=status, total=total, items=items)


class DiagnosticsUnitOfWork(CredentialsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        from .translation_batches import TranslationBatchesRepository
        self.attempts = AttemptsRepository(self.connection)
        self.batches = TranslationBatchesRepository(self.connection)
        return self
