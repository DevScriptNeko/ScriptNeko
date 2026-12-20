"""Canonical single-entry writes against isolated local/team applications."""
from uuid import uuid4
from unittest.mock import patch
import sqlite3
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, Edit, EditError
from scriptneko.adapters.persistence.edits import EditsRepository


class EntryEditScenarios:
    def setUp(self):
        self.app=fixture.application.app;self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.runtime=fixture.application._get_current_object()
        self.admin=self.app.test_client();self.member=self.app.test_client();self.guest=self.app.test_client()
        fixture.authenticate(self.admin);fixture.authenticate(self.member,admin=False)
        self.admin.put(fixture.project_member_url(self.admin,'Fixture',2))
        self.runtime.projects.assign(1,fixture.project_id('Fixture'),2,roles=['translator'])
        self.runtime.projects.create(1,{'folder':'Other','name':'Other'})
        self.runtime.editing.import_units(Actor(1),*fixture.document('Fixture', 'a.json'),[{'unit_id':'one','source_text':'Hello','order':0}])
        self.runtime.editing.import_units(Actor(1),*fixture.document('Other', 'a.json'),[{'unit_id':'two','source_text':'Other','order':0}])
        self.entry=self.runtime.editing.entries(fixture.project_id('Fixture'))[0]
        self.foreign=self.runtime.editing.entries(fixture.project_id('Other'))[0]
        self.url=fixture.entry_edit_url('Fixture',self.entry['id'])

    def body(self,changes=None,revision=0):
        return dict(changes=changes or {'target_text':'Hello <literal> 😀'},expected_revision=revision,operation_id=uuid4().hex)

    def current(self):
        with self.runtime.edit_work() as work:return work.edits.entry(self.entry['id'])

    def test_combined_command_receipt_cas_and_audit_peer(self):
        body=self.body({'target_text':'Combined','entry_status':'translated'})
        saved=self.member.patch(self.url,json=body,headers={
            'X-Forwarded-For':'203.0.113.99', 'X-Forwarded-Proto':'https'})
        self.assertEqual(saved.status_code,200,saved.json)
        row=saved.json['entries'][0]
        self.assertEqual((row['revision'],row['last_edited_by'],row['last_edited_ip']),(1,2,'127.0.0.1'))
        self.assertEqual(row['entry_status'],'translated')
        later=self.admin.patch(self.url,json=self.body({'target_text':'Newer'},1))
        self.assertEqual(later.status_code,200)
        self.assertEqual(self.member.patch(self.url,json=body).json,saved.json)
        self.assertEqual(self.current()['target_text'],'Newer')
        conflict=self.member.patch(self.url,json=self.body())
        self.assertEqual(conflict.status_code,409)
        self.assertEqual(conflict.json['current']['revision'],2)
        self.assertEqual(self.member.patch(self.url,json=body|{'changes':{'target_text':'Different intent'}}).status_code,409)

    def test_rank_is_checked_again_before_status_and_lock_receipt_replay(self):
        fixture.data().assign_roles(2,'Fixture',['editor'])
        body=self.body({'entry_status':'approved'})
        self.assertEqual(self.member.patch(self.url,json=body).status_code,200)
        fixture.data().assign_roles(2,'Fixture',['translator'])
        self.assertEqual(self.member.patch(self.url,json=body).status_code,403)
        locked=self.body({'is_locked':True,'lock_note':'Reason'},1)
        self.assertEqual(self.admin.patch(self.url,json=locked).status_code,200)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='translator' WHERE id=1")
            work.connection.execute("INSERT OR IGNORE INTO translator_project_access(user_id,project_id,granted_by) VALUES (?,?,?)", (1,self.entry['project_id'],1))
            work.commit()
        # Direct service avoids the expected session invalidation after a role change.
        with self.assertRaises(EditError) as caught:
            self.runtime.edits.update_entry(Actor(1),self.entry['project_id'],self.entry['document_id'],self.entry['id'],locked)
        self.assertEqual(caught.exception.code,'role_forbidden')
        self.assertEqual(self.current()['revision'],2)

    def test_locks_require_admin_and_prevent_text_even_in_same_unlock_command(self):
        self.assertEqual(self.member.patch(self.url,json=self.body({'is_locked':True})).status_code,403)
        locked=self.admin.patch(self.url,json=self.body({'is_locked':True,'lock_note':'<note>'}))
        self.assertEqual(locked.status_code,200)
        denied=self.admin.patch(self.url,json=self.body({'is_locked':False,'target_text':'Do not overwrite'},1))
        self.assertEqual(denied.status_code,423)
        self.assertEqual(denied.json['current']['lock_note'],'<note>')
        self.assertEqual(self.current()['revision'],1)
        self.assertEqual(self.admin.patch(self.url,json=self.body({'is_locked':False,'lock_note':''},1)).status_code,200)
        self.assertEqual(self.member.patch(self.url,json=self.body({'target_text':''},2)).status_code,200)
        self.assertEqual(self.current()['target_text'],'')

    def test_legacy_attempt_can_replay_through_v1_without_duplicate_history(self):
        operation=uuid4().hex
        original=self.runtime.edits.apply(Actor(1), [Edit(self.entry['project_id'],self.entry['document_id'],
            self.entry['id'],0,{'target_text':'Old pending'})],operation)
        replay=self.admin.patch(self.url,json={'expected_revision':0,'operation_id':operation,'changes':{'target_text':'Old pending'}})
        self.assertEqual(replay.json,original)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE entry_id=?',(self.entry['id'],)).fetchone()[0],1)

    def test_current_member_guest_and_password_grants_apply_to_retry(self):
        fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=True)
        body=self.body()
        self.assertEqual(self.guest.patch(self.url,json=body).status_code,200)
        self.assertEqual(self.guest.patch(self.url,json=body).status_code,200)
        self.assertEqual(self.guest.patch(self.url,json=self.body({'entry_status':'approved'},1)).status_code,403)
        fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=True,password='new-fixture-password')
        self.assertEqual(self.guest.patch(self.url,json=body).status_code,401)
        member_body=self.body({'target_text':'Member'},1)
        self.assertEqual(self.member.patch(self.url,json=member_body).status_code,200)
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.member.patch(self.url,json=member_body).status_code,403)

    def test_invalid_inputs_foreign_ids_and_removed_routes_never_write(self):
        for body in [None,[],{'content':'legacy'},self.body()|{'actor':1},self.body()|{'surface':'import'},
                     self.body({'source_text':'Forbidden'}),self.body({'is_locked':1}),
                     self.body({'target_text':'\ud800'}),self.body({'lock_note':'\udfff'}),
                     self.body({'target_text':'x'*1000001}),self.body({'entry_status':['approved']}),
                     self.body(revision=True),self.body(revision=2**63),self.body()|{'operation_id':'short'}]:
            result=self.admin.patch(self.url,json=body)
            self.assertIn(result.status_code,(400,428),(body if not isinstance(body,dict) else list(body),result.json))
        self.assertEqual(self.admin.patch(self.url,json={'changes':{'target_text':'x'},'operation_id':uuid4().hex}).status_code,428)
        self.assertEqual(self.admin.patch(self.url+'?ignored=1',json=self.body()).status_code,400)
        self.assertEqual(self.admin.patch(self.url,json=self.body(),headers={'X-CSRF-Token':''}).status_code,403)
        foreign=self.url.replace(self.entry['document_id'],self.foreign['document_id'])
        self.assertEqual(self.admin.patch(foreign,json=self.body()).status_code,404)
        huge=self.url.rsplit('/',1)[0]+'/'+str(2**64)
        self.assertEqual(self.admin.patch(huge,json=self.body()).status_code,400)
        for name in ('save','lock','entry_status'):
            self.assertEqual(self.admin.post('/editor/Fixture/api/'+name,json={}).status_code,404)
        self.assertEqual(self.current()['revision'],0)

    def test_record_failure_rolls_back_all_projections_and_veto_precedes_write(self):
        with patch.object(EditsRepository,'record_operation',side_effect=sqlite3.OperationalError('private fixture details')):
            result=self.admin.patch(self.url,json=self.body())
        self.assertEqual(result.status_code,503)
        self.assertNotIn('private fixture details',str(result.json))
        self.assertEqual(self.current()['revision'],0)
        with self.runtime.edit_work() as work:
            for table in ('translator_editor_history','edit_operations','edit_outbox'):
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)
        with patch.object(self.runtime.edits,'validate',side_effect=EditError('invalid','fixture veto')):
            self.assertEqual(self.admin.patch(self.url,json=self.body()).status_code,400)
        self.assertEqual(self.current()['revision'],0)

    def test_shared_service_rejects_unrepresentable_actor_and_entry_identifiers(self):
        edit=Edit(self.entry['project_id'],self.entry['document_id'],self.entry['id'],0,{'target_text':'Value'})
        with self.assertRaises(EditError):self.runtime.edits.apply(Actor(2**64),[edit],uuid4().hex)
        with self.assertRaises(EditError):self.runtime.edits.apply(Actor(1),[Edit('\ud800',edit.document_id,edit.entry_id,0,edit.changes)],uuid4().hex)

    def test_schema_matches_routes_and_success_conflict_lock_errors(self):
        import json
        import re
        from pathlib import Path
        from jsonschema import Draft202012Validator
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/entry-edits.openapi.json').read_text(encoding='utf-8'))
        paths={re.sub(r'<(?:[^:>]+:)?([^>]+)>',r'{\1}',rule.rule):rule.methods for rule in self.app.url_map.iter_rules()}
        for path in schema['paths']:self.assertIn('PATCH',paths[path])
        def validate(name,value):
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(value)
        body=self.body({'target_text':'Hello','entry_status':'translated'})
        validate('Request',body)
        saved=self.admin.patch(self.url,json=body);validate('Receipt',saved.json)
        conflict=self.admin.patch(self.url,json=self.body());validate('Error',conflict.json)
        self.assertEqual(conflict.status_code,409)
        self.admin.patch(self.url,json=self.body({'is_locked':True},1))
        locked=self.admin.patch(self.url,json=self.body(revision=2));validate('Error',locked.json)
        self.assertEqual(locked.status_code,423)


class LocalEntryEditTests(EntryEditScenarios,fixture.AppTestCase):
    profile='local'


class TeamEntryEditTests(EntryEditScenarios,fixture.AppTestCase):
    profile='team'
