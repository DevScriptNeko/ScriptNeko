"""Bounded projections; credentials and every section use one read transaction."""

import json
from .job_controls import JobControlsRepository
from .self_account import CredentialsUnitOfWork
from scriptneko.services.projects import ProjectError

RESULT_BYTES = 2 * 1024 * 1024


class JobQueriesRepository(JobControlsRepository):
    def page(self, page, per_page, project_id, state):
        where = '''p.metadata IS NOT NULL AND j.rowid IN
            (SELECT MAX(rowid) FROM translation_jobs GROUP BY document_id,CASE WHEN document_id IS NULL THEN id END)'''
        args = []
        for column, value in [('j.project_id', project_id), ('j.state', state)]:
            if value is not None:
                where += ' AND ' + column + '=?'
                args.append(value)
        source = ' FROM translation_jobs j JOIN projects p ON p.id=j.project_id WHERE ' + where
        total = self.conn.execute('SELECT COUNT(*)' + source, args).fetchone()[0]
        ids = [row[0] for row in self.conn.execute('SELECT j.id' + source +
               ' ORDER BY j.rowid DESC LIMIT ? OFFSET ?', [*args, per_page, (page-1)*per_page])]
        rows = {row['id']: row for row in self.summaries(identities=ids)}
        return dict(items=[rows[key] for key in ids], total=total, page=page, per_page=per_page)

    def detail(self, identity, page, per_page, include_result, results_page):
        row = self.conn.execute('''SELECT json_extract(j.snapshot,'$.compacted_at') AS compacted_at
            FROM translation_jobs j JOIN projects p ON p.id=j.project_id
            WHERE j.id=? AND p.metadata IS NOT NULL''', (identity,)).fetchone()
        if row is None:
            raise ProjectError('not_found', 'Job not found')
        result = self.summaries(identity=identity)[0] | {'compacted_at': row['compacted_at']}
        source = ''' FROM translation_attempts a JOIN translation_batches b ON b.id=a.batch_id
            WHERE b.job_id=?'''
        result['attempts_total'] = self.conn.execute('SELECT COUNT(*)' + source, (identity,)).fetchone()[0]
        result['attempts'] = [dict(row) for row in self.conn.execute('''SELECT a.id,a.batch_id,
            a.number,a.state,a.started_at,a.finished_at,a.error_code''' + source +
            ' ORDER BY b.position,a.number,a.id LIMIT ? OFFSET ?', (identity,per_page,(page-1)*per_page))]
        result.update(page=page, per_page=per_page)
        if include_result:
            result['results_total'] = self.conn.execute(
                'SELECT COUNT(*) FROM translation_batches WHERE job_id=?', (identity,)).fetchone()[0]
            args = (identity,per_page,(results_page-1)*per_page)
            source = ' FROM translation_batches WHERE job_id=? ORDER BY position,id LIMIT ? OFFSET ?'
            # Check bytes in SQL before materializing/decoding private document text.
            size = self.conn.execute('SELECT COALESCE(SUM(size),0) FROM (SELECT '
                'COALESCE(length(CAST(result AS BLOB)),0) AS size' + source + ')', args).fetchone()[0]
            if size > RESULT_BYTES:
                raise ProjectError('too_large', 'Result page exceeds 2 MiB; request a smaller page')
            result['results_page'] = results_page
            result['results'] = [dict(batch_id=row['id'], state=row['state'],
                result=json.loads(row['result']) if row['result'] is not None else None)
                for row in self.conn.execute('SELECT id,state,result' + source,args)]
        return result

    def exchange(self, identity, attempt_id):
        source = ''' FROM translation_attempts a
            JOIN translation_batches b ON b.id=a.batch_id
            JOIN translation_jobs j ON j.id=b.job_id
            JOIN projects p ON p.id=j.project_id
            WHERE j.id=? AND a.id=? AND p.metadata IS NOT NULL'''
        args = (identity, attempt_id)
        # Limit UTF-8 bytes in SQLite before loading document/model contents.
        size = self.conn.execute('''SELECT
            COALESCE(length(CAST(json_extract(b.snapshot,'$.request') AS BLOB)),0)
            + COALESCE(length(CAST(json_extract(j.snapshot,'$.settings') AS BLOB)),0)
            + COALESCE(length(CAST(a.response_text AS BLOB)),0)
            + CASE WHEN a.state='received' THEN COALESCE(length(CAST(b.result AS BLOB)),0) ELSE 0 END
            AS size''' + source, args).fetchone()
        if size is None:
            raise ProjectError('not_found', 'Provider attempt not found')
        if size['size'] > RESULT_BYTES:
            raise ProjectError('too_large', 'Provider exchange exceeds 2 MiB')
        row = self.conn.execute('''SELECT j.id AS job_id,a.id AS attempt_id,a.batch_id,
            j.provider,a.number,a.response_text,a.response_tokens,
            json_extract(j.snapshot,'$.compacted_at') AS compacted_at,
            json_extract(j.snapshot,'$.settings') AS settings,
            json_extract(b.snapshot,'$.request') AS request,
            CASE WHEN a.state='received' THEN b.result ELSE NULL END AS result'''
            + source, args).fetchone()
        frozen = json.loads(row['request']) if row['request'] is not None else None
        settings = json.loads(row['settings']) if row['settings'] is not None else {}
        request = None
        if frozen is not None:
            # Do not expose entries, revision baselines, actor data, hooks,
            # arbitrary snapshot fields or transport authentication headers.
            request = {name: frozen[name] for name in
                       ('system', 'user', 'source_locale', 'target_locale', 'timeout')}
            model = settings.get('model')
            request.update(provider=row['provider'], model=model if isinstance(model, str) else None,
                           settings=settings, attempt=row['number'] - 1)
        return dict(job_id=row['job_id'], attempt_id=row['attempt_id'], batch_id=row['batch_id'],
                    request=request, response=(dict(text=row['response_text'], tokens=row['response_tokens'])
                        if row['response_text'] is not None else None),
                    result=json.loads(row['result']) if row['result'] is not None else None,
                    compacted_at=row['compacted_at'])

    def batch(self, identity, batch_id, page, per_page):
        from .translation_batches import TranslationBatchesRepository
        return TranslationBatchesRepository(self.conn).detail(identity, batch_id, page, per_page)


class JobQueriesWork(CredentialsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.jobs = JobQueriesRepository(self.connection)
        return self
