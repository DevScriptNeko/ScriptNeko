"""Code-owned bounded job queries, compatible with any existing graphics writer."""
import json
from scriptneko.services.edits import EditError

JSON_FIELDS={'body','plan','context','output_metadata','warnings'}
UPDATES={'state','revision','body','context','request','input_image','raw_output','output_image','output_metadata',
         'warnings','tokens_used','usage_known','error_code','lease_owner','lease_until',
         'cancel_requested','dispatch_started','applied_version_id','updated_at','graphic_revision','reserved_tokens'}


def decode(row):
    if row is None:
        return None
    value=dict(row)
    for key in JSON_FIELDS:
        if value.get(key) is not None:
            value[key]=json.loads(value[key])
    return value


class GraphicImageEditsRepository:
    def __init__(self,conn):
        self.conn=conn

    def read(self,pid,job_id):
        return decode(self.conn.execute('SELECT * FROM graphic_image_edits WHERE project_id=? AND id=?',(pid,job_id)).fetchone())

    def by_id(self,job_id):
        return decode(self.conn.execute('SELECT * FROM graphic_image_edits WHERE id=?',(job_id,)).fetchone())

    def admission(self,uid,op):
        return decode(self.conn.execute('SELECT * FROM graphic_image_edits WHERE actor_id=? AND operation_id=?',(uid,op)).fetchone())

    def record(self,values):
        columns={row['name'] for row in self.conn.execute('PRAGMA table_info(graphic_image_edits)')}
        if set(values)!=columns:
            raise ValueError('Exact image-edit job fields required')
        encoded={key:json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')) if key in JSON_FIELDS and value is not None else value for key,value in values.items()}
        self.conn.execute('INSERT INTO graphic_image_edits('+','.join(encoded)+') VALUES ('+','.join('?' for _ in encoded)+')',tuple(encoded.values()))

    def update(self,job_id,values):
        if not values or set(values)-UPDATES:
            raise ValueError('Unsupported image-edit job update')
        encoded={key:json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')) if key in JSON_FIELDS and value is not None else value for key,value in values.items()}
        self.conn.execute('UPDATE graphic_image_edits SET '+','.join(key+'=?' for key in encoded)+' WHERE id=?',(*encoded.values(),job_id))

    def queued(self):
        # Parent controls are checked in SQL before LIMIT, so an old paused
        # workflow cannot starve ordinary jobs later in the same queue.
        return decode(self.conn.execute('''SELECT j.* FROM graphic_image_edits j
            LEFT JOIN ai_team_graphic_workflow_items i ON i.image_job_id=j.id
            LEFT JOIN ai_team_runs r ON r.id=i.run_id AND r.project_id=i.project_id
            WHERE j.state='queued' AND (i.image_job_id IS NULL OR
                (r.state IN ('queued','running') AND r.control_request IS NULL))
            ORDER BY j.created_at,j.id LIMIT 1''').fetchone())

    def workflow_parent(self,job_id):
        row=self.conn.execute('''SELECT r.id AS run_id,r.project_id,r.actor_id,r.state,r.control_request,r.kind,
            json_extract(r.source,'$.workflow') AS workflow,i.graphic_id,i.source_version_id
            FROM ai_team_graphic_workflow_items i JOIN ai_team_runs r ON r.id=i.run_id
            WHERE i.image_job_id=?''',(job_id,)).fetchone()
        return dict(row) if row else None

    def received(self):
        return decode(self.conn.execute("SELECT * FROM graphic_image_edits WHERE state='received' ORDER BY created_at,id LIMIT 1").fetchone())

    def receipt(self,uid,op):
        row=self.conn.execute('SELECT fingerprint,result FROM graphic_image_edit_operations WHERE actor_id=? AND operation_id=?',(uid,op)).fetchone()
        return dict(fingerprint=row['fingerprint'],result=json.loads(row['result'])) if row else None

    def operation(self,uid,pid,op,fingerprint,result):
        if (self.conn.execute('SELECT count(*) FROM graphic_image_edit_operations WHERE actor_id=?',(uid,)).fetchone()[0]>=20000
                or self.conn.execute('SELECT count(*) FROM graphic_image_edit_operations').fetchone()[0]>=100000):
            raise EditError('capacity','Image operation history capacity reached; contact the administrator')
        self.conn.execute('INSERT INTO graphic_image_edit_operations VALUES (?,?,?,?,?)',
            (uid,op,pid,fingerprint,json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(',',':'))))
