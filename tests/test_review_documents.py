"""Canonical review preparation/read contracts on disposable local/team stores."""
from fixture_data import FixtureData
import json
import sqlite3
from unittest.mock import patch
from uuid import uuid4
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError


class Scenarios:
    def setUp(self):
        self.app=fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.runtime=fixture.application._get_current_object()
        self.admin,self.member,self.guest=[self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin);fixture.authenticate(self.member,admin=False)
        fixture.data().grant(2,'Fixture',1)
        self.project=fixture.project_id();self.base='/api/v1/projects/'+self.project
        self.path=self.runtime.paths.projects/'Fixture/a.json'
        self.output=self.path.parent/'output/a.json';self.output.parent.mkdir(exist_ok=True)
        self.write(['Hello','Bye'])

    def write(self, texts, output=False):
        (self.output if output else self.path).write_text(json.dumps({'entries':[
            {'id':str(i),'text':value} for i,value in enumerate(texts)]}),encoding='utf-8')

    def prepare(self, client=None, body=None):
        return (client or self.admin).post(self.base+'/review-documents',json=body or {'source_key':'a.json'})

    def ready(self):
        response=self.prepare();self.assertEqual(response.status_code,200,response.json)
        self.document=response.json['document_id'];self.url=self.base+'/documents/'+self.document+'/review'
        return response.json

    def entries(self):
        return self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))

    def test_prepare_adopts_output_once_with_canonical_history_memory_and_events(self):
        self.write(['Cześć','Pa'],output=True)
        events=[]
        with patch.object(self.runtime.edits,'validate',side_effect=lambda e:events.append(e)):
            result=self.ready()
        self.assertEqual(result['added'],2);self.assertEqual(result['conflicts'],[])
        self.assertEqual([e['target_text'] for e in self.entries()],['Cześć','Pa'])
        self.assertEqual(len(events),2);self.assertTrue(all(e['surface']=='import' for e in events))
        with self.runtime.edit_work() as work:
            for table in ('translator_editor_history','translator_edit_history','translator_translation_memory','edit_outbox'):
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],2,table)
        self.assertEqual(self.prepare(body={'document_id':self.document}).json['added'],0)
        self.assertEqual([e['revision'] for e in self.entries()],[1,1])

    def test_existing_blank_source_and_targets_are_never_overwritten(self):
        self.ready();rows=self.entries()
        self.write(['Changed','Bye','New']);self.write(['External','Other','Nowe'],output=True)
        result=self.prepare();self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['added'],1)
        self.assertEqual({c['kind'] for c in result.json['conflicts']},{'source_changed','target_changed'})
        now=self.entries();self.assertEqual([(e['source_text'],e['target_text'] or '') for e in now],
            [('Hello',''),('Bye',''),('New','Nowe')])
        self.assertEqual([e['id'] for e in now[:2]],[e['id'] for e in rows])
        self.assertEqual([e['revision'] for e in now[:2]],[0,0])

    def test_get_is_read_only_and_pages_have_consistent_snapshot(self):
        self.ready()
        with patch.object(self.runtime.transfers,'preview',side_effect=AssertionError('No parse on GET')):
            first=self.member.get(self.url+'?limit=1').json
            second=self.member.get(self.url+'?limit=1&offset=1&snapshot='+first['snapshot']).json
        self.assertEqual(first['total'],2);self.assertEqual(first['next_offset'],1)
        self.assertIsNone(second['next_offset']);self.assertEqual(second['snapshot'],first['snapshot'])
        self.assertNotEqual(first['data'][0]['entry_id'],second['data'][0]['entry_id'])
        self.assertEqual(set(first['data'][0]),{'id','entry_id','project_id','document_id','revision','speaker','source','target','is_translated','has_target','is_locked'})
        row=self.entries()[0]
        self.runtime.edits.update_review(Actor(1),self.project,self.document,{'operation_id':uuid4().hex,
            'edits':[{'id':row['id'],'expected_revision':0,'target_text':'New'}]})
        stale=self.admin.get(self.url+'?offset=1&snapshot='+first['snapshot'])
        self.assertEqual(stale.status_code,409)
        self.assertEqual(self.admin.get(self.url+'?offset=1').status_code,428)
        self.assertEqual(self.admin.get(self.url).json['data'][0]['target'],'New')

    def test_review_distinguishes_blank_from_untranslated_and_reports_locks(self):
        self.ready()
        row = self.entries()[0]
        self.runtime.edits.update_entry(Actor(1), self.project, self.document, row['id'],
            {'operation_id': uuid4().hex, 'changes': {'target_text': '', 'is_locked': True}, 'expected_revision': 0})
        locked, untouched = self.member.get(self.url).json['data']
        self.assertEqual([locked['target'], untouched['target']], ['', ''])
        self.assertIs(locked['has_target'], True)
        self.assertIs(locked['is_locked'], True)
        self.assertIs(untouched['has_target'], False)
        self.assertIs(untouched['is_locked'], False)

    def test_review_requires_current_membership_even_with_guest_grant(self):
        self.ready();fixture.set_guest_policy('Fixture',allow_guest_edit=True)
        self.guest.get('/editor/Fixture/')
        self.assertIn(self.prepare(self.guest).status_code,(401,403))
        self.assertIn(self.guest.get(self.url).status_code,(401,403))
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.prepare(self.member).status_code,403)
        self.assertEqual(self.member.get(self.url).status_code,403)
        fixture.data().grant(2,'Fixture',1)
        self.assertEqual(self.member.get(self.url).status_code,200)
        fixture.data().active(2,False)
        self.assertIn(self.member.get(self.url).status_code,(401,403))

    def test_foreign_identity_strict_body_query_and_removed_endpoint(self):
        self.ready()
        other=self.runtime.projects.create(1,{'folder':'Other','name':'Other'})['id']
        for tail in ['/review-documents','/documents/'+self.document+'/review']:
            url='/api/v1/projects/'+other+tail
            result=self.admin.post(url,json={'document_id':self.document}) if tail=='/review-documents' else self.admin.get(url)
            self.assertEqual(result.status_code,404)
        for body in [None,[],{}, {'source_key':'../outside'}, {'source_key':'a\\b.json'},
                     {'document_id':True}, {'source_key':'a.json','surface':'import'},
                     {'source_key':'a.json','recipe_name':False}, {'document_id':'x'}]:
            self.assertEqual(self.admin.post(self.base+'/review-documents',json=body).status_code,400,body)
        for query in ['limit=0','limit=501','offset=-1','offset=true','limit=1&limit=2','snapshot=x','extra=1']:
            self.assertEqual(self.admin.get(self.url+'?'+query).status_code,400,query)
        self.assertEqual(self.admin.post(self.base+'/review-documents?extra=1',json={'source_key':'a.json'}).status_code,400)
        self.assertEqual(self.admin.post('/review/get_data',json={'key':'Fixture/a.json'}).status_code,404)
        self.assertEqual(self.admin.post(self.base+'/review-documents',json={'source_key':'a.json'},headers={'X-CSRF-Token':''}).status_code,403)

    def test_access_is_rechecked_after_parsing_before_any_entry_write(self):
        parse=self.runtime.templates.registry.parse
        def revoke(*args,**kwargs):
            result=parse(*args,**kwargs);fixture.data().revoke(2,'Fixture');return result
        with patch.object(self.runtime.templates.registry,'parse',side_effect=revoke):
            result=self.prepare(self.member)
        self.assertEqual(result.status_code,403);self.assertEqual(self.entries(),[])

    def test_source_or_concurrent_edit_invalidates_preparation(self):
        apply=self.runtime.transfers.apply
        def changed(*args,**kwargs):
            self.write(['Changed']);return apply(*args,**kwargs)
        with patch.object(self.runtime.transfers,'apply',side_effect=changed):
            result=self.prepare()
        self.assertEqual(result.status_code,409);self.assertEqual(self.entries(),[])
        self.ready();self.write(['Changed','Added'])
        def edited(*args,**kwargs):
            row=self.entries()[0]
            self.runtime.edits.update_review(Actor(1),self.project,self.document,{'operation_id':uuid4().hex,
                'edits':[{'id':row['id'],'expected_revision':row['revision'],'target_text':'Concurrent'}]})
            return apply(*args,**kwargs)
        with patch.object(self.runtime.transfers,'apply',side_effect=edited):
            result=self.prepare()
        self.assertEqual(result.status_code,409);self.assertEqual(len(self.entries()),1)
        self.assertEqual(self.entries()[0]['target_text'],'Concurrent')

    def test_plugin_veto_rolls_back_new_units_and_safe_failures(self):
        self.write(['Target','Other'],output=True)
        with patch.object(self.runtime.edits,'validate',side_effect=EditError('invalid','Synthetic veto')):
            self.assertEqual(self.prepare().status_code,400)
        self.assertEqual(self.entries(),[])
        with patch.object(self.runtime.review_documents,'work',side_effect=sqlite3.OperationalError('private path')):
            result=self.prepare()
        self.assertEqual(result.status_code,503);self.assertNotIn('private path',str(result.json))
        self.path.write_text('{bad',encoding='utf-8')
        self.assertEqual(self.prepare().status_code,400)

    def test_limits_fail_before_new_entries_and_apply_keep_cannot_bypass_surface(self):
        with patch('scriptneko.services.review_documents.MAX_ENTRIES',1):
            self.assertEqual(self.prepare().status_code,413)
        self.assertEqual(self.entries(),[])
        with patch('scriptneko.services.review_documents.MAX_TEXT_BYTES',1):
            self.assertEqual(self.prepare().status_code,413)
        self.assertEqual(self.entries(),[])
        plan=self.runtime.transfers.preview(Actor(1),self.project,{'source_key':'a.json'},surface='review')
        denied=self.admin.post(self.base+'/import-plans/'+plan['id']+'/apply',json={'choices':{c['key']:'import' for c in plan['changes']}})
        self.assertEqual(denied.status_code,409)
        self.ready()
        with patch('scriptneko.adapters.persistence.review_documents.MAX_ENTRIES',1):
            self.assertEqual(self.admin.get(self.url).status_code,413)

    def test_recipe_choice_is_explicit_and_remembered_without_replacing_entries(self):
        from scriptneko.adapters.format_files import GenericFileTemplate
        recipe=self.runtime.templates.get_template('fixture').recipe | {'name':'second'}
        self.runtime.templates.register_template('second',GenericFileTemplate(recipe))
        FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture',{'templates':['fixture','second']})
        result=self.prepare()
        self.assertEqual(result.status_code,400)
        self.assertEqual(result.json['code'],'ambiguous_recipe')
        self.assertEqual(set(result.json['current']['recipes']),{'fixture','second'})
        self.assertEqual(self.entries(),[])
        result=self.prepare(body={'source_key':'a.json','recipe_name':'second'})
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.runtime.transfers.selected_recipe(FixtureData(self.runtime.paths.database).project_id('Fixture'),'a.json'),'second')
        self.assertEqual(self.prepare().json['added'],0)

    def test_missing_storage_and_os_failure_are_safe(self):
        with patch.object(self.runtime.transfers,'_files',side_effect=OSError('private disk detail')):
            result=self.prepare()
        self.assertEqual(result.status_code,503);self.assertNotIn('private disk detail',str(result.json))
        self.path.unlink()
        self.assertEqual(self.prepare().status_code,404)
        self.assertEqual(self.entries(),[])

    def test_combined_text_limit_and_final_authority_after_publication(self):
        self.ready();self.write(['H','B','Another'])
        with patch('scriptneko.services.review_documents.MAX_TEXT_BYTES',17):
            result=self.prepare()
        self.assertEqual(result.status_code,413);self.assertEqual(len(self.entries()),2)
        with patch.object(self.runtime.review_documents,'changed',side_effect=lambda _:fixture.data().revoke(2,'Fixture')):
            result=self.prepare(self.member)
        self.assertEqual(result.status_code,403)
        self.assertEqual(len(self.entries()),3)  # Commit happened; revoke prevents disclosure, not rollback.


    def test_openapi_validates_real_preparation_pages_and_errors(self):
        from jsonschema import Draft202012Validator
        schema=json.loads((fixture.ROOT/'schemas/review-documents.openapi.json').read_text(encoding='utf-8'))
        for name,value in [('PrepareRequest',{'source_key':'a.json'}),('Prepared',self.ready()),
            ('Page',self.admin.get(self.url+'?limit=1').json),('Error',self.admin.get(self.url+'?offset=1').json)]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(value)
        for specification in schema['components']['schemas'].values():
            Draft202012Validator.check_schema(specification)


class LocalReviewDocumentsTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamReviewDocumentsTests(Scenarios,fixture.AppTestCase):
    profile='team'
