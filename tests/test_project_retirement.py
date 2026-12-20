"""Retiring a project uses synthetic storage, real sessions and durable jobs."""
from fixture_data import fixture_project_id, fixture_source

import json
from unittest.mock import patch
import test_plugin_app as fixture


class Scenarios:
    def setUp(self):
        self.app=fixture.application.app; self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.runtime=fixture.application._get_current_object()
        self.admin=self.app.test_client(); self.member=self.app.test_client()
        fixture.authenticate(self.admin); fixture.authenticate(self.member,admin=False)
        self.folder=self.runtime.paths.projects/'Fixture'
        (self.folder/'a.json').write_text(json.dumps({'entries':[{'id':'one','text':'Hello'}]}))
        fixture.data().grant(2,'Fixture',1)
        self.url=fixture.project_member_url(self.admin,'Fixture',2).split('/members/')[0]

    def test_invalid_flag_unknown_folder_and_member_cannot_retire_or_delete_files(self):
        for data in [[],{}, {'delete_folder':'false'}, {'delete_folder':1}, {'delete_folder':None}]:
            self.assertEqual(self.admin.delete(self.url,json=data).status_code,400)
            self.assertIsNotNone(self.runtime.templates.get_project(fixture_project_id(self.runtime, 'Fixture')))
            self.assertTrue((self.folder/'a.json').is_file())
        self.assertEqual(self.member.delete(self.url,json={'delete_folder':True}).status_code,403)
        orphan=self.runtime.paths.projects/'Unregistered'; orphan.mkdir(); (orphan/'keep.txt').write_text('fixture')
        self.assertEqual(self.admin.delete('/api/v1/projects/Unregistered',json={'delete_folder':True}).status_code,404)
        self.assertTrue((orphan/'keep.txt').is_file())

    def test_storage_failure_preserves_catalog_and_grant_then_retry_deletes_only_target(self):
        other=self.runtime.paths.projects/'Other'; other.mkdir(); (other/'keep.txt').write_text('fixture')
        from pathlib import Path
        with patch.object(Path, 'rename', side_effect=PermissionError('synthetic lock')):
            self.assertEqual(self.admin.delete(self.url,json={'delete_folder':True}).status_code,503)
        self.assertIsNotNone(self.runtime.templates.get_project(fixture_project_id(self.runtime, 'Fixture')))
        self.assertTrue(fixture.project_member(2,'Fixture'))
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':True}).status_code,204)
        self.assertFalse(self.folder.exists()); self.assertTrue((other/'keep.txt').is_file())
        self.assertIsNone(self.runtime.templates.get_project(fixture_project_id(self.runtime, 'Fixture')))
        self.assertFalse(fixture.project_member(2,'Fixture'))
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':True}).status_code,404)
        self.assertEqual(self.admin.post('/api/v1/projects',json={'name':'Again','folder':'Fixture'}).status_code,409)

    def test_unfinished_job_blocks_retirement_then_cancel_allows_retaining_files_and_history(self):
        job=self.runtime.jobs.create_file(*fixture_source(self.runtime, self.folder/'a.json'),{'BATCH_SIZE':10},'fixture',1)
        for delete in [False,True]:
            self.assertEqual(self.admin.delete(self.url,json={'delete_folder':delete}).status_code,409)
            self.assertTrue((self.folder/'a.json').exists())
        self.runtime.jobs.control(job['id'],1,'cancel')
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':False}).status_code,204)
        self.assertTrue((self.folder/'a.json').exists())
        self.assertEqual(self.runtime.projects.list(1)['total'],0)
        with fixture.data().connection() as conn:
            self.assertIsNone(conn.execute('SELECT metadata FROM projects WHERE folder=?',('Fixture',)).fetchone()[0])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translation_jobs WHERE id=?',(job['id'],)).fetchone()[0],1)


    def test_versioned_status_policy_validation_and_retired_target(self):
        url = self.url + '/status'
        for client, status in [(self.member,403), (self.app.test_client(),401)]:
            self.assertEqual(client.patch(url,json={'status':'paused'}).status_code,status)
            self.assertEqual(client.delete(self.url,json={'delete_folder':False}).status_code,status)
        for body in [{}, [], {'status':None}, {'status':True}, {'status':'unknown'}, {'status':'paused','folder':'Other'}]:
            self.assertEqual(self.admin.patch(url,json=body).status_code,400)
        self.assertEqual(self.admin.patch(url,json={'status':'paused'},headers={'X-CSRF-Token':'wrong'}).status_code,403)
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':True},headers={'Origin':'https://untrusted.invalid'}).status_code,403)
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':False,'folder':'Other'}).status_code,400)
        for status in ['paused','active','draft']:
            response = self.admin.patch(url,json={'status':status})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json['status'],status)
            self.assertEqual(response.json['id'],self.url.rsplit('/',1)[1])
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':False}).status_code,204)
        self.assertEqual(self.admin.patch(url,json={'status':'active'}).status_code,404)
        for path in ['/project/set_status/Fixture/paused','/project/delete/Fixture']:
            self.assertEqual(self.admin.post(path,json={'delete_folder':False}).status_code,404)
        self.assertNotIn('set_project_status',self.app.view_functions)
        self.assertNotIn('delete_project',self.app.view_functions)

    def test_retirement_sql_failure_retains_grants_roles_storage_and_projection(self):
        fixture.data().assign_roles(2,'Fixture',['editor'])
        key=(fixture.project_id(),'a.json')
        unrelated_key=('f'*32,'b.json')
        self.runtime.dashboard_files.states.update({key:{'status':'pending'},unrelated_key:{'status':'pending'}})
        with fixture.data().connection() as conn:
            conn.execute("CREATE TRIGGER reject_retirement BEFORE DELETE ON translator_project_access BEGIN SELECT RAISE(ABORT, 'synthetic retirement failure'); END")
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':True}).status_code,503)
        self.assertEqual(self.admin.get(self.url).status_code,200)
        self.assertTrue(fixture.project_member(2,'Fixture'))
        self.assertEqual(fixture.data().project_roles(2, 'Fixture'), ['editor'])
        self.assertTrue((self.folder/'a.json').is_file())
        self.assertIn(key,self.runtime.dashboard_files.states)
        with fixture.data().connection() as conn:
            conn.execute('DROP TRIGGER reject_retirement')
        self.assertEqual(self.admin.delete(self.url,json={'delete_folder':False}).status_code,204)
        self.assertNotIn(key,self.runtime.dashboard_files.states)
        self.assertIn(unrelated_key,self.runtime.dashboard_files.states)
        self.assertEqual(fixture.data().project_roles(2, 'Fixture'), [])

    def test_openapi_retirement_request_and_public_status_response(self):
        from pathlib import Path
        from jsonschema import Draft202012Validator
        document=json.loads((Path(__file__).resolve().parents[1]/'schemas/projects.openapi.json').read_text(encoding='utf-8'))
        def validate(name,value):
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':document['components']}).validate(value)
        validate('RetireProject',{'delete_folder':False})
        validate('Project',self.admin.patch(self.url+'/status',json={'status':'paused'}).json)
        response=self.admin.delete(self.url,json={'delete_folder':False})
        self.assertEqual((response.status_code,response.data),(204,b''))


class LocalRetirementTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamRetirementTests(Scenarios,fixture.AppTestCase):
    profile='team'
