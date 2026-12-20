"""File assignment and rank policy acceptance with real sessions and SQLite."""
from fixture_data import fixture_project_id
from fixture_data import FixtureData
from uuid import uuid4
import json
import re
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from scriptneko.adapters.persistence.file_workflow import FileWorkflowRepository


class WorkflowScenarios:
    def setUp(self):
        self.app=fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.runtime=fixture.application._get_current_object()
        self.admin=self.app.test_client(); self.member=self.app.test_client(); self.guest=self.app.test_client()
        fixture.authenticate(self.admin); fixture.authenticate(self.member,admin=False)
        self.assertEqual(self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2)).status_code, 204)
        self.runtime.editing.import_units(Actor(1),*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'),[{'unit_id':'first','source_text':'Text','order':0}])
        self.project=self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))['id']
        self.base=f'/api/v1/projects/{self.project}'
        self.runtime.editing.import_units(Actor(1),*FixtureData(self.runtime.paths.database).document('Fixture', "Bob's.json"),[{'unit_id':'b','source_text':'Text','order':0}])

    def assignments(self):
        with fixture.data().connection() as conn:
            return {r['file_key']: {'user_id':r['user_id']} for r in conn.execute("SELECT d.file_key,a.user_id FROM translator_file_assignments a JOIN documents d ON d.id=a.document_id WHERE d.project_id=?", (self.project,))}

    def pipelines(self):
        with fixture.data().connection() as conn:
            return {r['file_key']:r['pipeline_status'] for r in conn.execute("SELECT d.file_key,s.pipeline_status FROM translator_editor_file_status s JOIN documents d ON d.id=s.document_id WHERE d.project_id=?", (self.project,))}

    def document(self,key='a.json'):
        return next(e['document_id'] for e in self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', key)))

    def url(self,key='a.json'):
        return self.base+'/documents/'+self.document(key)+'/workflow'

    def post(self,client,endpoint,data,status=200):
        if endpoint=='entry_status':
            result=client.patch(fixture.entry_edit_url('Fixture',data['id']),json={'changes':{'entry_status':data['status']},'expected_revision':data['expected_revision'],'operation_id':data['operation_id']})
        elif isinstance(data,dict) and data.get('file_key') not in ['a.json',"Bob's.json"]:
            result=client.post(self.base+'/workflow/resolve',json={'file_key':data.get('file_key')})
        else:
            key=data.get('file_key','a.json') if isinstance(data,dict) else 'a.json'
            body=data
            if isinstance(data,dict):
                before=self.runtime.file_workflow.read(Actor(1),self.project,self.document(key))['workflow']
                body={k:v for k,v in data.items() if k!='file_key'} | dict(revision=before['revision'],operation_id=uuid4().hex)
            result=client.patch(self.url(key),json=body)
        self.assertEqual(result.status_code,status,result.json)
        return result.json

    def test_global_fallback_project_override_and_entry_file_parity(self):
        for role,maximum in [('translator',1),('proofreader',2),('editor',3)]:
            fixture.data().assign_roles(2,'Fixture',[])
            fixture.data().seed_global_roles(2,[role])
            for index,status in enumerate(['untranslated','translated','edited','approved']):
                expected=200 if index<=maximum else 403
                self.post(self.member,'pipeline_status',{'file_key':'a.json','status':status},expected)
                entry=self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))[0]
                self.post(self.member,'entry_status',{'id':entry['id'],'status':status,'expected_revision':entry['revision'],'operation_id':uuid4().hex},expected)
        fixture.data().assign_roles(2,'Fixture',['translator'])
        self.post(self.member,'pipeline_status',{'file_key':'a.json','status':'edited'},403)
        self.post(self.admin,'pipeline_status',{'file_key':'a.json','status':'approved'})

    def test_assignment_eligibility_membership_activity_and_unassign(self):
        for status,role in [('untranslated','translator'),('translated','proofreader'),('edited','editor')]:
            fixture.data().assign_roles(2,'Fixture',[role])
            self.post(self.admin,'pipeline_status',{'file_key':"Bob's.json",'status':status})
            self.post(self.admin,'assign',{'file_key':"Bob's.json",'user_id':2})
            self.assertEqual(self.assignments()["Bob's.json"]['user_id'],2)
            fixture.data().assign_roles(2,'Fixture',['editor' if role!='editor' else 'translator'])
            self.post(self.admin,'assign',{'file_key':"Bob's.json",'user_id':2},403)
        fixture.data().revoke(2,'Fixture')
        self.post(self.admin,'assign',{'file_key':'a.json','user_id':2},403)
        self.post(self.admin,'assign',{'file_key':"Bob's.json",'user_id':None})
        self.assertNotIn("Bob's.json",self.assignments())
        self.assertEqual(self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2)).status_code, 204)
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        self.post(self.admin,'assign',{'file_key':'a.json','user_id':2},403)

    def test_validation_project_and_permissions(self):
        for endpoint,payloads in [('assign',[[],{'file_key':'a.json','user_id':'bad'},{'file_key':'a.json','user_id':True},{'file_key':'a.json','user_id':0},{'file_key':'a.json'}]),
                                 ('pipeline_status',[[],{'file_key':'a.json','status':[]},{'file_key':'a.json','status':'bad'}])]:
            for payload in payloads:
                self.post(self.admin,endpoint,payload,400)
            valid={'file_key':'a.json','user_id':2} if endpoint=='assign' else {'file_key':'a.json','status':'translated'}
            for key in ['../outside.json','/absolute.json','C:\\outside.json']:
                self.post(self.admin,endpoint,valid|{'file_key':key},400)
            self.assertEqual(self.admin.post('/editor/Unknown/api/'+endpoint,json=valid).status_code,404)
        self.post(self.admin,'assign',{'file_key':'a.json','user_id':99999},403)
        self.post(self.member,'assign',{'file_key':'a.json','user_id':2},403)
        self.assertEqual(fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True).status_code, 200)
        self.post(self.guest,'assign',{'file_key':'a.json','user_id':2},403)
        self.post(self.guest,'pipeline_status',{'file_key':'a.json','status':'translated'})
        self.post(self.guest,'pipeline_status',{'file_key':'a.json','status':'edited'},403)
        self.assertEqual(fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=False).status_code, 200)
        fixture.data().revoke(2,'Fixture')
        self.post(self.member,'pipeline_status',{'file_key':'a.json','status':'translated'},403)

    def test_metadata_is_independent_and_effective_roles_do_not_change_explicit_roles(self):
        fixture.data().assign_roles(2,'Fixture',[])
        fixture.data().seed_global_roles(2,['proofreader'])
        users=self.admin.get(self.base+'/workflow/members').json['users']
        user=next(user for user in users if user['id']==2)
        self.assertEqual(user['roles'],[])
        self.assertEqual(user['effective_roles'],['proofreader'])
        self.assertEqual(fixture.data().project_roles(2,'Fixture'),[])
        with fixture.application.edit_work() as work:
            self.assertEqual(work.edits.roles(2, self.project), ['proofreader'])
        before=self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))
        self.post(self.admin,'pipeline_status',{'file_key':'a.json','status':'translated'})
        self.post(self.admin,'assign',{'file_key':'a.json','user_id':2})
        self.post(self.admin,'pipeline_status',{'file_key':'a.json','status':'edited'})
        self.post(self.admin,'assign',{'file_key':'a.json','user_id':2},403)
        self.assertEqual(self.assignments()['a.json']['user_id'],2)
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json')),before)
        self.post(self.admin,'pipeline_status',{'file_key':'a.json','status':'approved'})
        self.post(self.admin,'assign',{'file_key':'a.json','user_id':2})
        self.assertEqual(self.admin.post(self.base+'/workflow/resolve',json={'file_key':'nested/missing.json'}).status_code,404)
        self.assertNotIn('nested/missing.json',self.pipelines())

    def test_authenticated_guest_cannot_borrow_global_or_revoked_project_ranks(self):
        fixture.data().assign_roles(2,'Fixture',['editor'])
        fixture.data().seed_global_roles(2,['editor'])
        self.assertEqual(fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True).status_code, 200)
        fixture.data().revoke(2,'Fixture')
        self.post(self.member,'pipeline_status',{'file_key':'a.json','status':'translated'})
        self.post(self.member,'pipeline_status',{'file_key':'a.json','status':'approved'},403)
        entry=self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))[0]
        self.post(self.member,'entry_status',{'id':entry['id'],'status':'approved','expected_revision':entry['revision'],'operation_id':uuid4().hex},403)
        html=self.member.get('/editor/Fixture/').get_data(as_text=True)
        bootstrap=json.loads(re.search(r'id="scriptneko-editor-bootstrap">(.*?)</script>',html,re.S)[1])
        self.assertEqual(bootstrap['USER_ROLES'],[])

    def test_resolve_unsynced_sources_is_idempotent_and_rechecks_access(self):
        source=self.runtime.paths.projects/'Fixture'/"Unparsed's.json"
        source.parent.mkdir(parents=True,exist_ok=True)
        source.write_text('not JSON',encoding='utf-8')
        url=self.base+'/workflow/resolve'
        result=self.admin.post(url,json={'file_key':source.name})
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.admin.post(url,json={'file_key':source.name}).json,result.json)
        identity=result.json['workflow']['document_id']
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', source.name)),[])
        source.unlink()
        self.assertEqual(self.admin.get(self.base+'/documents/'+identity+'/workflow').status_code,200)
        for key in ['unknown.json','output/hidden.json']:
            self.assertEqual(self.admin.post(url,json={'file_key':key}).status_code,404)
        for body in [{},[],{'file_key':chr(0xD800)},{'file_key':'a.json','user_id':1},{'file_key':'nested\\escape.json'}]:
            self.assertEqual(self.admin.post(url,json=body).status_code,400)
        def revoke(project):
            fixture.data().revoke(2,'Fixture')
            return ['late.json']
        with patch.object(self.runtime.file_workflow.sources,'scan',side_effect=revoke):
            self.assertEqual(self.member.post(url,json={'file_key':'late.json'}).status_code,403)
        def changed(project):
            FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture',{'templates':[]})
            return ['late.json']
        with patch.object(self.runtime.file_workflow.sources,'scan',side_effect=changed):
            self.assertEqual(self.admin.post(url,json={'file_key':'late.json'}).status_code,409)
        with fixture.data().connection() as conn:
            self.assertIsNone(conn.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?',(self.project,'late.json')).fetchone())

    def test_shared_revision_retry_and_concurrent_pipeline_assignment(self):
        service=self.runtime.file_workflow; identity=self.document(); actor=Actor(1)
        data=dict(status='translated',revision=0,operation_id=uuid4().hex)
        first=service.update(actor,self.project,identity,data)
        self.assertEqual(service.update(actor,self.project,identity,data),first)
        self.assertEqual(first['workflow']['revision'],1)
        self.assertEqual(self.admin.patch(self.url(),json=data|{'status':'approved'}).json['code'],'operation_conflict')
        self.assertEqual(self.admin.patch(self.url(),json=dict(user_id=2,revision=0,operation_id=uuid4().hex)).status_code,409)
        fixture.data().assign_roles(2,'Fixture',['proofreader'])
        commands=[dict(status='edited',revision=1,operation_id=uuid4().hex),dict(user_id=2,revision=1,operation_id=uuid4().hex)]
        def call(body):
            try:return service.update(actor,self.project,identity,body)
            except EditError as error:return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(call,commands))
        self.assertEqual(sum(isinstance(r,dict) for r in results),1)
        self.assertIn('conflict',results)
        self.assertEqual(service.read(actor,self.project,identity)['workflow']['revision'],2)
        self.assertEqual(service.update(actor,self.project,identity,data),first)
        self.assertEqual(service.read(actor,self.project,identity)['workflow']['revision'],2)

    def test_rollback_scoped_documents_and_authority_on_receipt_replay(self):
        for field,value in [('status','translated'),('user_id',2)]:
            if field=='user_id':fixture.data().assign_roles(2,'Fixture',['proofreader'])
            before=self.admin.get(self.url()).json['workflow']
            body={field:value,'revision':before['revision'],'operation_id':uuid4().hex}
            with patch.object(FileWorkflowRepository,'record',side_effect=sqlite3.OperationalError('private storage detail')):
                response=self.admin.patch(self.url(),json=body)
            self.assertEqual(response.status_code,503)
            self.assertNotIn('private',response.get_data(as_text=True))
            self.assertEqual(self.admin.get(self.url()).json['workflow'],before)
            self.assertEqual(self.admin.patch(self.url(),json=body).status_code,200)
            self.assertEqual(self.admin.patch(self.url(),json=body).status_code,200)
        other=self.runtime.projects.create(1,{'folder':'Other','name':'Other'})['id']
        self.assertEqual(self.admin.patch(f'/api/v1/projects/{other}/documents/{self.document()}/workflow',json=body).status_code,409)
        self.assertEqual(self.admin.patch(self.base+'/documents/absent/workflow',json=body).status_code,409)
        self.assertEqual(self.admin.patch(self.base+'/documents/absent/workflow',json=body|{'operation_id':uuid4().hex}).status_code,404)
        with fixture.data().connection() as conn:conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
        self.assertEqual(self.admin.patch(self.url(),json=body).status_code,403)
        with fixture.data().connection() as conn:conn.execute("UPDATE translator_users SET role='admin',is_active=0 WHERE id=1")
        with self.assertRaises(EditError) as caught:
            self.runtime.file_workflow.update(Actor(1),self.project,self.document(),body)
        self.assertEqual(caught.exception.code,'forbidden')
        url=self.url()
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=1 WHERE id=1')
            conn.execute('UPDATE projects SET metadata=NULL WHERE id=?',(self.project,))
        # Reactivation cannot restore the credential revoked by deactivation.
        self.assertEqual(self.admin.patch(url,json=body).status_code,401)
        fixture.authenticate(self.admin)
        self.assertEqual(self.admin.patch(url,json=body).status_code,404)

    def test_strict_contract_csrf_removed_routes_and_guest_password_rotation(self):
        valid=dict(status='translated',revision=0,operation_id=uuid4().hex)
        for payload in [valid|{'revision':True},valid|{'revision':-1},valid|{'revision':'0'},valid|{'operation_id':'short'},
                        valid|{'user_id':2},valid|{'file_key':'a.json'},valid|{'status':None},
                        {'user_id':1<<64,'revision':0,'operation_id':uuid4().hex}]:
            self.assertEqual(self.admin.patch(self.url(),json=payload).status_code,400)
        self.assertEqual(self.admin.patch(self.url(),json=valid,headers={'X-CSRF-Token':'wrong'}).status_code,403)
        self.assertEqual(self.admin.get(self.url()+'?user_id=1').status_code,400)
        for route,method in [('pipeline_status','POST'),('file_status','POST'),('assign','POST'),('project_users','GET')]:
            self.assertEqual(self.admin.open('/editor/Fixture/api/'+route,method=method,json={}).status_code,404)
        fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=True)
        saved=self.guest.patch(self.url(),json=valid)
        self.assertEqual(saved.status_code,200)
        fixture.patch_guest_policy(self.admin,'Fixture',password='synthetic-password')
        self.assertEqual(self.guest.patch(self.url(),json=valid).status_code,401)
        self.assertEqual(self.guest.get(self.url()).status_code,401)
        fixture.patch_guest_policy(self.admin,'Fixture',password='')
        self.assertEqual(self.guest.patch(self.url(),json=valid).json,saved.json)
        fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=False)
        self.assertEqual(self.guest.patch(self.url(),json=valid).status_code,401)


    def test_chat_directory_keeps_active_members_and_filters_inactive_accounts(self):
        # The chat directory also consumed the removed members facade.
        users=self.admin.get(fixture.chat_url('Fixture','/contacts'))
        self.assertEqual(users.status_code,200,users.json)
        self.assertIn(2,[u['id'] for u in users.json['users']])
        self.assertEqual(next(u['username'] for u in users.json['users'] if u['id']==2),'fixture-member')
        with fixture.data().connection() as conn:conn.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        self.assertNotIn(2,[u['id'] for u in self.admin.get(fixture.chat_url('Fixture','/contacts')).json['users']])
        fixture.data().revoke(2,'Fixture')
        with fixture.data().connection() as conn:conn.execute('UPDATE translator_users SET is_active=1 WHERE id=2')
        self.assertNotIn(2,[u['id'] for u in self.admin.get(fixture.chat_url('Fixture','/contacts')).json['users']])

    def test_legacy_empty_pipeline_uses_the_existing_default_without_rewriting_on_read(self):
        for legacy in ['',None]:
            with fixture.data().connection() as conn:
                conn.execute("INSERT INTO translator_editor_file_status(document_id,pipeline_status) VALUES (?,?) ON CONFLICT(document_id) DO UPDATE SET pipeline_status=excluded.pipeline_status",(self.document(),legacy))
                conn.commit();before=list(conn.iterdump())
            response=self.admin.get(self.url())
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json['workflow']['pipeline_status'],'untranslated')
            with fixture.data().connection() as conn:self.assertEqual(list(conn.iterdump()),before)
            self.assertEqual(self.admin.patch(self.url(),json=dict(user_id=2,revision=response.json['workflow']['revision'],operation_id=uuid4().hex)).status_code,200)

    def test_openapi_success_error_and_expired_session(self):
        from jsonschema import Draft202012Validator
        from pathlib import Path
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/file-workflow.openapi.json').read_text(encoding='utf-8'))
        def validate(name,value):Draft202012Validator(schema|{'$ref':'#/components/schemas/'+name}).validate(value)
        validate('Members',self.admin.get(self.base+'/workflow/members').json)
        validate('Read',self.admin.get(self.url()).json)
        resolve={'file_key':'a.json'};validate('Resolve',resolve)
        validate('Read',self.admin.post(self.base+'/workflow/resolve',json=resolve).json)
        body=dict(status='translated',revision=0,operation_id=uuid4().hex);validate('Update',body)
        validate('Saved',self.admin.patch(self.url(),json=body).json)
        validate('Error',self.admin.patch(self.url(),json=body|{'operation_id':uuid4().hex}).json)
        fixture.data().assign_roles(2,'Fixture',['proofreader'])
        body=dict(user_id=2,revision=1,operation_id=uuid4().hex);validate('Update',body)
        validate('Saved',self.admin.patch(self.url(),json=body).json)
        validate('Error',self.admin.patch(self.url(),json={}).json)
        with self.admin.session_transaction() as session:session['user_id']=999999
        validate('Error',self.admin.get(self.url()).json)



class LocalWorkflowTests(WorkflowScenarios,fixture.AppTestCase):
    profile='local'


class TeamWorkflowTests(WorkflowScenarios,fixture.AppTestCase):
    profile='team'
