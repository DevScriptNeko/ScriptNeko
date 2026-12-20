"""Private, bounded batch views; retry attempts remain children of one batch."""

import json
import re

from scriptneko.domain.translation import request_sources
from scriptneko.services.projects import ProjectError
from .translation_diagnostics import AttemptsRepository, ERROR_CODES

PAYLOAD_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
STATE_SQL = """CASE WHEN b.state='applied' THEN 'translated'
    WHEN a.state='uncertain' THEN 'uncertain'
    WHEN a.state='failed' OR (a.state='received' AND a.error_code IS NOT NULL) THEN 'error'
    WHEN b.state='received' THEN 'saving' ELSE 'sent' END"""
LATEST_SQL = "a.number=(SELECT MAX(previous.number) FROM translation_attempts previous WHERE previous.batch_id=b.id)"
METADATA_SQL = '''b.id AS batch_id,n.number AS batch_number,b.position AS batch_position,
    j.id AS job_id,j.file_key,j.provider,b.unit_count,
    (SELECT COUNT(*) FROM translation_attempts counted WHERE counted.batch_id=b.id) AS attempts_total,
    a.id AS attempt_id,a.number AS attempt_number,a.state AS attempt_state,
    a.started_at,a.finished_at,a.error_code,'''+STATE_SQL+' AS state'


def technical_attempt(row, job_id, file_key, provider, position):
    error = row['error_code']
    return dict(id=row['id'], number=row['number'], state=row['state'],
                started_at=row['started_at'], finished_at=row['finished_at'],
                error_code=error if error in ERROR_CODES or error is None else 'unknown',
                job_id=job_id, file_key=file_key, provider=provider, batch_position=position)


def batch_metadata(row):
    provider = row['provider'] if re.fullmatch('[a-z][a-z0-9_.:-]{0,127}', row['provider']) else 'unknown'
    result = {key: row[key] for key in ('batch_id', 'batch_number', 'batch_position', 'job_id',
                                      'file_key', 'state', 'unit_count', 'attempts_total')}
    result['provider'] = provider
    attempt = dict(id=row['attempt_id'], number=row['attempt_number'], state=row['attempt_state'],
                   started_at=row['started_at'], finished_at=row['finished_at'], error_code=row['error_code'])
    result['latest_attempt'] = technical_attempt(attempt, row['job_id'], row['file_key'], provider, row['batch_position'])
    return result


def dialogue_rows(snapshot, result):
    if 'request' not in snapshot or 'units' not in snapshot:
        return None
    units = snapshot['units']
    if len(units) > MAX_ROWS:
        raise ProjectError('too_large', 'Batch contains more than 1000 dialogue rows')
    # This is the literal source segment in the frozen SDK request, not a
    # current document or a reconstruction from provider response order.
    sent = request_sources(snapshot['request']['user'])
    labels = {row['unit_id']: row for row in snapshot.get('rows', [])}
    rows = []
    for uid, _gender, _text, speaker in units:
        identity = str(uid)
        label = labels.get(identity, {})
        rows.append(dict(unit_id=identity, speaker=speaker,
                         character_name=label.get('character_name'), source=sent[identity],
                         target=result.get(identity) if result is not None else None))
    return rows


class TranslationBatchesRepository(AttemptsRepository):
    def batch_page(self, project_id, key, page, per_page, status):
        scope, args = self._scope(project_id, key)
        prefix = 'WITH scoped_jobs AS (' + scope + ') '
        source = ''' FROM scoped_jobs j CROSS JOIN translation_batches b
            CROSS JOIN translation_batch_numbers n CROSS JOIN translation_attempts a
            WHERE b.job_id=j.id AND n.batch_id=b.id AND a.batch_id=b.id AND ''' + LATEST_SQL
        condition = {'all': '', 'success': " AND b.state='applied'",
                     'error': " AND ("+STATE_SQL+") IN ('error','uncertain')"}[status]
        source += condition
        total = self.connection.execute(prefix + 'SELECT COUNT(*)' + source, args).fetchone()[0]
        rows = self.connection.execute(prefix + 'SELECT ' + METADATA_SQL + source +
            ' ORDER BY a.started_at DESC,n.number DESC LIMIT ? OFFSET ?',
            (*args, per_page, (page-1)*per_page)).fetchall()
        return dict(project_id=project_id, file_key=key, page=page, per_page=per_page,
                    filter=status, total=total, items=[batch_metadata(row) for row in rows])

    def detail(self, job_id, batch_id, page, per_page):
        scope = '''SELECT j.id,j.project_id,j.provider,COALESCE(d.file_key,j.file_key) AS file_key,
            j.snapshot FROM translation_jobs j JOIN projects p ON p.id=j.project_id
            LEFT JOIN documents d ON d.id=j.document_id WHERE j.id=? AND p.metadata IS NOT NULL'''
        prefix = 'WITH scoped_jobs AS (' + scope + ') '
        source = ''' FROM scoped_jobs j CROSS JOIN translation_batches b
            CROSS JOIN translation_batch_numbers n CROSS JOIN translation_attempts a
            WHERE b.job_id=j.id AND b.id=? AND n.batch_id=b.id AND a.batch_id=b.id AND ''' + LATEST_SQL
        args = (job_id, batch_id)
        # SQL validates the private row count/bytes before JSON reaches Python.
        checked = self.connection.execute(prefix+'''SELECT
            COALESCE(length(CAST(b.snapshot AS BLOB)),0)+COALESCE(length(CAST(b.result AS BLOB)),0) AS size,
            COALESCE(json_array_length(b.snapshot,'$.units'),0) AS rows''' + source, args).fetchone()
        if checked is None:
            raise ProjectError('not_found', 'Translation batch not found')
        if checked['size'] > PAYLOAD_BYTES or checked['rows'] > MAX_ROWS:
            raise ProjectError('too_large', 'Batch dialogue payload exceeds its limit')
        row = self.connection.execute(prefix+'SELECT '+METADATA_SQL+''',j.project_id,
            json_extract(j.snapshot,'$.compacted_at') AS compacted_at,b.snapshot,b.result'''+source, args).fetchone()
        result = batch_metadata(row)
        snapshot = json.loads(row['snapshot'])
        parsed = json.loads(row['result']) if row['result'] is not None else None
        result.update(project_id=row['project_id'], compacted_at=row['compacted_at'],
                      rows=dialogue_rows(snapshot, parsed), page=page, per_page=per_page)
        attempts = self.connection.execute('''SELECT id,number,state,started_at,finished_at,error_code
            FROM translation_attempts WHERE batch_id=? ORDER BY number DESC,id DESC LIMIT ? OFFSET ?''',
            (batch_id,per_page,(page-1)*per_page)).fetchall()
        result['attempts'] = [technical_attempt(attempt, job_id, row['file_key'], result['provider'],
                                               row['batch_position']) for attempt in attempts]
        return result
