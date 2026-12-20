"""Actual local/team batch commands on isolated SQLite fixtures."""
import copy
import json
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, Edit, EditError
from scriptneko.adapters.persistence.edits import EditsRepository


class Scenarios:
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        fixture.application.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.admin=fixture.application.app.test_client();fixture.authenticate(self.admin)
        self.member=fixture.application.app.test_client();fixture.authenticate(self.member,admin=False)
        self.guest=fixture.application.app.test_client()
        self.runtime.editing.import_units(Actor(1),*fixture.document('Fixture', 'a.json'),[
            {'unit_id':'one','source_text':'Hello','target_text':'Cat cat <literal>','order':0},
            {'unit_id':'two','source_text':'Second','target_text':'Cat','order':1},
            {'unit_id':'empty','source_text':'Empty source','order':2}])
        self.rows=self.runtime.editing.entries(fixture.project_id('Fixture'))
        self.project=self.rows[0]['project_id']

    def preview(self,kind='replace',**options):
        return fixture.batch_preview(self.admin,'Fixture',kind,**options)

    def command(self,kind='replace',**options):
        result=self.preview(kind,**options)
        self.assertEqual(result.status_code,200,result.json)
        return {'edits':result.json['edits'],'operation_id':uuid4().hex}

    def apply(self,body,kind='replace',client=None):
        return (client or self.admin).post(fixture.batch_url('Fixture',kind,'apply'),json=body)

    def state(self):
        with self.runtime.edit_work() as work:
            return {table:[tuple(row) for row in work.connection.execute('SELECT * FROM '+table)] for table in
                    ('translator_editor_entries','translator_editor_history','translator_translation_memory','edit_operations','edit_outbox')}

    def test_preview_is_read_only_and_preserves_literal_unicode_regex_semantics(self):
        before=self.state()
        result=self.preview(find_text='cat',replace_with_text='😀',case_sensitive=True,whole_word=True)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['edits'][0]['new_text'],'Cat 😀 <literal>')
        regex=self.preview(find_text='(Cat)',replace_with_text=r'\1!',use_regex=True,case_sensitive=True)
        self.assertEqual(regex.json['count'],2)
        self.assertEqual(regex.json['edits'][0]['new_text'],'Cat! cat <literal>')
        invalid=self.preview(find_text='(Cat)',replace_with_text=r'\g<missing>',use_regex=True)
        self.assertEqual(invalid.status_code,400)
        self.assertEqual(self.state(),before)

    def test_document_and_status_filters_bound_preview_and_apply_only_reviewed_rows(self):
        self.runtime.editing.import_units(Actor(1),*fixture.document('Fixture', 'b.json'),[
            {'unit_id':'b','source_text':'Other source','target_text':'Cat','order':0}])
        a = next(row for row in self.rows if row['unit_id']=='one')
        b = next(row for row in self.runtime.editing.entries(fixture.project_id('Fixture')) if row['file_key']=='b.json')
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_editor_entries SET entry_status='translated' WHERE id IN (?,?)", (a['id'],b['id']))
            work.commit()
        before=self.state()
        options={'document_id':a['document_id'],'entry_status':'translated','find_text':'Cat','replace_with_text':'Scoped'}
        with patch('scriptneko.services.batch_edits.MAX_ENTRIES',1):
            plan=self.preview(**options)
            self.assertEqual(plan.status_code,200,plan.json)
            self.assertEqual(self.preview(find_text='Cat').status_code,413)
        self.assertEqual([row['id'] for row in plan.json['edits']],[a['id']])
        self.assertEqual(self.preview(document_id=a['document_id'],entry_status='approved').json['count'],0)
        self.assertEqual(self.state(),before)
        saved=self.apply({'edits':plan.json['edits'],'operation_id':uuid4().hex})
        self.assertEqual(saved.status_code,200,saved.json)
        self.assertEqual(saved.json['count'],1)
        rows={row['id']:row for row in self.runtime.editing.entries(fixture.project_id('Fixture'))}
        self.assertEqual(rows[b['id']]['target_text'],'Cat')
        self.assertEqual(rows[a['id']]['target_text'],'Scoped Scoped <literal>')
        self.assertEqual(rows[a['id']]['entry_status'],'translated')

    def test_filter_validation_and_foreign_document_never_expand_scope(self):
        for options in ({'document_id':None},{'document_id':''},{'document_id':3},{'document_id':'x'*129},
                        {'entry_status':None},{'entry_status':[]},{'entry_status':'all'},{'entry_status':'unknown'}):
            self.assertEqual(self.preview(**options).status_code,400,options)
        self.runtime.projects.create(1,{'name':'Other','folder':'Other'})
        self.runtime.editing.import_units(Actor(1),*fixture.document('Other', 'a.json'),[{'unit_id':'x','source_text':'Outside','order':0}])
        foreign=self.runtime.editing.entries(fixture.project_id('Other'))[0]['document_id']
        for document_id in (foreign,'missing'):
            self.assertEqual(self.preview(document_id=document_id).status_code,404)
        self.assertEqual(self.preview('copy-source',document_id=self.rows[0]['document_id']).status_code,400)

    def test_status_change_after_filtered_preview_conflicts_instead_of_silently_reselecting(self):
        command=self.command(find_text='Cat',entry_status='untranslated')
        row=next(row for row in self.rows if row['id']==command['edits'][0]['id'])
        self.runtime.edits.update_entry(Actor(1),row['project_id'],row['document_id'],row['id'],
            {'changes':{'entry_status':'approved'},'expected_revision':row['revision'],'operation_id':uuid4().hex})
        before=self.state()
        self.assertEqual(self.apply(command).status_code,409)
        self.assertEqual(self.state(),before)

    def test_combined_batch_receipt_replay_and_scope_are_atomic(self):
        body=self.command(find_text='Cat',replace_with_text='Dog')
        saved=self.apply(body);self.assertEqual(saved.status_code,200,saved.json)
        self.assertEqual(saved.json['count'],2)
        row=saved.json['entries'][0]
        self.runtime.edits.update_entry(Actor(1),row['project_id'],row['document_id'],row['id'],
            {'changes':{'target_text':'Later'},'expected_revision':row['revision'],'operation_id':uuid4().hex})
        before=self.state()
        self.assertEqual(self.apply(body).json,saved.json)
        self.assertEqual(self.state(),before)
        changed=copy.deepcopy(body);changed['edits'][0]['new_text']='Altered'
        self.assertEqual(self.apply(changed).status_code,409)
        stale=body|{'operation_id':uuid4().hex}
        self.assertEqual(self.apply(stale).status_code,409)
        self.assertEqual(self.state(),before)

    def test_foreign_document_duplicate_and_invalid_copy_plan_never_write(self):
        self.runtime.projects.create(1,{'name':'Other','folder':'Other'})
        self.runtime.editing.import_units(Actor(1),*fixture.document('Other', 'a.json'),[{'unit_id':'x','source_text':'Outside','order':0}])
        outside=self.runtime.editing.entries(fixture.project_id('Other'))[0]
        command=self.command('copy-source',only_empty=False)
        before=self.state()
        wrong=copy.deepcopy(command);wrong['edits'][0]['document_id']=outside['document_id']
        self.assertEqual(self.apply(wrong,'copy-source').status_code,404)
        wrong=copy.deepcopy(command);wrong['edits'][0]['id']=outside['id']
        self.assertEqual(self.apply(wrong,'copy-source').status_code,404)
        wrong=copy.deepcopy(command);wrong['edits'].append(wrong['edits'][0])
        self.assertEqual(self.apply(wrong,'copy-source').status_code,400)
        wrong=copy.deepcopy(command);wrong['edits'][0]['new_text']='Forged'
        self.assertEqual(self.apply(wrong,'copy-source').status_code,400)
        self.assertEqual(self.state(),before)

    def test_copy_filters_and_replays_after_source_changed(self):
        self.assertEqual(self.preview('copy-source').json['count'],1)
        command=self.command('copy-source',only_empty=False)
        saved=self.apply(command,'copy-source');self.assertEqual(saved.status_code,200,saved.json)
        row=saved.json['entries'][0]
        self.runtime.edits.apply(Actor(1),[Edit(row['project_id'],row['document_id'],row['id'],row['revision'],{'source_text':'New source'})],uuid4().hex,surface='import')
        before=self.state()
        self.assertEqual(self.apply(command,'copy-source').json,saved.json)
        self.assertEqual(self.state(),before)
        row=self.runtime.editing.entries(fixture.project_id('Fixture'))[0]
        self.runtime.edits.update_entry(Actor(1),row['project_id'],row['document_id'],row['id'],
            {'changes':{'is_locked':True},'expected_revision':row['revision'],'operation_id':uuid4().hex})
        self.assertNotIn(row['id'],[e['id'] for e in self.preview('copy-source',only_empty=False).json['edits']])

    def test_current_admin_access_before_preview_apply_and_receipt(self):
        command=self.command(find_text='Cat')
        committed=self.apply(command)
        self.assertEqual(committed.status_code,200)
        saved_state=self.state()
        for client in (self.member,self.guest):
            self.assertIn(fixture.batch_preview(client,'Fixture',find_text='Cat').status_code,(401,403))
            self.assertIn(self.apply(command,client=client).status_code,(401,403))
        with self.runtime.edit_work(write=True) as work:
            original_role=work.connection.execute('SELECT role FROM translator_users WHERE id=1').fetchone()[0]
            work.connection.execute("UPDATE translator_users SET role='translator' WHERE id=1")
            work.commit()
        with self.assertRaises(EditError) as caught:
            self.runtime.batch_edits.apply(Actor(1),self.project,'replace',command)
        self.assertEqual(caught.exception.code,'forbidden')
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET role=? WHERE id=1',(original_role,))
            work.commit()
        restored=self.apply(command)
        self.assertEqual(restored.status_code,200)
        self.assertEqual(restored.json,committed.json)
        self.assertEqual(self.state(),saved_state)

    def test_rechecks_admin_after_computation_and_keeps_db_unmodified_on_errors(self):
        original=self.runtime.batch_edits.replace
        def revoke(texts,options):
            result=original(texts,options)
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute("UPDATE translator_users SET is_active=0 WHERE id=1")
                work.commit()
            return result
        with patch.object(self.runtime.batch_edits,'replace',side_effect=revoke):
            self.assertEqual(self.preview(find_text='Cat').status_code,403)

    def test_plugin_veto_and_receipt_failure_roll_back_all_projections(self):
        command=self.command(find_text='Cat');before=self.state()
        with patch.object(self.runtime.edits,'validate',side_effect=EditError('invalid','Fixture veto')):
            self.assertEqual(self.apply(command).status_code,400)
        self.assertEqual(self.state(),before)
        import sqlite3
        with patch.object(EditsRepository,'record_operation',side_effect=sqlite3.OperationalError('private SQL')):
            failed=self.apply(command)
        self.assertEqual(failed.status_code,503)
        self.assertNotIn('private SQL',failed.get_data(as_text=True))
        self.assertEqual(self.state(),before)
        self.assertEqual(self.apply(command).status_code,200)

    def test_strict_input_limits_locked_conflict_and_removed_routes(self):
        url=fixture.batch_url('Fixture')
        for body in (None,[],{}, {'find_text':'x'}, {'only_empty':True}):
            self.assertEqual(self.admin.post(url,json=body).status_code,400)
        for options in ({'use_regex':1},{'find_text':'\ud800'},{'replace_with_text':'x'*10001},{'unknown':True}):
            self.assertEqual(self.preview(**options).status_code,400)
        self.assertEqual(self.admin.post(url+'?ignored=1',json={}).status_code,400)
        csrf=self.admin.post(url,json={},headers={'X-CSRF-Token':'invalid'})
        self.assertEqual(csrf.status_code,403)
        command=self.command(find_text='Cat')
        for values in ({'expected_revision':True},{'id':2**63},{'project_id':self.project},{'new_text':'\udfff'}):
            wrong=copy.deepcopy(command);wrong['edits'][0].update(values)
            self.assertIn(self.apply(wrong).status_code,(400,428))
        with patch('scriptneko.services.batch_edits.MAX_CHARACTERS',1):
            self.assertEqual(self.preview().status_code,413)
        row=self.rows[1]
        self.runtime.edits.update_entry(Actor(1),row['project_id'],row['document_id'],row['id'],
            {'changes':{'is_locked':True},'expected_revision':row['revision'],'operation_id':uuid4().hex})
        locked=self.command(find_text='Cat');before=self.state()
        self.assertEqual(self.apply(locked).status_code,423)
        self.assertEqual(self.state(),before)
        for name in ('bulk_replace','copy_source_to_target'):
            self.assertEqual(self.admin.post('/editor/Fixture/api/'+name,json={}).status_code,404)

    def test_embedded_nul_cannot_hide_snapshot_size(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_editor_entries SET source_text='',target_text='' WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)",
                                    (fixture.project_id('Fixture'),))
            work.connection.execute('UPDATE translator_editor_entries SET target_text=? WHERE id=?',('a\0'+'x'*100,self.rows[0]['id']))
            work.commit()
        with patch('scriptneko.services.batch_edits.MAX_CHARACTERS',20):
            self.assertEqual(self.preview(find_text='x').status_code,413)
        # A multibyte project below the character limit remains supported.
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_editor_entries SET target_text=? WHERE id=?',('😀'*19,self.rows[0]['id']))
            work.commit()
        with patch('scriptneko.services.batch_edits.MAX_CHARACTERS',20):
            self.assertEqual(self.preview(find_text='x').status_code,200)

    def test_openapi_request_preview_receipt_and_conflict(self):
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/batch-edits.openapi.json').read_text(encoding='utf-8'))
        def validate(name,value):
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(value)
        result=self.preview(find_text='Cat');validate('Plan',result.json)
        body={'edits':result.json['edits'],'operation_id':uuid4().hex};validate('Apply',body)
        saved=self.apply(body);validate('Receipt',saved.json)
        failed=self.apply(body|{'operation_id':uuid4().hex});validate('Error',failed.json)


class LocalBatchEditTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamBatchEditTests(Scenarios,fixture.AppTestCase):
    profile='team'
