"""Browser hook index: all entries, bounded consistent pages, current session ACL."""
from fixture_data import fixture_project_id
import json
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
import sqlite3
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from test_dialogue_queries_http import QueryScenarios
from scriptneko.adapters.persistence.dialogue_queries import DialogueQueriesRepository


class BrowserHookScenarios:
    setUp = QueryScenarios.setUp

    def url(self, folder='Fixture'):
        identity=fixture.application.projects.get(1, fixture_project_id(fixture.application, folder))['id']
        return f'/api/v1/projects/{identity}/hook-index'

    def test_all_rows_order_canonical_documents_and_schema(self):
        response=self.member.get(self.url())
        self.assertEqual(response.status_code,200,response.json)
        rows=response.json['entries']
        self.assertEqual([row['id'] for row in rows],[101,102,103,104])
        self.assertEqual(rows[0]['target_text'],'')
        self.assertEqual(rows[1]['target_text'],'needle target')
        self.assertTrue(all(row['document_id'] for row in rows))
        self.assertEqual(set(rows[0]),{'id','document_id','file_key','unit_order','speaker','source_text','target_text'})
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/dialogue-queries.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/HookIndex','components':schema['components']}).validate(response.json)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertEqual(self.member.get('/editor/Fixture/api/hook_index').status_code,404)

    def test_pages_are_atomic_and_edits_or_imports_invalidate_snapshot(self):
        _, document_id = fixture.document('Fixture', 'many.json')
        with fixture.data().connection() as conn:
            conn.executemany('INSERT INTO translator_editor_entries(document_id,unit_id,source_text,unit_order) VALUES (?,?,?,?)',
                [(document_id,str(i),f'Line {i}',i) for i in range(1003)])
        first=self.member.get(self.url()).json
        self.assertEqual((len(first['entries']),first['total']),(500,1007))
        rows=first['entries'][:]
        for offset in (500,1000):
            page=self.member.get(self.url(),query_string={'offset':offset,'snapshot':first['snapshot']}).json
            rows+=page['entries']
        self.assertEqual(len({r['id'] for r in rows}),1007)
        self.assertEqual([r['unit_order'] for r in rows[4:]],list(range(1003)))
        self.assertIsNone(page['next_offset'])
        current=fixture.stored_entry(101)
        fixture.patch_entry(self.admin,'Fixture',{'id':101,'content':'Now translated','expected_revision':current['revision'],'operation_id':uuid4().hex})
        self.assertEqual(self.member.get(self.url(),query_string={'offset':500,'snapshot':first['snapshot']}).status_code,409)
        second=self.member.get(self.url()).json
        from scriptneko.services.edits import Actor
        fixture.application.editing.import_units(Actor(1),*fixture.document('Fixture', 'new.json'),[{'unit_id':'new','source_text':'New','order':0}])
        self.assertEqual(self.member.get(self.url(),query_string={'offset':500,'snapshot':second['snapshot']}).status_code,409)

    def test_guest_password_member_revocation_and_bearer_cannot_replace_session(self):
        self.assertEqual(self.guest.get(self.url()).status_code,401)
        token=fixture.application.device_credentials.issue(2,fixture.project_id('Fixture'),'hook')
        self.assertEqual(self.guest.get(self.url(),headers={'Authorization':'Bearer '+token}).status_code,401)
        self.assertEqual(self.member.get(self.url('Other')).status_code,403)
        fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=True,password='fixture-password')
        self.assertEqual(self.guest.get(self.url()).status_code,401)
        unlock=self.guest.post(fixture.guest_entry_url(),json={'password':'fixture-password'})
        self.assertEqual(unlock.status_code,200,unlock.json)
        first=self.guest.get(self.url(),query_string={'limit':1}).json
        self.assertTrue(first['success'])
        fixture.patch_guest_policy(self.admin,'Fixture',password='replacement-password')
        self.assertEqual(self.guest.get(self.url(),query_string={'offset':1,'snapshot':first['snapshot']}).status_code,401)
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.member.get(self.url()).status_code,403)

    def test_strict_query_and_database_failure(self):
        for query in ('?limit=0','?limit=501','?offset=1','?file_key=a.json','?limit=1&limit=2','?snapshot=bad','?q=needle'):
            self.assertEqual(self.member.get(self.url()+query).status_code,400)
        with patch.object(DialogueQueriesRepository,'page',side_effect=sqlite3.OperationalError('PRIVATE DATABASE')):
            response=self.member.get(self.url())
        self.assertEqual(response.status_code,503)
        self.assertNotIn('PRIVATE',response.get_data(as_text=True))


class LocalBrowserHookTests(BrowserHookScenarios,fixture.AppTestCase):
    profile='local'


class TeamBrowserHookTests(BrowserHookScenarios,fixture.AppTestCase):
    profile='team'
