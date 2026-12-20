"""Closed graphics actions and safe one-time migration; no app/provider needed."""
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch

from scriptneko.adapters.persistence.ai_assistant_schema import assistant_graphics_actions
from scriptneko.domain.ai_assistant import decode
from scriptneko.domain.ai_assistant_graphics import visible_facts
from scriptneko.services.edits import EditError
from scriptneko.adapters.ai_assistant_provider import AiAssistantProvider

GID,VID='a'*32,'b'*32


class GraphicsProtocolTests(unittest.TestCase):
    def test_private_writer_snapshot_is_not_sent_as_duplicate_model_or_browser_evidence(self):
        facts=dict(graphic_details=dict(graphic=dict(id=GID,source_text='Start',_snapshot=dict(metadata=dict(source_text='Private duplicate'),digest='host-check'))))
        public=visible_facts(facts)
        self.assertEqual(public['graphic_details']['graphic'],dict(id=GID,source_text='Start'))
        self.assertIn('_snapshot',facts['graphic_details']['graphic'])
        public['graphic_details']['graphic']['source_text']='A browser copy'
        self.assertEqual(facts['graphic_details']['graphic']['source_text'],'Start')

    def test_provider_payload_and_token_reservation_callback_receive_only_visible_evidence(self):
        manager=SimpleNamespace(generate=Mock(return_value=SimpleNamespace(text='Synthetic response',tokens=1)))
        provider=AiAssistantProvider(SimpleNamespace(manager=manager))
        facts=dict(graphic_details=dict(graphic=dict(id=GID,source_text='Start',_snapshot=dict(metadata=dict(source_text='Private duplicate')))))
        row=dict(id=GID,project_id=VID,actor_id=1,message='Review this label',history=[],facts=facts,
            context=dict(source_locale='en',target_locale='pl'),available_tools=['graphic_details'],
            provider_plan=dict(provider='fixture',model='text-fixture',timeout=30,max_output_tokens=1000))
        captured=[]
        with patch.object(provider,'check',return_value={}):
            self.assertEqual(provider.execute(row,dict(id='c'*32,number=1),final=False,on_request=lambda s,u:captured.append(u),on_response=lambda *_:None),'Synthetic response')
        request=manager.generate.call_args.args[1]
        self.assertEqual(request.user,captured[0]);self.assertNotIn('_snapshot',request.user);self.assertNotIn('Private duplicate',request.user)
        self.assertIn('_snapshot',row['facts']['graphic_details']['graphic'])
    def test_no_legacy_model_actions_or_actor_paths_can_cross_the_new_protocol(self):
        base=dict(type='answer',text='Review',proposals=[],tag_suggestions=[])
        for extra in [dict(graphics_proposals=[]),dict(graphics_actions=[dict(name='shell',arguments={},rationale='')]),
            dict(graphics_actions=[dict(name='import_graphic',arguments=dict(name='Menu',upload_id=VID,url='https://example.org/evil.png'),rationale='')]),
            dict(graphics_actions=[dict(name='create_graphic_tag',arguments=dict(name='menu',color='purple',actor_id=1),rationale='')])]:
            with self.subTest(extra=extra),self.assertRaises(EditError):decode(json.dumps(base|extra))

    def test_migration_preserves_paid_evidence_and_retires_incomplete_old_approvals(self):
        conn=sqlite3.connect(':memory:');self.addCleanup(conn.close);conn.row_factory=sqlite3.Row
        conn.execute('CREATE TABLE ai_assistant_turns(id TEXT,graphics_proposals TEXT,review_result TEXT,state TEXT,context TEXT,facts TEXT,error_code TEXT,lease_owner TEXT,lease_until REAL)')
        conn.execute('CREATE TABLE ai_assistant_exchanges(response TEXT)');conn.execute('INSERT INTO ai_assistant_exchanges VALUES (?)',('EXACT MODEL RESPONSE',))
        conn.execute('CREATE TABLE ai_assistant_token_reservations(charged_tokens INTEGER)');conn.execute('INSERT INTO ai_assistant_token_reservations VALUES (1234)')
        proposal=dict(graphic_id=GID,locale='pl',expected_revision=0,expected_graphic_revision=1,expected_source_version_id=VID,target_text='Menu',rationale='Historical wording')
        conn.execute('INSERT INTO ai_assistant_turns VALUES (?,?,?,?,?,?,?,?,?)',('old',json.dumps([proposal]),None,'running','{}',json.dumps(dict(graphic_details=dict(graphic=dict(id=GID)))),None,'lease',200))
        prior=dict(graphics_changes=dict(proposal_indexes=[0],graphics=[dict(graphic_id=GID,locale='pl',revision=1,target_text='Menu')]))
        conn.execute('INSERT INTO ai_assistant_turns VALUES (?,?,?,?,?,?,?,?,?)',('applied',json.dumps([proposal]),json.dumps(prior),'completed','{}','{}',None,None,None))
        assistant_graphics_actions(conn,None)
        rows={row['id']:dict(row) for row in conn.execute('SELECT * FROM ai_assistant_turns')}
        self.assertNotIn('graphics_proposals',rows['old'])
        self.assertEqual(rows['old']['state'],'cancelled');self.assertIsNone(rows['old']['lease_owner'])
        action=json.loads(rows['old']['graphics_actions'])[0]
        self.assertEqual(action['name'],'update_graphic_text');self.assertEqual(action['arguments']['target_text'],'Menu')
        review=json.loads(rows['old']['review_result'])['graphics_actions']
        self.assertEqual(review['retired_indexes'],[0]);self.assertEqual(review['retired_reason'],'evidence_unavailable')
        self.assertNotIn('_snapshot',rows['old']['facts'])
        applied=json.loads(rows['applied']['review_result'])['graphics_actions']
        self.assertEqual(applied['results'][0]['action_index'],0);self.assertEqual(applied['retired_indexes'],[])
        self.assertEqual(conn.execute('SELECT response FROM ai_assistant_exchanges').fetchone()[0],'EXACT MODEL RESPONSE')
        self.assertEqual(conn.execute('SELECT charged_tokens FROM ai_assistant_token_reservations').fetchone()[0],1234)
