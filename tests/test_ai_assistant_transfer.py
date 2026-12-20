"""Human-published proposals are portable, while private chat remains private."""
import json
import unittest
from uuid import uuid4
import zipfile

import test_ai_team_transfer as transfer_fixture


class AiAssistantTransferTests(unittest.TestCase):
    def setUp(self):
        self.f=transfer_fixture.AiTeamTransferTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_review_proposal_provenance_survives_project_package(self):
        self.f.f.conn.execute('UPDATE ai_team_runs SET source=? WHERE id=?',
            (json.dumps({'channel':'ai_assistant'}),self.f.run_id))
        self.f.f.conn.commit()
        package=self.f.package()
        conn,_=self.f.target(package)
        row=conn.execute('SELECT source,state FROM ai_team_runs').fetchone()
        self.assertEqual(json.loads(row['source'])['channel'],'ai_assistant')
        self.assertEqual(row['state'],'imported')

    def test_private_assistant_turns_are_not_project_data(self):
        identity=uuid4().hex
        self.f.f.conn.execute('''INSERT INTO ai_assistant_turns
            (id,project_id,actor_id,operation_id,fingerprint,message,state,provider_plan,context,history,facts,answer,proposals,tag_suggestions,created_at,updated_at)
            VALUES (?,?,1,?,'fingerprint','private-assistant-message','completed','{}','{}','[]','{}','private-assistant-answer','[]','[]',1,2)''',
            (identity,self.f.f.project,uuid4().hex))
        self.f.f.conn.commit()
        package=self.f.package()
        with zipfile.ZipFile(package.path) as archive:
            self.assertFalse(any('ai_assistant' in name for name in archive.namelist()))
            payload=b'\n'.join(archive.read(name) for name in archive.namelist())
            self.assertNotIn(b'private-assistant-message',payload)
            self.assertNotIn(b'private-assistant-answer',payload)
        conn,_=self.f.target(package)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_assistant_turns').fetchone()[0],0)

    def test_paid_chat_grants_and_token_reservations_are_not_imported(self):
        self.f.f.conn.execute('UPDATE translator_project_access SET allow_ai_chat=1 WHERE user_id=2 AND project_id=?',
            (self.f.f.project,))
        self.f.f.conn.execute('''INSERT INTO ai_assistant_token_reservations
            VALUES (?,2,?,10000,10000,2048,NULL,'unknown','2026-10-12','2026-10',100)''',
            (uuid4().hex,self.f.f.project))
        self.f.f.conn.execute('INSERT INTO project_ai_chat_operations VALUES (1,?,?,2,?,?)',
            (uuid4().hex,self.f.f.project,'private-budget-fingerprint','{"private":"paid-chat-grant"}'))
        self.f.f.conn.commit()
        package=self.f.package()
        with zipfile.ZipFile(package.path) as archive:
            payload=b'\n'.join(archive.read(name) for name in archive.namelist())
            self.assertNotIn(b'paid-chat-grant',payload)
            self.assertNotIn(b'private-budget-fingerprint',payload)
            self.assertFalse(any('ai_assistant' in name for name in archive.namelist()))
        conn,_=self.f.target(package)
        self.assertFalse(any(row[0] for row in conn.execute('SELECT allow_ai_chat FROM translator_project_access')))
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_assistant_token_reservations').fetchone()[0],0)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM project_ai_chat_operations').fetchone()[0],0)
