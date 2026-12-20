"""Native v1 discovery/navigation/SSE on synthetic projects and loopback HTTP."""
from io import BytesIO
import json
from email.message import Message
from pathlib import Path
import queue
import sqlite3
import threading
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from jsonschema import Draft202012Validator
from werkzeug.serving import make_server
import requests
import test_plugin_app as fixture
from scriptneko.desktop.transport import NativeTransport
from scriptneko.desktop.controller import OverlayController
from scriptneko.services.edits import Actor


class NativeReadsTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = 'local'
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.client.put(fixture.project_member_url(self.client, 'Fixture', 2))
        self.token = fixture.application.device_credentials.issue(2, fixture.project_id('Fixture'), 'native')
        self.headers = {'Authorization':'Bearer ' + self.token, 'X-ScriptNeko-Device-API':'2'}
        self.state_url = fixture.native_read_url('Fixture')
        self.events_url = fixture.native_read_url('Fixture', 'events')
        self.handshake_url = fixture.native_read_url('Fixture', 'handshake')

    def seed(self):
        self.runtime.editing.import_units(Actor(1), *fixture.document('Fixture', 'a.json'), [
            {'unit_id':str(i), 'source_text':text, 'speaker':'Speaker', 'order':i}
            for i, text in enumerate(['First', 'Second', 'Empty', 'Same'])])
        rows = self.runtime.editing.entries(fixture.project_id('Fixture'))
        with fixture.data().connection() as conn:
            for row, target in zip(rows, ['日本語', 'Second translation', '', 'Same']):
                conn.execute('UPDATE translator_editor_entries SET target_text=? WHERE id=?', (target, row['id']))
        return rows

    def test_navigation_matches_hook_order_live_fallback_clamping_and_empty(self):
        empty = self.client.get(self.state_url, headers=self.headers).json
        self.assertEqual(empty, dict(success=True, entry=None, index=-1, live_index=-1, total=0,
                                    spelling=self.runtime.spelling_settings.native_snapshot(2)))
        rows = self.seed()
        self.runtime.hook_lookup.invalidate(fixture.project_id('Fixture'))
        self.runtime.hook_lookup.translate(fixture.project_id('Fixture'), 'Second')
        for query, expected in [('',1), ('?index=garbage',1), ('?index=-90',0), ('?index=900',1)]:
            response = self.client.get(self.state_url + query, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.json)
            data = response.json
            self.assertEqual((data['index'], data['live_index'], data['total']), (expected,1,2))
            self.assertEqual(data['entry']['id'], rows[expected]['id'])
            self.assertEqual(data['entry']['speaker'], 'Speaker')
            self.assertEqual(data['entry']['target_locale'], 'pl')
            self.assertEqual(data['entry']['document_id'], rows[expected]['document_id'])
        with patch.object(self.runtime.native_reads, 'snapshot', return_value=((999999,), -1)):
            self.assertEqual(self.client.get(self.state_url, headers=self.headers).status_code,404)

    def test_boundaries_ignore_cookie_reject_scope_queries_and_removed_routes(self):
        for url in (self.handshake_url, self.state_url, self.events_url):
            self.assertEqual(self.client.get(url, headers={'X-ScriptNeko-Device-API':'2'}).status_code,401)
            self.assertEqual(self.client.get(url, headers={'Authorization':'Bearer '+self.token}).status_code,400)
            self.assertEqual(self.client.get(url, headers=self.headers|{'X-Forwarded-For':'127.0.0.1'}).status_code,403)
            hook = fixture.application.device_credentials.issue(2, fixture.project_id('Fixture'), 'hook')
            self.assertEqual(self.client.get(url, headers=self.headers|{'Authorization':'Bearer '+hook}).status_code,401)
        with self.client.session_transaction() as session: session['auth_stamp']='expired-browser-session'
        self.assertEqual(self.client.get(self.handshake_url, headers=self.headers).json['actor_id'],2)
        self.assertEqual(self.client.get(self.state_url.replace(self.state_url.split('/')[5], uuid4().hex), headers=self.headers).status_code,401)
        for url in (self.handshake_url+'?folder=Other', self.state_url+'?index=0&index=1', self.events_url+'?index=0'):
            self.assertEqual(self.client.get(url, headers=self.headers).status_code,400)
        fixture.authenticate(self.client)
        for endpoint in ('state','events','handshake'):
            self.assertEqual(self.client.get('/editor/Fixture/api/native_overlay/'+endpoint, headers=self.headers).status_code,404)
        self.app.config['SCRIPTNEKO_PROFILE']='team'
        self.assertEqual(self.client.get(self.state_url, headers=self.headers).status_code,403)

    def test_stream_rechecks_grant_before_first_event_and_heartbeat(self):
        response = self.client.get(self.events_url, headers=self.headers, buffered=False)
        try:
            chunks = iter(response.response)
            self.assertEqual(next(chunks), b'retry: 1500\n\n')
            fixture.data().revoke(2,'Fixture')
            self.assertEqual(list(chunks), [])
        finally: response.close()
        fixture.data().grant(2,'Fixture',1)
        response = self.client.get(self.events_url, headers=self.headers, buffered=False)
        try:
            chunks=iter(response.response);next(chunks)
            self.assertEqual(next(chunks),b'data: 0\n\n')
            with patch.object(self.runtime.native_events,'wait',return_value=(False,0)):
                self.assertEqual(next(chunks),b': keepalive\n\n')
                fixture.application.device_credentials.revoke(2,fixture.project_id('Fixture'))
                self.assertEqual(list(chunks),[])
        finally: response.close()

    def test_stream_db_failure_and_runtime_shutdown_end_without_payload(self):
        for stopping in (False,True):
            response=self.client.get(self.events_url,headers=self.headers,buffered=False)
            try:
                chunks=iter(response.response);next(chunks);next(chunks)
                with patch.object(self.runtime.native_events,'wait',return_value=(True,1)):
                    if stopping:
                        self.runtime.closing.set()
                        self.assertEqual(list(chunks),[])
                    else:
                        with patch.object(self.runtime.device_credentials,'validate',side_effect=sqlite3.OperationalError('private-detail')):
                            self.assertEqual(list(chunks),[])
            finally:
                response.close();self.runtime.closing.clear()

    def test_real_http_stream_revocation_reconnect_and_native_client_callbacks(self):
        server=make_server('127.0.0.1',0,self.app,threaded=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        transport=NativeTransport(base,fixture.project_id('Fixture'),self.token)
        signals=queue.Queue()
        response=None
        def changed():
            self.runtime.native_events.changed(fixture.project_id('Fixture'))
        try:
            transport.handshake()
            transport.listen(lambda:signals.put('open'), lambda:signals.put('data'), lambda:signals.put('close'))
            self.assertEqual(signals.get(timeout=3),'open')
            self.assertEqual(signals.get(timeout=3),'data')
            changed();self.assertEqual(signals.get(timeout=3),'data')
            fixture.application.device_credentials.revoke(2,fixture.project_id('Fixture'));changed()
            self.assertEqual(signals.get(timeout=3),'close')
            transport.thread.join(3);self.assertFalse(transport.thread.is_alive())
            transport.listen(lambda:signals.put('open'), lambda:signals.put('data'), lambda:signals.put('close'))
            self.assertEqual(signals.get(timeout=3),'close')
            transport.thread.join(3)
            # New credential plus changed state while disconnected; no event replay
            # is necessary because every new stream starts with invalidation.
            token=fixture.application.device_credentials.issue(2,fixture.project_id('Fixture'),'native')
            changed()
            response=requests.get(base+self.events_url,headers=self.headers|{'Authorization':'Bearer '+token},stream=True,timeout=3)
            self.assertEqual(response.status_code,200)
            lines=response.iter_lines(chunk_size=1)
            self.assertEqual(next(lines),b'retry: 1500');self.assertEqual(next(lines),b'')
            self.assertEqual(next(lines),b'data: 3');self.assertEqual(next(lines),b'')
            self.runtime.closing.set()
            self.runtime.native_events.wake()
            self.assertEqual(list(lines),[])
        finally:
            transport.close()
            if response is not None:response.close()
            self.runtime.closing.set()
            self.runtime.native_events.wake()
            server.shutdown();server.server_close();thread.join(3)
            self.runtime.closing.clear()

    def test_openapi_examples_match_live_handshake_and_state(self):
        self.seed()
        contract=json.loads((Path(__file__).resolve().parents[1]/'schemas/native-reads.openapi.json').read_text(encoding='utf-8'))
        for name,url in [('Handshake',self.handshake_url),('State',self.state_url)]:
            schema={'$ref':'#/components/schemas/'+name,'components':contract['components']}
            Draft202012Validator(schema).validate(self.client.get(url,headers=self.headers).json)


class NativeReadClientTests(unittest.TestCase):
    def test_slow_healthy_state_response_is_not_treated_as_a_disconnect(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import time

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                time.sleep(2.2)
                raw = json.dumps(dict(success=True, entry=None, index=-1, live_index=-1, total=0,
                                      spelling=dict(enabled=False, language='', revision='0'*64,
                                                    dictionaries_generation=0))).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        transport = NativeTransport(f'http://127.0.0.1:{server.server_port}', 'b'*32, 'synthetic')
        transport.identity = {'project_id': 'b'*32}
        try:
            self.assertTrue(transport.request('/state')['success'])
        finally:
            transport.close()
            server.shutdown()
            server.server_close()
            thread.join(3)

    def test_state_requires_handshake_and_rejects_malformed_navigation_and_identity(self):
        transport=NativeTransport('http://127.0.0.1:1','b' * 32,'synthetic')
        with self.assertRaises(ValueError):transport.request('/state')
        transport.identity={'project_id':uuid4().hex}
        valid=dict(success=True,entry=None,index=-1,live_index=-1,total=0,
                   spelling=dict(enabled=False, language='', revision='0'*64, dictionaries_generation=0))
        transport._request=Mock(return_value=valid)
        self.assertEqual(transport.request('/state'),valid)
        for changed in ({'total':True},{'entry':[]},{'index':0},{'live_index':'0'}):
            transport._request.return_value=valid|changed
            with self.assertRaises(ValueError):transport.request('/state')
        for path in ('/state?index=0&folder=Other','/handshake','/events'):
            with self.assertRaises(ValueError):transport.request(path)
        transport._request.return_value={'success':True,'api_version':1,'actor_id':1}
        with self.assertRaises(ValueError):transport.handshake()
        self.assertIsNone(transport.identity)

    def test_invalid_sse_status_content_type_or_payload_disconnects(self):
        for status,content_type,payload,opened in [(302,'text/event-stream',b'',False),
                (200,'text/html',b'data: 1\n',False), (200,'text/event-stream',b'data: private-text\n',True)]:
            transport=NativeTransport('http://127.0.0.1:1','b' * 32,'synthetic')
            transport.identity={'project_id':uuid4().hex}
            response=BytesIO(payload);response.status=status;response.headers=Message()
            response.headers['Content-Type']=content_type
            transport.opener=Mock(open=Mock(return_value=response))
            callbacks=[Mock(),Mock(),Mock()]
            transport.listen(*callbacks);transport.thread.join(3)
            self.assertFalse(transport.thread.is_alive())
            self.assertEqual(callbacks[0].called,opened)
            callbacks[1].assert_not_called();callbacks[2].assert_called_once()
            transport.close()

    def test_controller_disconnect_schedules_fallback_and_only_one_reconnect(self):
        scheduler=Mock();scheduler.after.side_effect=['poll1','reconnect','poll2']
        controller=OverlayController(Mock(),Mock(),Mock(),scheduler)
        controller.connected=True
        controller.disconnected();controller.disconnected()
        self.assertFalse(controller.connected)
        delays=[call.args[0] for call in scheduler.after.call_args_list]
        self.assertEqual(delays,[800,1500,800])
        controller.close()
        self.assertIsNone(controller.reconnect_timer)
