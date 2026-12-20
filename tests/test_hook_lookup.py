"""Hook v1 boundary, generated Luna client and native/edit integration."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import threading
import unittest
import urllib.error
from unittest.mock import Mock, patch
from uuid import uuid4

from jsonschema import Draft202012Validator
from werkzeug.serving import make_server
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.hook_lookup import HookLookup
from scriptneko.sdk.local_device import LocalDeviceClient, luna_source
from test_hook_matching import pair


class HookLookupTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.client.put(fixture.project_member_url(self.client, 'Fixture', 2))
        self.token = self.runtime.device_credentials.issue(2, fixture.project_id('Fixture'), 'hook')
        self.headers = {'Authorization':'Bearer '+self.token, 'X-ScriptNeko-Device-API':'2'}
        self.handshake = '/api/v1/local-device/projects/' + fixture.project_id() + '/hook/handshake'
        self.url = fixture.hook_translate_url()

    def seed(self):
        for key in ('z.json', 'a.json'):
            self.runtime.editing.import_units(Actor(1), *fixture.document('Fixture', key), [
                dict(unit_id=str(i),source_text=text,order=i)
                for i,text in enumerate(('Hello world', 'Same', '', 'Empty', 'Final line'))])
        with fixture.data().connection() as conn:
            for source, target in [('Hello world','Witaj świecie'), ('Same','Same'), ('','Missing'), ('Final line','Koniec')]:
                conn.execute('UPDATE translator_editor_entries SET target_text=? WHERE document_id IN (SELECT id FROM documents WHERE project_id=?) AND source_text=?',
                             (target,fixture.project_id('Fixture'),source))
        self.runtime.hook_lookup.invalidate(fixture.project_id('Fixture'))

    def test_cookie_is_not_authority_scope_version_loopback_and_current_acl(self):
        for url, method, kwargs in [(self.handshake,self.client.get,{}),(self.url,self.client.post,{'json':{'text':'Hello'}})]:
            self.assertEqual(method(url,headers={'X-ScriptNeko-Device-API':'2'},**kwargs).status_code,401)
            self.assertEqual(method(url,headers={'Authorization':'Bearer '+self.token},**kwargs).status_code,400)
            for version in ('','1'):
                self.assertEqual(method(url,headers=self.headers|{'X-ScriptNeko-Device-API':version},**kwargs).status_code,400)
            native=self.runtime.device_credentials.issue(2,fixture.project_id('Fixture'),'native')
            self.assertEqual(method(url,headers=self.headers|{'Authorization':'Bearer '+native},**kwargs).status_code,401)
            for header in ('Forwarded','X-Forwarded-For','CF-Connecting-IP'):
                self.assertEqual(method(url,headers=self.headers|{header:'127.0.0.1'},**kwargs).status_code,403)
            self.assertEqual(method(url,headers=self.headers,environ_overrides={'REMOTE_ADDR':'192.0.2.1'},**kwargs).status_code,403)
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.client.post(self.url,headers=self.headers,json={'text':''}).status_code,401)
        fixture.data().grant(2,'Fixture',1)
        with self.client.session_transaction() as session:session['auth_stamp']='expired'
        self.assertEqual(self.client.get(self.handshake,headers=self.headers).status_code,200)
        self.app.config['SCRIPTNEKO_PROFILE']='team'
        self.assertEqual(self.client.post(self.url,headers=self.headers,json={'text':''}).status_code,403)

    def test_strict_payload_queries_limits_and_removed_old_endpoints(self):
        for body in (None,[],{}, {'text':False},{'text':5},{'text':'x'*10001},{'text':'hello','folder':'Other'}):
            self.assertEqual(self.client.post(self.url,headers=self.headers,json=body).status_code,400)
        for suffix in ('?text=secret','?folder=Fixture','?text=a&text=b'):
            self.assertEqual(self.client.post(self.url+suffix,headers=self.headers,json={'text':''}).status_code,400)
        self.assertEqual(self.client.get(self.handshake+'?folder=Other',headers=self.headers).status_code,400)
        for method in (self.client.get,self.client.post):
            self.assertEqual(method('/editor/Fixture/api/hook_translate',headers=self.headers).status_code,404)
        self.assertEqual(self.client.get(self.url,headers=self.headers).status_code,405)
        for text in ('',' \n','x'*10000):
            response=self.client.post(self.url,headers=self.headers,json={'text':text})
            self.assertEqual(response.status_code,200,response.json)
            self.assertEqual(response.json,dict(success=True,result=text,match='none'))
            self.assertEqual(response.headers['Cache-Control'],'no-store')

    def test_canonical_order_filter_cursor_edit_invalidation_and_failure(self):
        self.seed()
        result=self.client.post(self.url,headers=self.headers,json={'text':'Hello world'}).json
        self.assertEqual(result['result'],'Witaj świecie')
        ids,live=self.runtime.hook_lookup.snapshot(fixture.project_id('Fixture'))
        with self.runtime.edit_work() as work:
            entries=[work.edits.entry(identity) for identity in ids]
        self.assertEqual([(row['file_key'],row['source_text']) for row in entries],
                         [('a.json','Hello world'),('a.json','Final line'),('z.json','Hello world'),('z.json','Final line')])
        self.assertEqual(live,0)
        version=self.runtime.native_events.version(fixture.project_id('Fixture'))
        self.runtime.hook_lookup.translate(fixture.project_id('Fixture'),'Hello world')
        self.assertEqual(self.runtime.native_events.version(fixture.project_id('Fixture')),version)
        first=entries[0]
        edited=self.client.patch(fixture.entry_edit_url('Fixture',first['id']),json={
            'changes':{'target_text':'Nowe tłumaczenie'},'expected_revision':first['revision'],'operation_id':'hook-edit-'+uuid4().hex})
        self.assertEqual(edited.status_code,200,edited.json)
        self.assertGreater(self.runtime.native_events.version(fixture.project_id('Fixture')),version)
        self.assertEqual(self.runtime.hook_lookup.snapshot(fixture.project_id('Fixture'))[1],-1)
        self.assertEqual(self.client.post(self.url,headers=self.headers,json={'text':'Hello world'}).json['result'],'Nowe tłumaczenie')
        self.runtime.hook_lookup.invalidate(fixture.project_id('Fixture'))
        with patch.object(self.runtime.hook_lookup,'load_pairs',side_effect=sqlite3.OperationalError('PRIVATE DATABASE')):
            response=self.client.post(self.url,headers=self.headers,json={'text':'Hello'})
        self.assertEqual(response.status_code,503)
        self.assertNotIn('PRIVATE',response.get_data(as_text=True))

    def test_native_navigation_uses_the_same_filtered_order_without_building_hook_index(self):
        self.seed()
        lookup = self.runtime.hook_lookup
        project = fixture.project_id('Fixture')
        expected = tuple(pair['id'] for pair in lookup.load_pairs(project))
        self.assertEqual(lookup.load_ids(project), expected)
        with patch('scriptneko.services.hook_lookup.HookIndex', side_effect=AssertionError('unexpected fuzzy index')):
            self.assertEqual(lookup.snapshot(project), (expected, -1))
            self.assertEqual(lookup.snapshot(project), (expected, -1))
            lookup.invalidate(project)
            self.assertEqual(lookup.snapshot(project), (expected, -1))
        lookup.translate(project, 'Hello world')
        self.assertEqual(lookup.snapshot(project), (expected, 0))

    def test_live_contract_and_real_http_public_and_embedded_clients(self):
        self.seed()
        contract=json.loads((Path(__file__).resolve().parents[1]/'schemas/hook-lookup.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator.check_schema({'components':contract['components']})
        for name,data in [('Handshake',self.client.get(self.handshake,headers=self.headers).json),
                          ('Translation',self.client.post(self.url,headers=self.headers,json={'text':'Hello world'}).json),
                          ('Translation',self.client.post(self.url,headers=self.headers,json={'text':''}).json)]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':contract['components']}).validate(data)
        server=make_server('127.0.0.1',0,self.app,threaded=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            public=LocalDeviceClient(base,fixture.project_id('Fixture'),self.token)
            namespace={};exec(compile(luna_source(base,fixture.project_id('Fixture'),self.token),'selfbuild.py','exec'),namespace)
            for client in (public,namespace['_CLIENT']):
                self.assertEqual(client.translate('Hello world'),'Witaj świecie')
                self.assertEqual(client.translate('Final line'),'Koniec')
                self.assertEqual(client.project_id,self.url.split('/')[5])
            self.runtime.device_credentials.revoke(2,fixture.project_id('Fixture'))
            self.assertEqual(public.translate('Hello world'),'Hello world')
            self.assertFalse(public.connected)
        finally:
            server.shutdown();server.server_close();thread.join(3)


class HookConcurrencyTests(unittest.TestCase):
    def test_navigation_cache_is_invalidated_and_can_be_replaced_by_a_hook_index(self):
        loader = Mock(return_value=[pair('Hello', 'Cześć')])
        ids = Mock(side_effect=[(1,), (2,)])
        lookup = HookLookup(loader, Mock(), load_ids=ids)
        self.assertEqual(lookup.snapshot('project'), ((1,), -1))
        self.assertEqual(lookup.snapshot('project'), ((1,), -1))
        loader.assert_not_called()
        ids.assert_called_once_with('project')
        lookup.invalidate('project')
        self.assertEqual(lookup.snapshot('project'), ((2,), -1))
        lookup.translate('project', 'Hello')
        self.assertEqual(lookup.snapshot('project'), ((1,), 0))

    def test_parallel_requests_share_one_cache_invalidation_resets_history(self):
        loader=Mock(return_value=[pair('Hello','Cześć')]);changed=Mock()
        lookup=HookLookup(loader,changed)
        with ThreadPoolExecutor(max_workers=8) as executor:
            results=list(executor.map(lambda _:lookup.translate('a' * 32,'Hello'),range(24)))
        self.assertTrue(all(result['result']=='Cześć' for result in results))
        loader.assert_called_once();changed.assert_called_once()
        lookup.invalidate('a' * 32)
        self.assertEqual(lookup.snapshot('a' * 32),((1,),-1))
        self.assertEqual(loader.call_count,2)
        for value in (None,False,'x'*10001):
            with self.assertRaises(EditError):lookup.translate('a' * 32,value)

    def test_failed_load_is_not_cached_and_history_is_bounded(self):
        loader=Mock(side_effect=[OSError('synthetic'),[pair('Hello','Cześć')]])
        lookup=HookLookup(loader,Mock())
        with self.assertRaises(OSError):lookup.translate('a' * 32,'Hello')
        for _ in range(9):lookup.translate('a' * 32,'Hello')
        self.assertEqual(loader.call_count,2)
        self.assertEqual(len(lookup._states['a' * 32]['history']),6)


class HookClientTests(unittest.TestCase):
    def test_invalid_discovery_does_not_send_dialogue_and_retries_next_call(self):
        valid=dict(success=True,api_version=2,actor_id=1,server_id=str(uuid4()),project_id='b'*32)
        client=LocalDeviceClient('http://127.0.0.1:1','b' * 32,'synthetic')
        for changes in ({'api_version':True},{'project_id':'../escape'},{'actor_id':True},{'server_id':None},{'project_id':'urn:uuid:'+str(uuid4())}):
            with patch.object(client,'_request',return_value=valid|changes) as request:
                self.assertEqual(client.translate('private source'),'private source')
                request.assert_called_once()
                self.assertFalse(client.connected)
        with patch.object(client,'_request',side_effect=[valid,dict(success=True,result='Target',match='exact',similarity=1)]) as request:
            self.assertEqual(client.translate('private source'),'Target')
            self.assertEqual(request.call_count,2)

    def test_invalid_response_and_http_error_close_stream_and_fall_back(self):
        client=LocalDeviceClient('http://127.0.0.1:1','b' * 32,'synthetic')
        for raw,status in [(b'[]',200),(b'{"success":true}',302),(b'x'*(1024*1024+1),200),(b'\xff',200)]:
            response=BytesIO(raw);response.status=status
            with patch('urllib.request.build_opener',return_value=Mock(open=Mock(return_value=response))):
                self.assertEqual(client.translate('original'),'original')
            self.assertTrue(response.closed)
        stream=BytesIO(b'private')
        error=urllib.error.HTTPError('http://127.0.0.1:1',401,'private',{},stream)
        with patch('urllib.request.build_opener',return_value=Mock(open=Mock(side_effect=error))):
            self.assertEqual(client.translate('original'),'original')
        self.assertTrue(stream.closed)
        for data in ({'result':'Wrong','match':'none'}, {'result':2,'match':'exact','similarity':1},
                     {'result':'Wrong','match':'exact','similarity':True},{'result':'Wrong','match':'fuzzy','similarity':float('nan')}):
            client.connected=True
            with patch.object(client,'_request',return_value=dict(success=True)|data):
                self.assertEqual(client.translate('original'),'original')
