"""V55→V56 preserves historical IDs/exchanges and changes only typed schema/settings."""
import json
import sqlite3
import unittest

from scriptneko.adapters.persistence.ai_team_schema import ai_team
from scriptneko.adapters.persistence.ai_team_graphics_schema import ai_team_graphics
from scriptneko.domain.ai_team import defaults,ROLE_PROMPTS,digest


class GraphicsTeamMigrationTests(unittest.TestCase):
    def test_rebuild_preserves_foreign_rows_attribution_and_exact_received_exchange(self):
        conn=sqlite3.connect(':memory:');conn.row_factory=sqlite3.Row;self.addCleanup(conn.close)
        for sql in ('CREATE TABLE projects(id TEXT PRIMARY KEY,metadata TEXT)',
            'CREATE TABLE documents(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id))',
            'CREATE TABLE translator_users(id INTEGER PRIMARY KEY)',
            'CREATE TABLE translator_editor_entries(id INTEGER PRIMARY KEY)',
            'CREATE TABLE translator_tasks(id INTEGER PRIMARY KEY)',
            'CREATE TABLE project_graphics(id TEXT PRIMARY KEY)',
            'CREATE TABLE graphic_upload_sessions(id TEXT PRIMARY KEY)',
            'CREATE TABLE package_attributions(table_name TEXT,row_id TEXT)'):
            conn.execute(sql)
        ai_team(conn,None)
        saved=defaults()
        for value in saved['roles'].values():value.pop('prompts')
        pid,rid,did,pid2='a'*32,'b'*32,'c'*32,'d'*32
        snapshot=dict(entries=[dict(id=1,document_id=did,unit_id='first',revision=4,source_text='Hello',target_text='Cześć',speaker='Alice')],
            context=dict(id=pid,source_locale='en',target_locale='pl'),provider_plan=dict(roles={}),role_order=[],settings_revision=digest(saved))
        conn.execute('INSERT INTO projects VALUES (?,?)',(pid,json.dumps(dict(name='Existing game',_ai_team=saved))))
        conn.execute('INSERT INTO documents VALUES (?,?)',(did,pid));conn.execute('INSERT INTO translator_users VALUES (1)')
        conn.execute('INSERT INTO translator_editor_entries VALUES (1)')
        conn.execute('''INSERT INTO ai_team_runs(id,project_id,document_id,actor_id,state,snapshot,settings,source,created_at,updated_at)
            VALUES (?,?,?,1,'running',?,?,?,10,20)''',(rid,pid,did,json.dumps(snapshot),json.dumps(saved),json.dumps(dict(channel='internal'))))
        conn.execute('''INSERT INTO ai_team_proposals(id,run_id,project_id,document_id,entry_id,base_revision,source_text,target_before,proposed_text,rationale,role,diagnostics,state,created_at,updated_at)
            VALUES (?,?,?,?,1,4,'Hello','Cześć','Witaj','Historical review','proofreader','[]','pending',10,20)''',(pid2,rid,pid,did))
        request=json.dumps(dict(system='Exact old system prompt',user='1::Hello'))
        conn.execute("INSERT INTO ai_team_attempts(id,run_id,role,round,number,state,request,response,usage_tokens,started_at) VALUES (?,?,'proofreader',1,1,'received',?,'Exact old response',35,10)",('e'*32,rid,request))
        conn.execute("INSERT INTO package_attributions VALUES ('ai_team_runs',?)",(rid,));conn.commit()
        conn.execute('PRAGMA foreign_keys=OFF');conn.execute('BEGIN IMMEDIATE');ai_team_graphics(conn,None)
        self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')),[]);conn.commit();conn.execute('PRAGMA foreign_keys=ON')
        row=dict(conn.execute('SELECT * FROM ai_team_runs').fetchone())
        self.assertEqual((row['id'],row['document_id'],row['kind'],row['state']),(rid,did,'dialogues','running'))
        self.assertEqual(conn.execute('SELECT run_id FROM ai_team_proposals').fetchone()[0],rid)
        attempt=conn.execute('SELECT request,response,usage_tokens,token_reservation FROM ai_team_attempts').fetchone()
        self.assertEqual(tuple(attempt),(request,'Exact old response',35,0))
        self.assertEqual(conn.execute('SELECT row_id FROM package_attributions').fetchone()[0],rid)
        settings=json.loads(row['settings']);metadata=json.loads(conn.execute('SELECT metadata FROM projects').fetchone()[0])
        self.assertEqual(metadata['name'],'Existing game');self.assertEqual(metadata['_ai_team'],settings)
        self.assertEqual(settings['roles']['proofreader']['prompts'],ROLE_PROMPTS['proofreader'])
        self.assertEqual(json.loads(row['snapshot'])['settings_revision'],digest(settings))
        self.assertEqual(row['tokens_reserved'],0)
