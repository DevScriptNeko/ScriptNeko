"""Native ID commands, current credentials and receipts on isolated local apps."""
import json
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch
from uuid import uuid4
from itsdangerous.timed import TimestampSigner
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, Edit, EditError
from scriptneko.adapters.persistence.edits import EditsRepository


class NativeEditsTests(fixture.AppTestCase):
    def setUp(self):
        # These cases exercise current authority and replay, not token age.
        # The Linux audit observed an original SignatureExpired rejection when
        # a newly signed bearer timestamp was 0.56 seconds ahead of verification.
        # Stabilize this fixture's signer only; real session/revocation clocks
        # and production token-age validation remain unchanged.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.runtime=fixture.application._get_current_object();self.app=self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE']='local'
        self.admin=self.app.test_client();fixture.authenticate(self.admin)
        self.admin.put(fixture.project_member_url(self.admin,'Fixture',2))
        self.runtime.projects.assign(1,fixture.project_id('Fixture'),2,roles=['translator'])
        self.device=self.app.test_client()
        self.runtime.editing.import_units(Actor(1),*fixture.document('Fixture', 'a.json'),[{'unit_id':'one','source_text':'Hello','order':0}])
        self.entry=self.runtime.editing.entries(fixture.project_id('Fixture'))[0]
        self.url=fixture.native_edit_url('Fixture',self.entry['id'])
        self.token=fixture.application.device_credentials.issue(2,fixture.project_id('Fixture'),'native')
        self.headers={'Authorization':'Bearer '+self.token,'X-ScriptNeko-Device-API':'2'}

    def body(self,revision=0,text='New <literal> 日本語'):
        return {'target_text':text,'expected_revision':revision,'operation_id':uuid4().hex}

    def save(self,body,**options):
        return self.device.patch(self.url,json=body,headers=options.pop('headers',self.headers),**options)

    def current(self):
        return self.runtime.editing.entries(fixture.project_id('Fixture'))[0]

    def test_receipt_replays_after_newer_edit_and_keeps_native_author_surface(self):
        events=[];self.runtime.edits.validate=events.append
        body=self.body();saved=self.save(body)
        self.assertEqual(saved.status_code,200,saved.json)
        row=saved.json['entries'][0]
        self.assertEqual((row['revision'],row['last_edited_by'],row['last_edited_ip']),(1,2,'127.0.0.1'))
        self.assertEqual(events[0]['surface'],'native')
        self.assertEqual(self.save(self.body(1,'Later')).status_code,200)
        self.assertEqual(self.save(body).json,saved.json)
        self.assertEqual(self.current()['target_text'],'Later')
        self.assertEqual(self.save(body|{'target_text':'Changed intent'}).json['code'],'operation_conflict')
        self.assertEqual(self.save(self.body()).json['current']['revision'],2)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0],2)

    def test_account_and_project_and_token_revocation_are_checked_before_replay(self):
        body=self.body();self.assertEqual(self.save(body).status_code,200)
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.save(body).status_code,401)
        self.admin.put(fixture.project_member_url(self.admin,'Fixture',2))
        self.runtime.projects.assign(1,fixture.project_id('Fixture'),2,roles=['translator'])
        self.assertEqual(self.save(body).status_code,200)
        fixture.application.device_credentials.revoke(2,fixture.project_id('Fixture'));self.assertEqual(self.save(body).status_code,401)
        token=fixture.application.device_credentials.issue(2,fixture.project_id('Fixture'),'native')
        self.headers['Authorization']='Bearer '+token
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=2');work.commit()
        self.assertEqual(self.save(body).status_code,401)

    def test_cookie_scope_version_forwarding_origin_and_team_never_authorize(self):
        self.assertEqual(self.admin.patch(self.url,json=self.body(),headers={'X-ScriptNeko-Device-API':'2'}).status_code,401)
        fixture.application.projects.create(1, {'folder':'Other', 'name':'Other', 'templates':[]})
        fixture.data().grant(2,'Other',1)
        for folder,scope in [('Other','native'),('Fixture','hook')]:
            token=fixture.application.device_credentials.issue(2,fixture.project_id(folder),scope)
            self.assertEqual(self.save(self.body(),headers=self.headers|{'Authorization':'Bearer '+token}).status_code,401)
        for version in ['', '999']:
            self.assertEqual(self.save(self.body(),headers=self.headers|{'X-ScriptNeko-Device-API':version}).status_code,400)
        for extra in [{'X-Forwarded-For':'127.0.0.1'},{'Forwarded':'for=127.0.0.1'},{'Origin':'https://other.invalid'},{'Sec-Fetch-Site':'cross-site'}]:
            self.assertEqual(self.save(self.body(),headers=self.headers|extra).status_code,403)
        self.assertEqual(self.save(self.body(),environ_overrides={'REMOTE_ADDR':'192.0.2.4'}).status_code,403)
        self.app.config['SCRIPTNEKO_PROFILE']='team'
        self.assertEqual(self.save(self.body()).status_code,403)
        self.assertEqual(self.current()['revision'],0)

    def test_stale_browser_cookie_does_not_replace_native_actor(self):
        fixture.authenticate(self.device)
        with self.device.session_transaction() as session:session['auth_stamp']='expired-cookie'
        saved=self.save(self.body())
        self.assertEqual(saved.status_code,200,saved.json)
        self.assertEqual(saved.json['entries'][0]['last_edited_by'],2)

    def test_strict_payload_foreign_ids_lock_and_removed_route(self):
        body=self.body()
        for invalid in [None,[],{},body|{'surface':'editor'},body|{'source_text':'bad'},body|{'id':1},body|{'target_text':False},body|{'target_text':'\ud800'},body|{'expected_revision':True},body|{'operation_id':'short'}]:
            self.assertIn(self.save(invalid).status_code,(400,428))
        self.assertEqual(self.save({'target_text':'x','operation_id':uuid4().hex}).status_code,428)
        self.assertEqual(self.device.patch(self.url+'?id=1',json=body,headers=self.headers).status_code,400)
        wrong=self.url.replace(self.entry['document_id'],uuid4().hex)
        self.assertEqual(self.device.patch(wrong,json=body,headers=self.headers).status_code,404)
        self.assertEqual(self.device.patch(self.url.rsplit('/',1)[0]+'/'+str(2**64),json=body,headers=self.headers).status_code,400)
        self.admin.patch(fixture.entry_edit_url('Fixture',self.entry['id']),json={'changes':{'is_locked':True},'expected_revision':0,'operation_id':uuid4().hex})
        self.assertEqual(self.save(self.body(1)).status_code,423)
        self.assertEqual(self.admin.post('/editor/Fixture/api/native_overlay/save',json={}).status_code,404)

    def test_old_pending_fingerprint_replays_v1_without_duplicate_history(self):
        body=self.body()
        row=self.entry
        receipt=self.runtime.edits.apply(Actor(2),[Edit(row['project_id'],row['document_id'],row['id'],0,{'target_text':body['target_text']})],body['operation_id'],surface='native')
        self.assertEqual(self.save(body).json,receipt)
        with self.runtime.edit_work() as work:self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0],1)

    def test_validator_and_receipt_failure_leave_no_partial_write(self):
        with patch.object(self.runtime.edits,'validate',side_effect=EditError('invalid','veto')):
            self.assertEqual(self.save(self.body()).status_code,400)
        with patch.object(EditsRepository,'record_operation',side_effect=sqlite3.OperationalError('private detail')):
            response=self.save(self.body())
        self.assertEqual(response.status_code,503);self.assertNotIn('private detail',str(response.json))
        self.assertEqual(self.current()['revision'],0)
        with self.runtime.edit_work() as work:
            for table in ('translator_editor_history','edit_operations','edit_outbox'):
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)

    def test_state_and_openapi_have_real_document_identity(self):
        with fixture.data().connection() as connection:
            connection.execute("UPDATE translator_editor_entries SET target_text='Seed translation' WHERE id=?",(self.entry['id'],))
        headers=self.headers
        state=self.device.get(fixture.native_read_url('Fixture'),headers=headers)
        self.assertEqual(state.status_code,200,state.json)
        self.assertEqual(state.json['entry']['document_id'],self.entry['document_id'])
        self.assertEqual(state.json['entry']['project_id'],self.entry['project_id'])
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/native-edits.openapi.json').read_text(encoding='utf-8'))
        def validate(name,data):Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(data)
        body=self.body();validate('Request',body);validate('Receipt',self.save(body).json)
        response=self.save(self.body());self.assertEqual(response.status_code,409);validate('Error',response.json)
