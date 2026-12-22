"""Versioned import commands against disposable local/team databases and files."""
from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import patch
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, 'Fixture', 1)
        self.project = fixture.project_id()
        self.base = '/api/v1/projects/' + self.project
        self.source = self.runtime.paths.projects / 'Fixture/a.json'
        self.write('Hello')

    def write(self, text):
        self.source.write_text(json.dumps({'entries':[{'id':'one','text':text}]}), encoding='utf-8')

    def preview(self, client=None, **body):
        result = (client or self.admin).post(self.base+'/import-plans', json=body or {'source_key':'a.json'})
        self.assertEqual(result.status_code, 200, result.json)
        return result.json['plan']

    def apply(self, plan, value='import', client=None):
        return (client or self.admin).post(self.base+'/import-plans/'+plan['id']+'/apply',
            json={'choices':{change['key']:value for change in plan['changes']}})

    def sync(self, sources):
        return self.admin.post(self.base+'/document-sync',json={'sources':sources})

    def test_preview_is_explicit_and_receipt_is_actor_and_project_scoped(self):
        plan = self.preview()
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/document-imports.openapi.json').read_text(encoding='utf-8'))
        for name, specification in schema['components']['schemas'].items():
            Draft202012Validator.check_schema(specification)
        Draft202012Validator(schema['components']['schemas']['PreviewResponse']).validate(
            {'success':True,'project_id':self.project,'plan':plan})
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture')), [])
        self.assertEqual(self.preview()['id'], plan['id'])
        self.assertEqual(self.preview(document_id=plan['document_id'])['id'],plan['id'])
        self.assertNotIn('revisions', plan)
        self.assertNotIn('units', plan)
        denied = self.apply(plan,client=self.member)
        self.assertEqual(denied.status_code,404)
        foreign = self.runtime.projects.create(1,{'folder':'Other','name':'Other'})['id']
        self.assertEqual(self.admin.post('/api/v1/projects/'+foreign+'/import-plans',
            json={'document_id':plan['document_id']}).status_code,404)
        self.assertEqual(self.admin.post('/api/v1/projects/'+foreign+'/import-plans/'+plan['id']+'/apply',
            json={'choices':{'one':'import'}}).status_code,404)
        saved = self.apply(plan)
        self.assertEqual(saved.status_code,200,saved.json)
        Draft202012Validator(schema['components']['schemas']['ApplyResponse']).validate(saved.json)
        self.assertEqual(self.apply(plan).json,saved.json)
        self.assertEqual(self.apply(plan,'keep').status_code,409)
        self.assertEqual(len(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture'))),1)

    def test_uncertain_previous_source_warns_without_hiding_external_edits(self):
        from jsonschema import Draft202012Validator
        for text in ('Hello', 'Second', 'Third'):
            self.write(text)
            self.assertEqual(self.apply(self.preview()).status_code, 200)
        output = self.source.parent / 'output' / self.source.name
        output.parent.mkdir(exist_ok=True)

        def external(value):
            output.write_text(json.dumps({'entries': [{'id': 'one', 'text': value}]}), encoding='utf-8')
            plan = self.preview()
            change, = plan['changes']
            self.assertEqual(change['kind'], 'target_changed')
            self.assertEqual(change['incoming']['target'], value)
            return plan

        for value in ('Manual edit', ''):
            self.assertNotIn('possible_previous_source', external(value)['changes'][0])
        plan = external('Hello')
        schema = json.loads((fixture.ROOT/'schemas/document-imports.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema['components']['schemas']['PreviewResponse']).validate(
            {'success': True, 'project_id': self.project, 'plan': plan})
        self.assertTrue(plan['changes'][0]['possible_previous_source'])
        self.assertEqual(self.apply(plan, 'keep').status_code, 200)
        entry, = self.runtime.editing.entries(self.project)
        self.assertIsNone(entry['target_text'])
        with self.runtime.edit_work() as work:
            self.assertIsNone(work.connection.execute(
                'SELECT 1 FROM translator_translation_memory WHERE project_id=?', (self.project,)).fetchone())
        # A translator can deliberately accept this value after a second review.
        self.assertEqual(self.apply(self.preview()).status_code, 200)
        entry, = self.runtime.editing.entries(self.project)
        self.assertEqual(entry['target_text'], 'Hello')

    def test_synchronization_keeps_conflicts_and_reports_each_file(self):
        self.assertEqual(self.apply(self.preview()).status_code,200)
        self.write('Changed')
        (self.source.parent/'new.json').write_text('{"entries":[{"id":"new","text":"New"}]}')
        result = self.sync([{'source_key':name} for name in ['a.json','missing.json','new.json']])
        self.assertEqual(result.status_code,200,result.json)
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/document-imports.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema['components']['schemas']['SyncResponse']).validate(result.json)
        self.assertTrue(result.json['partial'])
        self.assertEqual([r['status'] for r in result.json['results']],['review','error','synchronized'])
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))[0]['source_text'],'Hello')
        self.assertEqual(len(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'new.json'))),1)
        self.assertEqual(self.sync([{'source_key':'new.json'}]).json['results'][0]['status'],'synchronized')
        self.assertEqual(len(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'new.json'))),1)

    def test_validation_and_removed_routes_have_no_side_effects(self):
        for body in [None, [], {}, {'source_key':'../private'}, {'source_key':'a\\b.json'},
                     {'source_key':'a.json','actor':1}, {'source_key':'a.json','document_id':'x'},
                     {'document_id':True}, {'source_key':'a.json','recipe_name':False}]:
            self.assertEqual(self.admin.post(self.base+'/import-plans',json=body).status_code,400,body)
        for sources in [[], [{'source_key':'a.json'}]*26, [{'source_key':'a.json'}]*2, [False]]:
            self.assertEqual(self.sync(sources).status_code,400)
        self.assertEqual(self.admin.post(self.base+'/import-plans?extra=1',json={'source_key':'a.json'}).status_code,400)
        for path in ['sync','import/preview','import/apply']:
            self.assertEqual(self.admin.post('/editor/Fixture/api/'+path,json={}).status_code,404)
        self.assertEqual(self.admin.get(self.base+'/import-plans').status_code,405)
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture')),[])

    def test_second_import_batch_veto_rolls_back_new_units_and_retries_once(self):
        rows = [{'id': str(index), 'text': 'Original'} for index in range(10001)]
        self.source.write_text(json.dumps({'entries': rows}), encoding='utf-8')
        self.assertEqual(self.apply(self.preview()).status_code, 200)
        changed = [{'id': 'new', 'text': 'New source'}] + [{**row, 'text': 'Changed'} for row in rows]
        changed[-1]['text'] = 'Last change'
        self.source.write_text(json.dumps({'entries': changed}), encoding='utf-8')
        plan = self.preview()
        with self.runtime.edit_work() as work:
            baseline = tuple(work.connection.execute('SELECT * FROM document_baselines WHERE document_id=?', (plan['document_id'],)).fetchone())
        def veto_last(event):
            if event['source'] == 'Last change':
                raise EditError('invalid', 'Last edit vetoed')

        with patch.object(self.runtime.edits, 'validate', new=veto_last):
            rejected = self.apply(plan)
        self.assertEqual(rejected.status_code, 400)
        self.assertIn('Last edit vetoed', rejected.json['error'])
        unchanged = self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))
        self.assertEqual(len(unchanged), 10001)
        self.assertTrue(all(row['source_text'] == 'Original' and row['revision'] == 0 for row in unchanged))
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 0)
            for table in ('edit_operations', 'edit_outbox'):
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 0)
            self.assertEqual(tuple(work.connection.execute('SELECT * FROM document_baselines WHERE document_id=?', (plan['document_id'],)).fetchone()), baseline)
            self.assertIsNone(work.connection.execute('SELECT applied_result FROM document_import_plans WHERE id=?', (plan['id'],)).fetchone()[0])
        choices = {change['key']: 'import' for change in plan['changes']}
        saved = self.admin.post(self.base+'/import-plans/'+plan['id']+'/apply', json={'choices': choices})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json['operation_id'], plan['id'])
        self.assertEqual(len(saved.json['entries']), 10001)
        replay = self.admin.post(self.base+'/import-plans/'+plan['id']+'/apply', json={'choices': choices})
        self.assertEqual(replay.json, saved.json)
        current = self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))
        self.assertEqual(len(current), 10002)
        self.assertEqual(sum(row['source_text'] == 'Changed' and row['revision'] == 1 for row in current), 10000)
        self.assertEqual((current[-1]['source_text'], current[-1]['revision']), ('Last change', 1))
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 10001)

    def test_current_languages_and_import_decisions_reject_stale_plans(self):
        plan = self.preview()
        FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture',{'target_locale':'de'})
        self.assertEqual(self.apply(plan).status_code,409)
        fresh = self.preview()
        self.assertEqual(self.apply(fresh,'keep').status_code,200)
        # Choosing keep changes no entry revision but still invalidates older plans.
        FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture',{'target_locale':'pl'})
        self.assertEqual(self.apply(plan).status_code,409)
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture')),[])

    def test_locale_change_during_parse_rejects_preview(self):
        original = self.runtime.templates.registry.parse
        def changed(*args,**kwargs):
            parsed = original(*args,**kwargs)
            FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture',{'target_locale':'de'})
            return parsed
        with patch.object(self.runtime.templates.registry,'parse',side_effect=changed):
            response = self.admin.post(self.base+'/import-plans',json={'source_key':'a.json'})
        self.assertEqual(response.status_code,409,response.json)
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture')),[])

    def test_member_guest_and_revocation_preserve_existing_import_policy(self):
        fixture.set_guest_policy('Fixture',allow_guest_edit=True)
        plan = self.preview(client=self.guest)
        self.assertEqual(self.apply(plan,client=self.guest).status_code,200)
        self.write('Changed')
        for client in (self.member,self.guest):
            plan = self.preview(client=client)
            self.assertEqual(self.apply(plan,client=client).status_code,403)
            self.assertEqual(self.apply(plan,'keep',client=client).status_code,200)
        self.write('Next')
        plan = self.preview(client=self.guest)
        fixture.set_guest_policy('Fixture',allow_guest_edit=False)
        self.assertEqual(self.apply(plan,'keep',client=self.guest).status_code,401)
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture'))[0]['source_text'],'Hello')

    def test_revocation_during_file_read_never_creates_plan(self):
        original = self.runtime.transfers._files
        def revoked(*args):
            value = original(*args)
            fixture.set_guest_policy('Fixture',allow_guest_edit=False)
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute('DELETE FROM translator_project_access WHERE user_id=2')
                work.commit()
            return value
        with patch.object(self.runtime.transfers,'_files',side_effect=revoked):
            response = self.member.post(self.base+'/import-plans',json={'source_key':'a.json'})
        self.assertEqual(response.status_code,403,response.json)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM document_import_plans').fetchone()[0],0)

    def test_storage_and_invalidation_failures_are_not_false_success_or_false_failure(self):
        with patch.object(self.runtime.transfers,'_files',side_effect=OSError('C:/private/secret-path')):
            result = self.sync([{'source_key':'a.json'}])
        self.assertEqual(result.json['results'][0]['code'],'unavailable')
        self.assertNotIn('secret-path',result.get_data(as_text=True))
        plan = self.preview()
        with patch.object(self.runtime.document_imports,'invalidate',side_effect=OSError('offline')):
            response = self.apply(plan)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.apply(plan).json,response.json)

    def test_concurrent_replay_commits_one_set_of_entries(self):
        plan = self.preview()
        service = self.runtime.document_imports
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(service.apply,Actor(1),self.project,plan['id'],{'choices':{'one':'import'}}) for _ in range(2)]
            values = [future.result(timeout=10) for future in futures]
        self.assertEqual(values[0],values[1])
        self.assertEqual(len(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture'))),1)

    def test_ambiguous_recipe_is_explicit_and_failure_does_not_expose_plugin_details(self):
        from scriptneko.adapters.format_files import GenericFileTemplate
        from scriptneko.formats import FormatError
        recipe = self.runtime.templates.get_template('fixture').recipe | {'name':'second'}
        self.runtime.templates.register_template('second',GenericFileTemplate(recipe))
        FixtureData(self.runtime.paths.database).patch_project_metadata('Fixture',{'templates':['fixture','second']})
        result = self.admin.post(self.base+'/import-plans',json={'source_key':'a.json'})
        self.assertEqual(result.status_code,400)
        self.assertEqual(set(result.json['current']['recipes']),{'fixture','second'})
        plan = self.preview(source_key='a.json',recipe_name='second')
        self.assertEqual(self.apply(plan).status_code,200)
        with patch.object(self.runtime.transfers,'preview',side_effect=FormatError('plugin','private token','private path')):
            result = self.admin.post(self.base+'/import-plans',json={'source_key':'a.json'})
        self.assertEqual(result.status_code,400)
        self.assertNotIn('private',result.get_data(as_text=True))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
