"""Assistant HTTP boundaries with disposable credentials and a fake provider."""
from functools import partial
from uuid import uuid4

import test_plugin_app as fixture
from test_ai_assistant import Provider
from scriptneko.adapters.persistence.ai_assistant import AiAssistantWork
from scriptneko.services.ai_assistant import AiAssistant


class AiAssistantHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.pid,_=fixture.document('Fixture','assistant-http.json')
        self.enabled=True
        self.provider=Provider()
        self.service=AiAssistant(partial(AiAssistantWork,self.runtime.paths.database),self.runtime.project_configuration,
            self.provider,lambda:self.enabled)
        self.runtime.ai_assistant=self.service
        self.client=self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.base='/api/v1/projects/'+self.pid+'/ai-assistant'

    def body(self):
        return dict(operation_id=uuid4().hex,message='What is the current project status?',provider='fixture',model='',confirm_cost=True)

    def test_disabled_config_is_readable_but_paid_admission_is_rejected(self):
        self.enabled=False
        response=self.client.get(self.base+'/config')
        self.assertEqual(response.status_code,200)
        self.assertFalse(response.json['enabled'])
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        response=self.client.post(self.base+'/turns',json=self.body())
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.json['code'],'disabled')
        self.assertEqual(self.provider.calls,[])

    def test_cost_approval_follows_only_the_current_authenticated_login(self):
        self.assertFalse(self.client.get(self.base+'/config').json['cost_approved'])
        rejected = self.client.post(self.base+'/turns',json=self.body()|{'confirm_cost':False})
        self.assertEqual(rejected.status_code,409)
        self.assertFalse(self.client.get(self.base+'/config').json['cost_approved'])
        accepted = self.client.post(self.base+'/turns',json=self.body())
        self.assertEqual(accepted.status_code,200,accepted.json)
        self.assertTrue(self.client.get(self.base+'/config').json['cost_approved'])
        # A different browser login to the same account must ask independently.
        second=self.runtime.app.test_client()
        fixture.authenticate(second)
        self.assertFalse(second.get(self.base+'/config').json['cost_approved'])
        self.assertTrue(self.client.get(self.base+'/config').json['cost_approved'])
        # Even if an old presentation field survives a token replacement it
        # cannot grant consent to the fresh login.
        with self.client.session_transaction() as saved:
            old=saved['ai_chat_cost_approval']
        fixture.authenticate(self.client)
        with self.client.session_transaction() as saved:
            saved['ai_chat_cost_approval']=old
        self.assertFalse(self.client.get(self.base+'/config').json['cost_approved'])
        self.assertEqual(self.provider.calls,[])

    def test_disabled_admission_does_not_grant_session_cost_approval(self):
        self.enabled=False
        self.assertEqual(self.client.post(self.base+'/turns',json=self.body()).status_code,503)
        self.assertFalse(self.client.get(self.base+'/config').json['cost_approved'])
        self.assertEqual(self.provider.calls,[])

    def test_current_admin_before_body_and_csrf_before_admission(self):
        guest=self.runtime.app.test_client()
        self.assertEqual(guest.get(self.base+'/config').status_code,401)
        member=self.runtime.app.test_client();fixture.authenticate(member,admin=False)
        self.runtime.projects.assign(1,self.pid,2,roles=['translator'])
        response=member.post(self.base+'/turns',data='{broken',content_type='application/json')
        self.assertEqual(response.status_code,403)
        response=self.client.post(self.base+'/turns',json=self.body(),headers={'X-CSRF-Token':'wrong'})
        self.assertEqual(response.status_code,403)
        self.assertEqual(self.provider.calls,[])

    def test_commands_queries_and_body_are_strictly_bounded(self):
        for path in ['/config?actor_id=2','/turns?limit=10&limit=10','/turns?offset=-1','/turns?limit=100']:
            self.assertEqual(self.client.get(self.base+path).status_code,400)
        self.assertEqual(self.client.post(self.base+'/turns',json=self.body()|{'actor_id':2}).status_code,400)
        self.assertEqual(self.client.post(self.base+'/turns',data='x'*65537,content_type='application/json').status_code,413)
        self.assertEqual(self.provider.calls,[])

    def test_replay_cancel_and_private_owner_boundary(self):
        body=self.body()
        response=self.client.post(self.base+'/turns',json=body)
        self.assertEqual(response.status_code,200,response.json)
        turn=response.json['turn']
        self.assertEqual(self.client.post(self.base+'/turns',json=body).json['turn']['id'],turn['id'])
        other=self.runtime.app.test_client()
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2")
            work.commit()
        fixture.authenticate(other,admin=False)
        self.assertEqual(other.get(self.base+'/turns/'+turn['id']).status_code,404)
        self.assertEqual(other.get(self.base+'/turns').json['items'],[])
        self.assertEqual(self.client.post(self.base+'/turns/'+turn['id']+'/cancel',json={'operation_id':uuid4().hex}).status_code,200)
        self.assertEqual(self.client.get(self.base+'/turns/'+turn['id']).json['turn']['state'],'cancelled')

    def test_private_clear_keeps_admission_tombstone(self):
        body=self.body()
        turn=self.client.post(self.base+'/turns',json=body).json['turn']
        self.client.post(self.base+'/turns/'+turn['id']+'/cancel',json={'operation_id':uuid4().hex})
        response=self.client.post(self.base+'/history/clear',json={'operation_id':uuid4().hex})
        self.assertEqual(response.json['deleted'],1)
        response=self.client.post(self.base+'/turns',json=body)
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json['code'],'operation_retired')
        self.assertEqual(self.provider.calls,[])

    def test_retired_proposal_route_cannot_create_or_apply_ai_team_changes(self):
        response=self.client.post(self.base+'/turns/'+uuid4().hex+'/proposals',json={'operation_id':uuid4().hex})
        self.assertEqual(response.status_code,404)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_team_runs WHERE project_id=?',(self.pid,)).fetchone()[0],0)
        self.assertEqual(self.provider.calls,[])
