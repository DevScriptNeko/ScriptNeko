"""CAS checkpoints, not a provider queue; the AI-team run owns execution."""
import json

from scriptneko.services.edits import EditError


FIELDS = set('run_id project_id graphic_id position source_version_id source_sha256 graphic_revision tag_revision localization_revision stage state attempt_id analysis_cache_key quality_cache_key image_job_id result error_code revision created_at updated_at'.split())
CHANGES = FIELDS - {'run_id','project_id','graphic_id','position','source_version_id','source_sha256','created_at','revision'}


def decode(row):
    if row is None:
        return None
    value = dict(row)
    value['result'] = json.loads(value['result'])
    return value


class GraphicAiWorkflowRepository:
    def __init__(self, connection):
        self.conn = connection

    def insert(self, row):
        if set(row) != FIELDS:
            raise ValueError('Complete graphics workflow checkpoint required')
        values = row | {'result':json.dumps(row['result'],ensure_ascii=False,allow_nan=False,separators=(',',':'))}
        self.conn.execute('INSERT INTO ai_team_graphic_workflow_items('+','.join(values)+') VALUES ('+','.join('?' for _ in values)+')',tuple(values.values()))

    def read(self, run_id, graphic_id):
        return decode(self.conn.execute('SELECT * FROM ai_team_graphic_workflow_items WHERE run_id=? AND graphic_id=?',(run_id,graphic_id)).fetchone())

    def items(self, run_id):
        return [decode(row) for row in self.conn.execute('SELECT * FROM ai_team_graphic_workflow_items WHERE run_id=? ORDER BY position',(run_id,))]

    def by_attempt(self, attempt_id):
        return decode(self.conn.execute('SELECT * FROM ai_team_graphic_workflow_items WHERE attempt_id=?',(attempt_id,)).fetchone())

    def by_image_job(self, image_job_id):
        return decode(self.conn.execute('SELECT * FROM ai_team_graphic_workflow_items WHERE image_job_id=?',(image_job_id,)).fetchone())

    def update(self, row, values):
        if not values or set(values)-CHANGES:
            raise ValueError('Unknown graphics workflow checkpoint update')
        values = values | {'revision':row['revision']+1}
        if 'result' in values:
            values['result'] = json.dumps(values['result'],ensure_ascii=False,allow_nan=False,separators=(',',':'))
        saved = self.conn.execute('UPDATE ai_team_graphic_workflow_items SET '+','.join(key+'=?' for key in values)+' WHERE run_id=? AND graphic_id=? AND revision=?',(*values.values(),row['run_id'],row['graphic_id'],row['revision']))
        if saved.rowcount != 1:
            raise EditError('conflict','Graphics workflow checkpoint changed')
        return self.read(row['run_id'],row['graphic_id'])
