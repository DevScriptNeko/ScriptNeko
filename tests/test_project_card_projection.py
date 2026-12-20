"""Actual project-card counters; private disposable local/team workspaces."""
import json
from pathlib import Path
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from fixture_data import insert_entry, insert_task


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.runtime.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin, self.member = [self.runtime.app.test_client() for _ in range(2)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = fixture.project_id()
        self.runtime.projects.assign(1, self.project, 2, roles=['translator'])

    def snapshot(self, member=False):
        response = (self.member if member else self.admin).get('/api/v1/dashboard')
        self.assertEqual(response.status_code, 200)
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/dashboard.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/Dashboard','components':document['components']}).validate(response.json)
        return response.json

    def test_empty_counts_remain_zero_without_making_a_project_complete(self):
        progress = self.snapshot()['projects'][self.project]['progress']
        self.assertEqual(progress, {
            'translation':{'done':0,'total':0,'percent':0,'status':'pending'},
            'review':{'done':0,'total':0,'percent':0},
            'tasks':{'done':0,'total':0,'percent':0}})

    def seed_progress(self, folder, project):
        with fixture.data().connection() as conn:
            for index, status in enumerate(('untranslated','translated','edited','approved')):
                insert_entry(conn, folder, 'editor-only.json', unit_id='stage-'+str(index),
                             source_text='SECRET dialogue source',target_text='SECRET translated text',entry_status=status)
            for status, assigned_to in (('todo',2),('in_progress',1),('resolved',None)):
                insert_task(conn,project,title='SECRET task title',body='SECRET task body',status=status,
                            assigned_to=assigned_to,assign_everyone=0,created_by=1)

    def test_review_counts_stage_evidence_and_tasks_match_current_readable_scope(self):
        self.seed_progress('Fixture',self.project)
        for client in (self.admin,self.member):
            project = client.get('/api/v1/dashboard').json['projects'][self.project]
            self.assertEqual(project['progress']['review'],{'done':2,'total':4,'percent':50})
            self.assertEqual(project['progress']['tasks'],{'done':1,'total':3,'percent':33})
            tasks = client.get('/api/v1/projects/'+self.project+'/tasks').json
            self.assertEqual(tasks['counts']['total'],project['progress']['tasks']['total'])
            self.assertEqual(tasks['counts']['open_count'],2)
            self.assertNotIn('SECRET',json.dumps(project))
        # A saved target is not evidence of review; a changed stage is.
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_editor_entries SET entry_status='translated' WHERE entry_status='approved'")
            conn.execute("UPDATE translator_tasks SET status='resolved' WHERE status='todo'")
        progress = self.snapshot()['projects'][self.project]['progress']
        self.assertEqual(progress['review'],{'done':1,'total':4,'percent':25})
        self.assertEqual(progress['tasks'],{'done':2,'total':3,'percent':67})

    def test_private_retired_and_revoked_projects_do_not_contribute_to_member_cards(self):
        self.seed_progress('Fixture',self.project)
        hidden = self.runtime.projects.create(1,{'folder':'HiddenCard','name':'Hidden secret','templates':['fixture']})
        self.seed_progress('HiddenCard',hidden['id'])
        current = self.snapshot(member=True)
        self.assertEqual(set(current['projects']),{self.project})
        self.assertEqual(current['projects'][self.project]['progress']['tasks']['total'],3)
        self.assertEqual(current['projects'][self.project]['progress']['translation'],
                         {'done':4,'total':4,'percent':100,'status':'completed'})
        self.assertNotIn('Hidden secret',json.dumps(current))
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(hidden['id'],{'status':'draft'})
            work.connection.execute('UPDATE projects SET metadata=NULL WHERE id=?',(hidden['id'],))
            work.commit()
        self.assertNotIn(hidden['id'],self.snapshot()['projects'])
        self.runtime.projects.assign(1,self.project,2,remove=True)
        self.assertEqual(self.snapshot(member=True)['projects'],{})

    def test_saved_content_matches_catalogue_for_partial_blank_equal_and_missing_targets(self):
        root = self.runtime.paths.projects / 'Fixture'
        (root / 'saved.json').write_text('{"entries":[{"id":"one","text":"Source"}]}')
        (root / 'unimported.json').write_text('{"entries":[{"id":"one","text":"Not imported"}]}')
        with fixture.data().connection() as conn:
            for index, target in enumerate(('SECRET translation','SECRET source','',None,'   ')):
                insert_entry(conn,'Fixture','saved.json',unit_id=str(index),
                             source_text='SECRET source',target_text=target,entry_status='untranslated')
            insert_entry(conn,'Fixture','missing.json',unit_id='missing',
                         source_text='SECRET source',target_text='SECRET translation',entry_status='untranslated')
            before = list(conn.iterdump())
        for client in (self.admin,self.member):
            catalogue = client.get('/api/v1/projects/'+self.project+'/files')
            self.assertEqual(catalogue.status_code,200)
            rows = {row['file_key']:row for row in catalogue.json['files']}
            self.assertTrue(rows['missing.json']['missing'])
            self.assertEqual(rows['unimported.json']['entry_count'],0)
            self.assertEqual(rows['saved.json']['translated_count'],2)
            project = client.get('/api/v1/dashboard').json['projects'][self.project]
            self.assertEqual(project['progress']['translation'],
                             {'done':3,'total':6,'percent':50,'status':'pending'})
            self.assertEqual(project['progress']['translation']['done'],
                             sum(row['translated_count'] for row in rows.values()))
            self.assertEqual(project['progress']['translation']['total'],
                             sum(row['entry_count'] for row in rows.values()))
            self.assertEqual(project['progress']['review'],{'done':0,'total':6,'percent':0})
            self.assertNotIn('SECRET',json.dumps(project))
        with fixture.data().connection() as conn:
            self.assertEqual(list(conn.iterdump()),before)

    def test_saved_content_completion_and_real_job_activity_remain_independent(self):
        path = self.runtime.paths.projects / 'Fixture/content.json'
        path.write_text('{"entries":[{"id":"one","text":"Hello"},{"id":"two","text":"World"}]}')
        with fixture.data().connection() as conn:
            for unit, source, target in (('one','Hello','Cześć'),('two','World','Świat')):
                insert_entry(conn,'Fixture','content.json',unit_id=unit,source_text=source,target_text=target)
        def meter():
            return self.snapshot()['projects'][self.project]['progress']['translation']
        self.assertEqual(meter(),{'done':2,'total':2,'percent':100,'status':'completed'})
        job = self.runtime.jobs.create_file(self.project,'content.json',{},'fixture',1)
        self.assertEqual(job['progress'],0)
        # Queueing an actual job changes activity, never the saved-content ratio.
        self.assertEqual(meter(),{'done':2,'total':2,'percent':100,'status':'processing'})
        fixture.data().patch_project_metadata('Fixture',{'status':'paused'})
        self.assertEqual(meter(),{'done':2,'total':2,'percent':100,'status':'paused'})
        fixture.data().patch_project_metadata('Fixture',{'status':'active'})
        for state, expected in (('paused','paused'),('cancelled','completed'),('completed','completed')):
            with fixture.data().connection() as conn:
                conn.execute('UPDATE translation_jobs SET state=? WHERE id=?',(state,job['id']))
            self.assertEqual(meter(),{'done':2,'total':2,'percent':100,'status':expected})
        # A completed job cannot turn an unchanged source copy into a translation.
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_editor_entries SET target_text=source_text WHERE unit_id='two'")
        self.assertEqual(meter(),{'done':1,'total':2,'percent':50,'status':'pending'})
        # A missing disk file cannot suppress saved evidence or a real active job.
        path.unlink()
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translation_jobs SET state='running' WHERE id=?",(job['id'],))
        self.assertEqual(meter(),{'done':1,'total':2,'percent':50,'status':'processing'})

    def test_saved_content_uses_one_authorized_aggregate_as_documents_grow(self):
        from scriptneko.adapters.persistence.dashboard import DashboardRepository
        hidden = self.runtime.projects.create(1,{'folder':'HiddenCounts','name':'Hidden','templates':['fixture']})
        with fixture.data().connection() as conn:
            insert_entry(conn,'HiddenCounts','secret.json',unit_id='hidden',
                         source_text='PRIVATE source',target_text='PRIVATE target')
            for count in (4,40):
                for index in range(count):
                    insert_entry(conn,'Fixture',f'bulk-{count}-{index}.json',unit_id='one',
                                 source_text='SECRET source',target_text='SECRET target')
                queries = []
                conn.set_trace_callback(queries.append)
                result = DashboardRepository(conn).progress(2)
                conn.set_trace_callback(None)
                self.assertEqual(len(queries),1,'Content aggregation added per-document queries')
                self.assertEqual(set(result),{self.project})
                self.assertNotIn(hidden['id'],result)
                self.assertEqual(result[self.project]['translation'],
                                 {'done':4 if count==4 else 44,'total':4 if count==4 else 44})
                self.assertNotIn('SECRET',json.dumps(result))

    def test_member_page_uses_same_authorized_snapshot_and_shared_card_template(self):
        self.seed_progress('Fixture',self.project)
        response = self.member.get('/my-projects')
        self.assertEqual(response.status_code,200)
        text = response.get_data(as_text=True)
        self.assertIn('data-project-id="'+self.project+'"',text)
        for kind in ('translation','review','tasks'):
            self.assertIn('data-project-meter="'+kind+'"',text)
        self.assertIn('50%',text)
        self.assertIn('33%',text)
        self.assertNotIn('SECRET',text)
        self.assertIn('member-projects.js',text)
        self.assertNotIn('data-project-action="start"',text)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
