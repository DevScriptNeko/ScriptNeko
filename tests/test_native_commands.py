"""Durable native commands across migration, lost ACK and reordered state."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
from uuid import uuid4
from scriptneko.desktop.controller import OverlayController
from scriptneko.desktop.drafts import DraftStore
from scriptneko.desktop.transport import NativeTransport
import test_plugin_app as fixture
from scriptneko.services.edits import Actor


class CommandTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.path=Path(temporary.name)/'drafts.json'
        self.entry={'id':1,'project_id':uuid4().hex,'document_id':uuid4().hex,'revision':0,'target_text':'Old'}
        self.drafts=DraftStore(self.path)

    def controller(self):
        view=Mock();view.text.return_value='Local'
        controller=OverlayController(view,Mock(),self.drafts,Mock())
        controller.entry=dict(self.entry);controller.text_modified()
        return controller

    def test_old_pending_command_adopts_only_loaded_ids_and_preserves_exact_intent(self):
        old={'id':1,'content':'Sent before update','expected_revision':0,'operation_id':uuid4().hex}
        self.drafts.records={'1':{'content':'Newer draft','revision':0,'request':dict(old)}}
        self.drafts.persist()
        restored=DraftStore(self.path)
        command=restored.begin(self.entry,'Newer draft')
        self.assertEqual({key:command[key] for key in old},old)
        self.assertEqual(command['document_id'],self.entry['document_id'])
        self.assertEqual(DraftStore(self.path).begin(self.entry,'Still newer'),command)
        with self.assertRaises(ValueError):restored.begin(self.entry|{'document_id':uuid4().hex},'Do not lose me')
        self.assertEqual(restored.get(1)['content'],'Do not lose me')

    def test_remote_before_uncertain_ack_does_not_block_retry_or_erase_later_typing(self):
        controller=self.controller();command=self.drafts.begin(self.entry,'Local')
        controller.view.text.return_value='Later local';controller.text_modified()
        controller.show_entry(self.entry|{'revision':1,'target_text':'Local'})
        controller.save_finished(1,'Local',{'success':False,'uncertain':True})
        completed=threading.Event()
        def save(payload):
            self.assertEqual(payload,command);completed.set()
            return {'success':True,'entries':[self.entry|{'revision':1,'target_text':'Local'}]}
        controller.transport.save=Mock(side_effect=save)
        controller.save_now();self.assertTrue(completed.wait(3))
        # Receive the worker callback without sleeping or running any Tk loop.
        controller.queue.get(timeout=3)()
        self.assertEqual(self.drafts.get(1)['content'],'Later local')
        self.assertEqual(self.drafts.get(1)['revision'],1)
        self.assertNotIn('remote',self.drafts.get(1));self.assertNotIn('request',self.drafts.get(1))
        controller.view.conflict.assert_not_called()

    def test_late_receipt_cannot_regress_newer_server_or_clear_conflicting_draft(self):
        controller=self.controller();self.drafts.begin(self.entry,'Local')
        controller.show_entry(self.entry|{'revision':3,'target_text':'Newest remote'})
        controller.save_finished(1,'Local',{'success':True,'entries':[self.entry|{'revision':1,'target_text':'Local'}]})
        self.assertEqual(controller.entry['revision'],3)
        self.assertEqual(self.drafts.get(1)['remote']['revision'],3)
        self.assertEqual(self.drafts.get(1)['content'],'Local')
        self.assertTrue(controller.dirty)

    def test_definitive_conflict_clears_attempt_but_uncertain_and_operation_collision_keep_it(self):
        command=self.drafts.begin(self.entry,'Local')
        self.drafts.finish(1,'Local',{'success':False,'uncertain':True,'code':'conflict'})
        self.assertEqual(self.drafts.get(1)['request'],command)
        self.drafts.finish(1,'Local',{'success':False,'code':'operation_conflict'})
        self.assertEqual(self.drafts.get(1)['request'],command)
        self.drafts.finish(1,'Local',{'success':False,'code':'conflict','current':self.entry|{'revision':2}})
        self.assertNotIn('request',self.drafts.get(1))
        self.assertEqual(self.drafts.get(1)['content'],'Local')

    def test_explicit_legacy_recovery_cannot_send_a_foreign_pending_request(self):
        controller=self.controller();self.drafts.begin(self.entry,'Local')
        self.drafts.get(1)['unverified']=True
        self.drafts.get(1)['remote']=self.entry|{'revision':2}
        controller.view.conflict.return_value=None
        controller.save_now();controller.transport.save.assert_not_called()
        controller.view.conflict.assert_called_once()
        with self.assertRaises(ValueError):self.drafts.begin(self.entry,'Local')

    def test_transport_rejects_malformed_receipts_and_foreign_conflicts(self):
        command=self.drafts.begin(self.entry,'Local')
        transport=NativeTransport('http://127.0.0.1:1','b' * 32,'synthetic')
        transport.identity={'project_id':self.entry['project_id']}
        valid={'success':True,'operation_id':command['operation_id'],'entries':[self.entry|{'revision':1,'target_text':'Local'}]}
        invalid=[valid|{'success':'yes'},valid|{'operation_id':'wrong'},valid|{'entries':[]},valid|{'entries':[self.entry|{'revision':True,'target_text':'Local'}]},
                 valid|{'entries':[self.entry|{'revision':1,'target_text':'Wrong'}]},
                 {'success':False,'code':'conflict','current':self.entry|{'id':2}},
                 {'success':False,'code':'locked','current':self.entry|{'document_id':uuid4().hex}}]
        for result in invalid:
            response=BytesIO(json.dumps(result).encode());response.status=200
            transport.opener=Mock(open=Mock(return_value=response))
            with self.assertRaises(ValueError):transport.save(command)
        response=BytesIO(json.dumps(valid).encode());response.status=200
        transport.opener=Mock(open=Mock(return_value=response))
        self.assertEqual(transport.save(command),valid)
        request=transport.opener.open.call_args.args[0]
        self.assertEqual(request.method,'PATCH');self.assertIn('/api/v1/local-device/projects/',request.full_url)
        self.assertNotIn('synthetic',request.full_url)
        self.assertEqual(json.loads(request.data),{'target_text':'Local','expected_revision':0,'operation_id':command['operation_id']})
        response=BytesIO(json.dumps(valid).encode());response.status=302
        transport.opener=Mock(open=Mock(return_value=response))
        self.assertFalse(transport.save(command)['success'])
        with self.assertRaises(ValueError):transport.request('/save')


class RealNativeCommandTests(fixture.AppTestCase):
    def test_real_transport_lost_ack_reload_canonical_retry_and_later_draft(self):
        from werkzeug.serving import make_server
        runtime=fixture.application._get_current_object()
        runtime.editing.import_units(Actor(1),*fixture.document('Fixture', 'a.json'),[{'unit_id':'one','source_text':'Hello','order':0}])
        with fixture.data().connection() as connection:
            connection.execute("UPDATE translator_editor_entries SET target_text='Seed translation' WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)",
                               (fixture.project_id('Fixture'),))
        token=fixture.application.device_credentials.issue(1,fixture.project_id('Fixture'),'native')
        server=make_server('127.0.0.1',0,runtime.app,threaded=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            transport=NativeTransport(f'http://127.0.0.1:{server.server_port}',fixture.project_id('Fixture'),token)
            transport.handshake();entry=transport.request('/state')['entry']
            with tempfile.TemporaryDirectory() as directory:
                path=Path(directory)/'drafts.json';drafts=DraftStore(path)
                command=drafts.begin(entry,'First committed')
                opener=transport.opener;seen=[]
                def lose_ack(request,**kwargs):
                    seen.append((request.full_url,request.data,request.method))
                    with opener.open(request,**kwargs) as response:
                        self.assertTrue(json.loads(response.read())['success'])
                    raise OSError('synthetic lost ACK')
                transport.opener=Mock(open=lose_ack)
                with self.assertRaises(OSError):transport.save(command)
                drafts.edit(entry,'Typed later')
                recovered=DraftStore(path)
                transport.opener=opener
                fresh=transport.request('/state')['entry'];self.assertEqual(fresh['revision'],1)
                retry=recovered.begin(fresh,'Typed later');self.assertEqual(retry,command)
                receipt=transport.save(retry);self.assertEqual(receipt['entries'][0]['revision'],1)
                recovered.finish(entry['id'],retry['content'],receipt)
                self.assertEqual(recovered.get(entry['id'])['content'],'Typed later')
                next_command=recovered.begin(fresh,'Typed later')
                self.assertNotEqual(next_command['operation_id'],command['operation_id'])
                self.assertEqual(next_command['expected_revision'],1)
                receipt=transport.save(next_command);self.assertEqual(receipt['entries'][0]['revision'],2)
                self.assertEqual(transport.request('/state')['entry']['target_text'],'Typed later')
                self.assertEqual(json.loads(seen[0][1])['target_text'],'First committed')
                with runtime.edit_work() as work:self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0],2)
        finally:
            server.shutdown();server.server_close();thread.join(3)
