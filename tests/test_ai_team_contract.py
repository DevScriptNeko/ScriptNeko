"""Published JSON contracts validate real service projections and provenance."""
import json
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.domain.ai_team import defaults
from scriptneko.services.edits import Actor, Edit


class AiTeamContractTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project, self.document = fixture.document('Fixture', 'contract-team.json')
        self.runtime.editing.import_units(Actor(1), self.project, self.document,
            [dict(unit_id='one',source_text='Hello {name}!',target_text='Hello {name}!')])
        with self.runtime.edit_work() as work:
            self.entry = dict(work.connection.execute('SELECT * FROM translator_editor_entries WHERE document_id=?',(self.document,)).fetchone())
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.schemas = json.loads(Path('schemas/ai-team.openapi.json').read_text(encoding='utf8'))['components']['schemas']
        self.base = '/api/v1/projects/' + self.project + '/ai-team'

    def validate(self, name, value):
        schema = dict(self.schemas[name],components=dict(schemas=self.schemas))
        Draft202012Validator(schema).validate(value)

    def submit(self, target):
        return self.runtime.ai_team.external_submit(Actor(1),self.project,dict(
            kind='dialogues',document_id=self.document,role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(entry_id=self.entry['id'],expected_revision=self.entry['revision'],target_text=target,rationale='A review.')]))['run']

    def start(self, ids):
        self.runtime.ai_team.provider_plan = lambda saved,context: dict(
            roles={role:dict(provider='fixture',model='cached',version='1',implementation_hash='a'*64,
                            settings={'private_marker':'not-public-provider-configuration'})
                   for role,row in saved['roles'].items() if row['enabled']},
            timeout=1,technical_prompt='Exact IDs.',default_project_prompt='Translate accurately.')
        configured = self.runtime.ai_team.configuration(1,self.project)
        configured = self.runtime.ai_team.configure(1,self.project,dict(revision=configured['revision'],
            operation_id=uuid4().hex,settings=defaults()|{'enabled':True}))
        return self.runtime.ai_team.start(1,self.project,dict(kind='dialogues',document_id=self.document,
            entry_ids=ids,config_revision=configured['revision'],operation_id=uuid4().hex,confirm_cost=True))['run']

    def test_full_frozen_scope_is_available_before_results_and_after_failure_or_later_edits(self):
        self.runtime.editing.import_units(Actor(1),self.project,self.document,
            [dict(unit_id='two',source_text='Welcome!',target_text='Witaj!'),
             dict(unit_id='three',source_text='Farewell!',target_text='Do widzenia!')])
        with self.runtime.edit_work() as work:
            rows = [dict(row) for row in work.connection.execute(
                'SELECT id,unit_id,speaker,source_text,target_text,revision FROM translator_editor_entries WHERE document_id=? ORDER BY id',
                (self.document,))]
        # Deliberately retain selected order and leave one document row outside the run.
        selected = [rows[2],rows[0]]
        expected = [dict(row,speaker=row['speaker'] or '') for row in selected]
        run = self.start([row['id'] for row in selected])
        before = self.client.get(self.base+'/runs/'+run['id']).json
        self.validate('Detail',before)
        self.assertEqual(before['run']['state'],'queued')
        self.assertEqual(before['entries'],expected)
        self.assertEqual(before['proposals'],[])
        self.assertEqual(before['attempts'],[])
        self.assertNotIn('not-public-provider-configuration',json.dumps(before))
        self.assertNotIn('snapshot',before['run'])
        self.assertNotIn('context',before)
        attempt = self.runtime.ai_team.claim('fixture-owner')
        self.runtime.ai_team.fail_attempt(run['id'],attempt['attempt']['id'],'fixture-owner','provider')
        self.runtime.edits.apply(Actor(1),[Edit(self.project,self.document,selected[0]['id'],
            selected[0]['revision'],{'target_text':'A later human edit'})],uuid4().hex)
        after = self.client.get(self.base+'/runs/'+run['id']).json
        self.validate('Detail',after)
        self.assertEqual(after['run']['state'],'failed')
        self.assertEqual(after['entries'],expected)
        self.assertEqual(after['proposals'],[])
        self.assertEqual(fixture.stored_entry(selected[0]['id'])['target_text'],'A later human edit')

    def test_frozen_scope_uses_current_membership_and_project_isolation(self):
        run = self.start([self.entry['id']])
        path = self.base+'/runs/'+run['id']
        self.assertEqual(self.runtime.app.test_client().get(path).status_code,401)
        member = self.runtime.app.test_client()
        fixture.authenticate(member,admin=False)
        self.assertEqual(member.get(path).status_code,404)
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        visible = member.get(path)
        self.assertEqual(visible.status_code,200)
        self.validate('Detail',visible.json)
        self.assertEqual([row['id'] for row in visible.json['entries']],[self.entry['id']])
        other = self.runtime.projects.create(1,dict(folder='OtherContract',name='Other fixture',templates=[]))['id']
        self.assertEqual(self.client.get('/api/v1/projects/'+other+'/ai-team/runs/'+run['id']).status_code,404)
        self.runtime.projects.assign(1,self.project,2,remove=True)
        self.assertEqual(member.get(path).status_code,404)

    def test_configuration_and_paged_run_contracts_use_current_actual_capabilities(self):
        self.validate('Configuration',self.client.get(self.base + '/config').json)
        self.submit('Witaj {name}!')
        self.validate('RunPage',self.client.get(self.base + '/runs').json)

    def test_qa_and_autonomous_outcomes_fit_the_read_only_detail_contract(self):
        run = self.submit('Hello {name}!')
        result = self.client.get(self.base + '/runs/' + run['id']).json
        self.validate('Detail',result)
        proposal = result['proposals'][0]
        self.assertTrue(any(issue['severity']=='info' for issue in proposal['diagnostics']))
        self.assertEqual(result['run']['state'],'completed')
        self.assertEqual(proposal['execution']['outcome'],'unchanged')
        self.assertEqual(proposal['unit_id'],'one')
        self.assertEqual(result['entries'][0]['target_text'],'Hello {name}!')
        self.assertEqual(result['entries'][0]['source_text'],'Hello {name}!')
        self.assertNotIn('can_accept',proposal)
        self.assertNotIn('can_decide',proposal)
        removed = self.client.post(self.base+'/proposals/'+proposal['id']+'/decision',json=dict(
            decision='accept',expected_revision=proposal['revision'],expected_entry_revision=proposal['base_revision'],operation_id=uuid4().hex))
        self.assertEqual(removed.status_code,404)

    def test_task_origin_is_visible_in_canonical_task_and_mcp_projection(self):
        run = self.submit('Witaj {name}!')
        proposal = self.runtime.ai_team.read(1,self.project,run['id'])['proposals'][0]
        response = self.client.post(self.base+'/proposals/'+proposal['id']+'/task',json=dict(operation_id=uuid4().hex))
        self.assertEqual(response.status_code,200,response.json)
        self.validate('TaskResult',response.json)
        task = self.runtime.tasks.read(Actor(1),self.project,response.json['task_id'])['task']
        self.assertEqual(task['ai_origin']['proposal_id'],proposal['id'])
        self.assertEqual(task['creator_username'],fixture.credential_user(1)['username'])
        from scriptneko.services.mcp_workspace import _task
        self.assertEqual(_task(task)['ai_origin'],task['ai_origin'])

    def test_all_new_openapi_and_mcp_schemas_are_valid_strict_objects(self):
        for schema in self.schemas.values():
            Draft202012Validator.check_schema(schema)
            self.assertFalse(schema.get('additionalProperties',False))
        for tool in self.runtime.mcp_ai_team.tools:
            Draft202012Validator.check_schema(tool['inputSchema'])
            self.assertFalse(tool['inputSchema']['additionalProperties'])
            if 'outputSchema' in tool:
                Draft202012Validator.check_schema(tool['outputSchema'])
