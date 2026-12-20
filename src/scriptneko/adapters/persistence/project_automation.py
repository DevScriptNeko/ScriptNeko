"""Small SQL projection used inside the existing authorized unit of work."""
import json
from scriptneko.services.edits import EditError
JSON_FIELDS = {"plan","scope","result","data"}
def decode(row):
    if row is None: return None
    value=dict(row)
    for key in JSON_FIELDS & value.keys(): value[key]=json.loads(value[key])
    return value

def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",",":"), allow_nan=False)

class AutomationRepository:
    def __init__(self, conn): self.conn=conn
    def run(self, run_id):
        return decode(self.conn.execute("SELECT * FROM project_automation_runs WHERE id=?",(run_id,)).fetchone())
    def list(self,pid,limit=20):
        return [decode(row) for row in self.conn.execute("SELECT * FROM project_automation_runs WHERE project_id=? ORDER BY created_at DESC,id DESC LIMIT ?",(pid,limit))]
    def steps(self,rid):
        return [decode(row) for row in self.conn.execute("SELECT * FROM project_automation_steps WHERE run_id=? ORDER BY position",(rid,))]
    def next_step(self,rid):
        return decode(self.conn.execute("SELECT * FROM project_automation_steps WHERE run_id=? AND state NOT IN ('completed','issues') ORDER BY position LIMIT 1",(rid,)).fetchone())
    def has_issues(self,rid):
        return self.conn.execute("SELECT 1 FROM project_automation_steps WHERE run_id=? AND state='issues' LIMIT 1",(rid,)).fetchone()is not None
    def visible_steps(self,rid,limit=500):
        return [decode(row)for row in self.conn.execute("SELECT id,run_id,position,stage,state,scope,child_id,result,error_code FROM project_automation_steps WHERE run_id=? ORDER BY position LIMIT ?",(rid,limit))]
    def step(self,sid):
        return decode(self.conn.execute("SELECT * FROM project_automation_steps WHERE id=?",(sid,)).fetchone())
    def event(self,rid,kind,data,now):
        self.conn.execute("INSERT INTO project_automation_events(run_id,kind,data,created_at)VALUES(?,?,?,?)",(rid,kind,encode(data),now))
    def events(self,rid,after=0):
        return [decode(row) for row in self.conn.execute("SELECT * FROM project_automation_events WHERE run_id=? AND seq>? ORDER BY seq LIMIT 100",(rid,after))]
    def insert_run(self,row): self._insert("project_automation_runs",row)
    def insert_step(self,row): self._insert("project_automation_steps",row)
    def _insert(self,table,row):
        self.conn.execute("INSERT INTO "+table+"("+",".join(row)+")VALUES("+",".join("?"for _ in row)+")",tuple(encode(v)if k in JSON_FIELDS else v for k,v in row.items()))
    def update_run(self,rid,**values): self._update("project_automation_runs",rid,values)
    def update_step(self,sid,**values): self._update("project_automation_steps",sid,values)
    def _update(self,table,rid,values):
        self.conn.execute("UPDATE "+table+" SET "+",".join(k+"=?"for k in values)+" WHERE id=?",tuple(encode(v)if k in JSON_FIELDS else v for k,v in values.items())+(rid,))
    def receipt(self,actor,op,fingerprint):
        row=self.conn.execute("SELECT fingerprint,result FROM project_automation_operations WHERE actor_id=? AND operation_id=?",(actor,op)).fetchone()
        if row and row['fingerprint']!=fingerprint: raise EditError('operation_conflict','Operation identity already used for another command')
        return json.loads(row['result'])if row else None
    def record(self,actor,op,fingerprint,result):
        self.conn.execute("INSERT INTO project_automation_operations VALUES(?,?,?,?)",(actor,op,fingerprint,encode(result)))
