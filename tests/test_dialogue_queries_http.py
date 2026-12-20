"""Project-scoped filter/search contracts against synthetic local/team databases."""
from fixture_data import fixture_project_id
from fixture_data import insert_entry
from io import BytesIO
from uuid import uuid4
from base64 import b64decode
from unittest.mock import patch
from scriptneko.adapters.persistence.dialogue_queries import DialogueQueriesRepository
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.edits import Actor, EditError
import test_plugin_app as fixture

PNG = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGP4/x8AAwAB//wl3FEAAAAASUVORK5CYII=')


class QueryScenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        self.guest = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.assertEqual(self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2)).status_code, 204)
        self.base = '/editor/Fixture/api/'
        fixture.application.projects.create(1, {'folder':'Other','name':'Other'})
        with fixture.data().connection() as conn:
            for identity,folder,key,unit,source,target,order,speaker in [
                (101,'Fixture','a.json','A','Literal 100% <tag>', '',0,'Alice'),
                (102,'Fixture','a.json','B','Literal 100X', 'needle target',1,'Alice'),
                (103,'Fixture','b.json','C','Needle source', 'old',0,'Bob'),
                (104,'Fixture','b.json','D','Literal a_b', '\t\n ',1,'Bob'),
                (105,'Other','b.json','E','Needle source', '',0,'Bob')]:
                insert_entry(conn, folder, key, id=identity, unit_id=unit, source_text=source,
                             target_text=target, unit_order=order, speaker=speaker)
        self.admin.post(fixture.discussion_url('Fixture', 101), json={'text':'one','operation_id':uuid4().hex})
        self.admin.post(fixture.discussion_url('Fixture', 103), json={'text':'two','operation_id':uuid4().hex})
        attachment = self.admin.post(fixture.attachments_url('Fixture', 103), data={
            'file': (BytesIO(PNG), 'ref.png'), 'operation_id': uuid4().hex})
        self.assertEqual(attachment.status_code, 200, attachment.json)
        fixture.patch_entry(self.admin, 'Fixture', {'id':103,'content':'😀😀','expected_revision':0,'operation_id':uuid4().hex})

    def query(self, endpoint, **args):
        if 'file_key' in args:
            file_key = args.pop('file_key')
            args['document_id'] = fixture.dialogue_query_url('Fixture', 'entries', file_key).split('/')[-2]
        response=self.member.get(fixture.dialogue_query_url('Fixture',endpoint), query_string=args)
        self.assertEqual(response.status_code,200,response.json)
        result = response.json
        if 'matches' in result: result['ids'] = [r['id'] for r in result['matches']]
        if 'files' in result: result['file_keys'] = [r['file_key'] for r in result['files']]
        return result

    def test_filter_conjunction_files_identity_and_unicode(self):
        result=self.query('matches', with_comments='1', with_attachments='1')
        self.assertEqual(result['ids'],[103])
        self.assertEqual([(r['id'],r['file_key']) for r in result['matches']],[(103,'b.json')])
        self.assertTrue(result['matches'][0]['document_id'])
        self.assertEqual(self.query('matching-files',with_comments='1',with_attachments='1')['file_keys'],['b.json'])
        self.assertEqual(self.query('matches',file_key='a.json',with_attachments='1')['ids'],[])
        self.assertEqual(self.query('matches',unapproved='1')['ids'],[101,104])
        self.assertEqual(self.query('matches',char_limit='2')['ids'],[102,104])
        self.assertEqual(self.query('matches',edited_by='fixture-admin',with_comments='1')['ids'],[103])
        self.assertEqual(self.query('matching-files',unapproved='1',with_comments='1')['file_keys'],['a.json'])

    def test_search_literal_scope_stable_pages_and_bounds(self):
        self.assertEqual(self.query('search',q='100%')['total'],1)
        self.assertEqual(self.query('search',q='a_b')['total'],1)
        result=self.query('search',q='needle',scope='target',limit='1')
        self.assertEqual([row['id'] for row in result['results']],[102])
        import json, jsonschema
        schema = json.loads((fixture.ROOT / 'schemas/dialogue-queries.openapi.json').read_text(encoding='utf-8'))['components']['schemas']['Entry']
        for row in result['results']:
            jsonschema.validate(row, schema)
            self.assertNotIn('folder', row)
            self.assertNotIn('project_folder', row)
            self.assertEqual(len(row), 17)  # Public entry plus editor display name.
        self.assertEqual(self.query('search',q='needle',scope='source')['total'],1)
        snapshot=self.query('search',q='needle',limit='1')['snapshot']
        pages=[self.query('search',q='needle',limit='1',offset=str(offset),snapshot=snapshot) for offset in range(3)]
        self.assertEqual([p['total'] for p in pages],[2,2,2])
        self.assertEqual([r['id'] for p in pages for r in p['results']],[102,103])
        self.assertEqual(self.query('search',q='Bob',scope='target')['total'],2)
        for params in [{'limit':'bad'},{'limit':'-1'},{'offset':'-1'},{'scope':'password'},{'limit':'0'}]:
            self.assertEqual(self.admin.get(fixture.dialogue_query_url('Fixture','search'),query_string={'q':'needle'}|params).status_code,400)
        for endpoint in ['matches','matching-files']:
            for params in [{'char_limit':'bad'},{'char_limit':'-1'},{'with_comments':'maybe'}]:
                self.assertEqual(self.admin.get(fixture.dialogue_query_url('Fixture',endpoint),query_string=params).status_code,400)

    def test_access_guest_and_revocation(self):
        endpoints=['search?q=needle','matches?with_comments=1','matching-files?unapproved=1']
        self.assertEqual(fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True).status_code, 200)
        for endpoint in endpoints:
            self.assertEqual(self.guest.get(fixture.dialogue_query_url('Fixture',endpoint)).status_code,200)
            self.assertEqual(self.member.get(fixture.dialogue_query_url('Other',endpoint)).status_code,403)
        self.assertEqual(fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=False).status_code, 200)
        fixture.data().revoke(2,'Fixture')
        for endpoint in endpoints:
            self.assertEqual(self.member.get(fixture.dialogue_query_url('Fixture',endpoint)).status_code,403)
            self.assertEqual(self.guest.get(fixture.dialogue_query_url('Fixture',endpoint)).status_code,401)

    def test_document_scope_readonly_and_unsynced_source(self):
        url = fixture.dialogue_query_url('Fixture','entries','a.json')
        before = self.member.get(url).json
        self.assertEqual([r['id'] for r in before['dialogues']],[101,102])
        self.assertTrue(all(r['document_id'] == url.split('/')[-2] for r in before['dialogues']))
        foreign = fixture.dialogue_query_url('Other','entries','b.json').split('/')[-2]
        self.assertEqual(self.admin.get(url.replace(url.split('/')[-2],foreign)).status_code,404)
        runtime = fixture.application._get_current_object()
        project = runtime.projects.get(1, fixture_project_id(runtime, 'Fixture'))['id']
        (runtime.paths.projects/'Fixture/empty.json').write_text('{"entries":[]}',encoding='utf-8')
        resolved = self.admin.post(f'/api/v1/projects/{project}/workflow/resolve',json={'file_key':'empty.json'})
        self.assertEqual(resolved.status_code,200,resolved.json)
        empty = f"/api/v1/projects/{project}/documents/{resolved.json['workflow']['document_id']}/entries"
        with fixture.data().connection() as conn: original='\n'.join(conn.iterdump())
        self.assertEqual(self.member.get(empty).json['dialogues'],[])
        self.assertEqual(self.member.get(url.replace(url.split('/')[-2],'missing')).status_code,404)
        self.query('matches',with_comments='1')
        with fixture.data().connection() as conn: self.assertEqual('\n'.join(conn.iterdump()),original)
        for name in ('dialogues','search','filter_entries','filter_files'):
            self.assertEqual(self.admin.get(self.base+name).status_code,404)

    def test_bounded_pages_and_changes_with_unchanged_count(self):
        with fixture.data().connection() as conn:
            for index in range(1003):
                insert_entry(conn, 'Fixture', 'many.json', unit_id=str(index),
                             source_text='Page fixture', unit_order=index)
        url = fixture.dialogue_query_url('Fixture','entries','many.json')
        result = self.member.get(url).json
        self.assertEqual((len(result['dialogues']),result['total'],result['next_offset']),(500,1003,500))
        rows = result['dialogues'][:]
        for offset in (500,1000):
            page = self.member.get(url,query_string={'offset':offset,'snapshot':result['snapshot']}).json
            rows += page['dialogues']
        self.assertEqual(len({r['id'] for r in rows}),1003)
        self.assertEqual([r['unit_id'] for r in rows],[str(i) for i in range(1003)])
        self.assertIsNone(page['next_offset'])
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_editor_entries SET source_text='Changed fixture' WHERE id=?",(rows[501]['id'],))
        conflict = self.member.get(url,query_string={'offset':500,'snapshot':result['snapshot']})
        self.assertEqual(conflict.status_code,409)
        self.assertNotIn('dialogues',conflict.json)
        self.assertEqual(self.member.get(url).json['total'],1003)

    def test_snapshot_covers_filter_dependencies_and_rollbacks(self):
        url = fixture.dialogue_query_url('Fixture','matches')
        params = {'with_comments':'1','limit':'1'}
        first = self.member.get(url,query_string=params).json
        with fixture.data().connection() as conn:
            conn.execute("DELETE FROM translator_comments WHERE kind='editor' AND entry_id=103")
            conn.rollback()
        page = self.member.get(url,query_string=params | {'offset':'1','snapshot':first['snapshot']})
        self.assertEqual(page.status_code,200)
        self.assertEqual([r['id'] for r in page.json['matches']],[103])
        mutations = [
            "UPDATE translator_comments SET comment_text='changed' WHERE kind='editor'",
            "DELETE FROM translator_editor_attachments WHERE entry_id=103",
            "UPDATE translator_editor_history SET new_text='changed' WHERE entry_id=103",
            "UPDATE translator_users SET username='Renamed fixture' WHERE id=2",
        ]
        for sql in mutations:
            first=self.member.get(url,query_string=params).json
            with fixture.data().connection() as conn: conn.execute(sql)
            response=self.member.get(url,query_string=params | {'offset':'1','snapshot':first['snapshot']})
            self.assertEqual(response.status_code,409,(sql,response.json))

    def test_count_and_page_share_snapshot_during_concurrent_write(self):
        runtime=fixture.application._get_current_object()
        original=DialogueQueriesRepository.page
        def concurrent(repo,*args):
            # ACL and clock already pinned the reader's snapshot. WAL permits
            # the writer to commit before this reader fetches its count/rows.
            with connect(runtime.paths.database) as writer:
                writer.execute("UPDATE translator_editor_entries SET target_text='concurrent' WHERE id=101")
            return original(repo,*args)
        url=fixture.dialogue_query_url('Fixture','matches')
        with patch.object(DialogueQueriesRepository,'page',concurrent):
            response=self.member.get(url,query_string={'unapproved':'1','limit':'1'})
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['total'],2)
        self.assertEqual([r['id'] for r in response.json['matches']],[101])
        self.assertEqual(self.member.get(url,query_string={'unapproved':'1','limit':'1','offset':'1','snapshot':response.json['snapshot']}).status_code,409)

    def test_strict_query_validation_and_snapshot_binding(self):
        search=fixture.dialogue_query_url('Fixture','search')
        for values in [ [('limit','1'),('limit','2')], {'file_key':'a.json'}, {'limit':'501'},
                       {'limit':'1.0'}, {'offset':'1'}, {'offset':'2147483648'},
                       {'q':'x'*4097}, {'q':'a\x00b'}, {'snapshot':''}, {'scope':'source,password'} ]:
            self.assertEqual(self.admin.get(search,query_string=values).status_code,400,values)
        first=self.query('search',q='needle',limit='1')
        for params in ({'q':'100%'},{'q':'needle','scope':'target'}):
            response=self.member.get(search,query_string=params | {'snapshot':first['snapshot'],'offset':'1'})
            self.assertEqual(response.status_code,409)
        runtime=fixture.application._get_current_object()
        project=runtime.projects.get(1, fixture_project_id(runtime, 'Fixture'))['id']
        with self.assertRaises(EditError): runtime.dialogue_queries.read(Actor(1),project,'search',{'q':False})
        with self.assertRaises(EditError): runtime.dialogue_queries.read(Actor(1),project,'entries',{},'\ud800')
        with self.assertRaises(EditError): runtime.dialogue_queries.read(Actor(1),project,'search',{'q':'needle'},fixture.dialogue_query_url('Fixture','entries','a.json').split('/')[-2])
        # Current authority is checked even when a caller holds a valid token.
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.member.get(search,query_string={'q':'needle','offset':'1','snapshot':first['snapshot']}).status_code,403)

    def test_storage_failure_is_sanitized(self):
        import sqlite3
        with patch.object(DialogueQueriesRepository,'page',side_effect=sqlite3.OperationalError('private fixture path')):
            response=self.member.get(fixture.dialogue_query_url('Fixture','search'),query_string={'q':'needle'})
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private fixture path',str(response.json))

    def test_openapi_routes_and_payloads_match_live_adapter(self):
        import json
        import re
        from pathlib import Path
        from jsonschema import Draft202012Validator
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/dialogue-queries.openapi.json').read_text(encoding='utf-8'))
        actual={re.sub(r'<(?:[^:>]+:)?([^>]+)>',r'{\1}',rule.rule):rule.methods for rule in self.app.url_map.iter_rules()}
        for path in schema['paths']: self.assertIn('GET',actual[path])
        for kind,name in [('entries','Entries'),('search','Search'),('matches','Matches'),('matching-files','Files')]:
            result=self.member.get(fixture.dialogue_query_url('Fixture',kind,'a.json'),query_string={'q':'needle'} if kind=='search' else {}).json
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(result)

    def test_password_rotation_and_inactive_accounts_deny_query_pages(self):
        url=fixture.dialogue_query_url('Fixture','search')
        self.assertEqual(fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=True).status_code,200)
        first=self.guest.get(url,query_string={'q':'needle','limit':'1'}).json
        self.assertEqual(fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=True,password='fixture-password').status_code,200)
        self.assertEqual(self.guest.get(url,query_string={'q':'needle','offset':'1','snapshot':first['snapshot']}).status_code,401)
        with fixture.data().connection() as conn:conn.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        self.assertIn(self.member.get(url,query_string={'q':'needle'}).status_code,(401,403))


class LocalQueryTests(QueryScenarios,fixture.AppTestCase):
    profile='local'


class TeamQueryTests(QueryScenarios,fixture.AppTestCase):
    profile='team'
