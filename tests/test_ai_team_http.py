"""Browser team workflow contracts on a disposable app, with no paid calls."""
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.domain.ai_team import defaults
from scriptneko.services.edits import Actor, Edit


class AiTeamHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin = self.app.test_client()
        fixture.authenticate(self.admin)
        self.member = self.app.test_client()
        fixture.authenticate(self.member,admin=False)
        self.project,self.document = fixture.document('Fixture','http-team.json')
        self.runtime.editing.import_units(Actor(1),self.project,self.document,
            [dict(unit_id='one',source_text='Good morning!',target_text='Dzień dobry!')])
        with self.runtime.edit_work() as work:
            self.entry = dict(work.connection.execute('SELECT * FROM translator_editor_entries WHERE document_id=?',(self.document,)).fetchone())
        self.base = '/api/v1/projects/' + self.project + '/ai-team'
        self.runtime.ai_team.provider_plan = lambda saved,context:dict(roles={
            role:dict(provider='fixture',model='cached',version='1',implementation_hash='a'*64,settings={'model':'cached'})
            for role,row in saved['roles'].items() if row['enabled']},timeout=1,
            technical_prompt='Exact IDs.',default_project_prompt='Translate accurately.')

    def proposal(self):
        result = self.runtime.ai_team.external_submit(Actor(1),self.project,dict(
            kind='dialogues',document_id=self.document,role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(entry_id=self.entry['id'],expected_revision=self.entry['revision'],
                            target_text='Dobrego ranka!',rationale='A softer greeting.')]))
        detail = self.admin.get(self.base+'/runs/'+result['run']['id'])
        self.assertEqual(detail.status_code,200,detail.json)
        return result['run'],detail.json['proposals'][0]

    def test_current_membership_and_admin_capabilities(self):
        self.assertEqual(self.app.test_client().get(self.base+'/config').status_code,401)
        self.assertEqual(self.member.get(self.base+'/config').status_code,404)
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        response = self.member.get(self.base+'/config')
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(response.json['can_configure'])
        self.assertFalse(response.json['can_start'])
        self.assertIn('providers',response.json)
        self.runtime.projects.assign(1,self.project,2,remove=True)
        self.assertEqual(self.member.get(self.base+'/runs').status_code,404)

    def test_prebody_authority_and_csrf_reject_without_decoding(self):
        anonymous = self.app.test_client()
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        with patch('flask.Request.get_json',side_effect=AssertionError('Body decoded before authorization')):
            response = anonymous.post(self.base+'/runs',data='{',content_type='application/json')
            self.assertEqual(response.status_code,401)
            response = self.member.patch(self.base+'/config',data='{',content_type='application/json')
            self.assertEqual(response.status_code,403)
            response = self.admin.post(self.base+'/runs',data='{',content_type='application/json',headers={'X-CSRF-Token':'invalid'})
            self.assertEqual(response.status_code,403)

    def test_strict_commands_configuration_cas_and_cost_confirmation(self):
        read = self.admin.get(self.base+'/config').json
        body = dict(revision=read['revision'],settings=defaults()|{'enabled':True},operation_id=uuid4().hex)
        wrong = self.admin.patch(self.base+'/config',json=dict(body,auto_accept=True))
        self.assertEqual(wrong.status_code,400,wrong.json)
        saved = self.admin.patch(self.base+'/config',json=body)
        self.assertEqual(saved.status_code,200,saved.json)
        self.assertTrue(saved.json['can_configure'])
        self.assertTrue(saved.json['can_start'])
        self.assertEqual(self.admin.patch(self.base+'/config',json=body).json,saved.json)
        stale = self.admin.patch(self.base+'/config',json=dict(body,operation_id=uuid4().hex))
        self.assertEqual(stale.status_code,409)
        start = dict(kind='dialogues',document_id=self.document,entry_ids=[self.entry['id']],config_revision=saved.json['revision'],
            operation_id=uuid4().hex,confirm_cost=False)
        self.assertEqual(self.admin.post(self.base+'/runs',json=start).status_code,409)
        start['confirm_cost'] = True
        result = self.admin.post(self.base+'/runs',json=start)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.admin.post(self.base+'/runs',json=start).json,result.json)
        self.assertEqual(self.admin.get(self.base+'/runs?limit=51').status_code,400)
        self.assertEqual(self.admin.get(self.base+'/runs?limit=1&limit=2').status_code,400)
        self.assertEqual(self.admin.get(self.base+'/runs?unknown=1').status_code,400)

    def test_external_ai_decision_creates_exactly_one_canonical_history_record(self):
        body = dict(kind='dialogues',document_id=self.document,role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(entry_id=self.entry['id'],expected_revision=self.entry['revision'],target_text='Dobrego ranka!',rationale='A softer greeting.')])
        result = self.runtime.ai_team.external_submit(Actor(1),self.project,body)
        self.assertEqual(self.runtime.ai_team.external_submit(Actor(1),self.project,body),result)
        detail = self.admin.get(self.base+'/runs/'+result['run']['id']).json
        proposal = detail['proposals'][0]
        self.assertEqual(proposal['execution']['outcome'],'applied')
        self.assertIsNone(proposal['accepted_by'])
        self.assertNotIn('can_accept',proposal)
        self.assertNotIn('can_decide',proposal)
        self.assertEqual(fixture.stored_entry(self.entry['id'])['target_text'],'Dobrego ranka!')
        self.assertEqual(fixture.stored_entry(self.entry['id'])['entry_status'],'edited')
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE operation_id=?',(proposal['execution']['operation_id'],)).fetchone()[0],1)
        self.assertEqual(detail['run']['state'],'completed')

    def test_removed_manual_decision_route_cannot_overwrite_a_newer_edit_and_tasks_use_canonical_forum(self):
        _,proposal = self.proposal()
        current=fixture.stored_entry(self.entry['id'])
        self.runtime.edits.apply(Actor(1),[Edit(self.project,self.document,self.entry['id'],current['revision'],{'target_text':'Human revision'})],uuid4().hex)
        body = dict(decision='accept',expected_revision=proposal['revision'],
            expected_entry_revision=proposal['base_revision'],operation_id=uuid4().hex)
        response = self.admin.post(self.base+'/proposals/'+proposal['id']+'/decision',json=body)
        self.assertEqual(response.status_code,404)
        self.assertEqual(fixture.stored_entry(self.entry['id'])['target_text'],'Human revision')
        command = dict(operation_id=uuid4().hex)
        task = self.admin.post(self.base+'/proposals/'+proposal['id']+'/task',json=command)
        self.assertEqual(task.status_code,200,task.json)
        self.assertEqual(self.admin.post(self.base+'/proposals/'+proposal['id']+'/task',json=command).json,task.json)
        detail = self.admin.get('/api/v1/projects/'+self.project+'/tasks/'+str(task.json['task_id']))
        self.assertEqual(detail.status_code,200)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_team_task_origins WHERE task_id=?',(task.json['task_id'],)).fetchone()[0],1)

    def test_unknown_length_chunked_body_is_bounded_after_authorization(self):
        data = '{"padding":"' + 'x'*(2*1024*1024) + '"}'
        overrides = {'CONTENT_LENGTH':'','wsgi.input_terminated':True}
        rejected = self.admin.post(self.base+'/runs',data=data,content_type='application/json',environ_overrides=overrides)
        self.assertEqual(rejected.status_code,413)
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        with patch('flask.Request.get_json',side_effect=AssertionError('Unauthorized body was decoded')):
            denied = self.member.post(self.base+'/runs',data=data,content_type='application/json',environ_overrides=overrides)
        self.assertEqual(denied.status_code,403)
