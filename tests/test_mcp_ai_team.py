"""Actual MCP transport + OAuth proposal tools; synthetic data and zero paid calls."""
import importlib.util
from io import BytesIO
from threading import local
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
import test_mcp_integration as mcp_fixture
from scriptneko.domain.ai_team import defaults
from scriptneko.services.edits import Actor
from scriptneko.services.ai_team import AiTeam
from scriptneko.adapters.persistence.sqlite import UnitOfWork
from test_project_graphics import png


@unittest.skipUnless(importlib.util.find_spec('mcp') and importlib.util.find_spec('a2wsgi'),'Install the MCP extra')
class McpAiTeamTests(fixture.AppTestCase):
    # Reuse fixture setup/helpers, without inheriting unrelated test methods.
    setUp = mcp_fixture.McpIntegrationTests.setUp
    configure = mcp_fixture.McpIntegrationTests.configure
    authorize = mcp_fixture.McpIntegrationTests.authorize
    rpc = mcp_fixture.McpIntegrationTests.rpc

    def current_entry(self,client,token):
        response = self.rpc(client,token,'get_document_entries',dict(project_id=self.project,document_id=self.document))
        self.assertEqual(response.status_code,200,response.json)
        return response.json['result']['structuredContent']['items'][0]

    def command(self,entry):
        return dict(project_id=self.project,kind='dialogues',document_id=self.document,role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(entry_id=entry['id'],expected_revision=entry['revision'],
                            target_text='Witaj!',rationale='Clearer greeting.')])

    def graphic_decision(self,client,token,*,upload_id=None):
        fixture.set_project_features('Fixture',allow_graphics=True)
        graphic=self.runtime.project_graphics.import_asset(Actor(1),self.project,
            dict(operation_id=uuid4().hex,name='Menu.png',source_text='Start game'),BytesIO(png()),'Menu.png')['graphic']
        response=self.rpc(client,token,'get_ai_team_brief',dict(project_id=self.project,kind='graphics',graphic_ids=[graphic['id']]))
        self.assertEqual(response.status_code,200,response.json)
        evidence=response.json['result']['structuredContent']['graphics'][0]
        if upload_id is None:
            action=dict(name='update_graphic_text',arguments=dict(graphic_id=graphic['id'],locale=evidence['locale'],
                expected_revision=evidence['localization']['revision'],expected_graphic_revision=evidence['graphic_revision'],
                expected_source_version_id=evidence['current_source_version_id'],target_text='Rozpocznij grę'))
        else:
            action=dict(name='upload_graphic_version',arguments=dict(graphic_id=graphic['id'],upload_id=upload_id,
                expected_revision=evidence['graphic_revision'],kind='localized',locale=evidence['locale'],
                source_version_id=evidence['current_source_version_id']))
        command=dict(project_id=self.project,kind='graphics',role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(graphic_id=graphic['id'],expected_snapshot_digest=evidence['digest'],actions=[action],
                rationale='Verified fixture decision.',issues=[],verdict='revise')])
        if upload_id is not None:
            command['graphic_uploads']=[dict(graphic_id=graphic['id'],upload_id=upload_id)]
        return graphic['id'],command

    def test_catalog_brief_and_read_grant_cannot_submit(self):
        client,pair = self.authorize()
        token = pair['access_token']
        tools = self.rpc(client,token).json['result']['tools']
        names = {item['name'] for item in tools}
        self.assertTrue({'get_ai_team_brief','list_ai_team_runs','get_ai_team_run','submit_ai_team_decisions'} <= names)
        self.assertNotIn('accept_ai_team_proposal',names)
        self.assertNotIn('submit_ai_team_proposals',names)
        self.assertNotIn('start_ai_team_run',names)
        submit = next(item for item in tools if item['name']=='submit_ai_team_decisions')
        self.assertFalse(submit['annotations']['readOnlyHint'])
        entry = self.current_entry(client,token)
        with fixture.data().connection() as connection:
            before = tuple(connection.iterdump())
        brief = self.rpc(client,token,'get_ai_team_brief',dict(project_id=self.project,
            kind='dialogues',document_id=self.document,entry_ids=[entry['id']]))
        self.assertEqual(brief.status_code,200,brief.json)
        value = brief.json['result']['structuredContent']
        self.assertEqual(value['entries'][0]['revision'],entry['revision'])
        self.assertNotIn('last_edited_ip',value['entries'][0])
        self.assertNotIn('folder',value['context'])
        rejected = self.rpc(client,token,'submit_ai_team_decisions',self.command(entry)).json['result']
        self.assertTrue(rejected['isError'])
        self.assertIn('insufficient_scope',rejected['content'][0]['text'])
        self.assertIn('scriptneko:write',rejected['_meta']['mcp/www_authenticate'][0])
        with fixture.data().connection() as connection:
            self.assertEqual(tuple(connection.iterdump()),before)

    def test_write_decisions_exact_retry_applies_dialogue_once(self):
        client,pair = self.authorize(write=True)
        token = pair['access_token']
        entry = self.current_entry(client,token)
        command = self.command(entry)
        response = self.rpc(client,token,'submit_ai_team_decisions',command)
        self.assertEqual(response.status_code,200,response.json)
        result = response.json['result']
        self.assertFalse(result.get('isError',False),result)
        receipt = result['structuredContent']
        self.assertEqual(self.rpc(client,token,'submit_ai_team_decisions',command).json['result']['structuredContent'],receipt)
        current = self.current_entry(client,token)
        self.assertEqual(current['target_text'],command['proposals'][0]['target_text'])
        self.assertEqual(current['revision'],entry['revision']+1)
        detail = self.rpc(client,token,'get_ai_team_run',dict(project_id=self.project,run_id=receipt['run_id'])).json['result']['structuredContent']
        self.assertEqual(detail['run']['state'],'completed')
        self.assertEqual(detail['proposals']['items'][0]['execution']['outcome'],'applied')
        self.assertEqual(detail['run']['source'],dict(channel='mcp',client_name='chatgpt.com'))
        self.assertEqual(detail['proposals']['items'][0]['proposed_text'],'Witaj!')
        self.assertEqual(detail['proposals']['items'][0]['base_revision'],entry['revision'])
        self.assertFalse(detail['attempts'])
        listed = self.rpc(client,token,'list_ai_team_runs',dict(project_id=self.project)).json['result']['structuredContent']
        self.assertEqual(listed['total'],1)
        altered = dict(command,proposals=[dict(command['proposals'][0],target_text='Another intent')])
        error = self.rpc(client,token,'submit_ai_team_decisions',altered).json['result']
        self.assertIn('operation_conflict',error['content'][0]['text'])
        with fixture.data().connection() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM ai_team_runs WHERE project_id=?',(self.project,)).fetchone()[0],1)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM ai_team_proposals WHERE project_id=?',(self.project,)).fetchone()[0],1)

    def test_graphic_brief_and_typed_proposals_use_actual_transport_without_publishing_pixels(self):
        fixture.set_project_features('Fixture',allow_graphics=True)
        graphic=self.runtime.project_graphics.import_asset(Actor(1),self.project,
            dict(operation_id=uuid4().hex,name='Menu.png',source_text='Start game'),BytesIO(png()),'Menu.png')['graphic']
        client,pair=self.authorize(write=True)
        token=pair['access_token']
        response=self.rpc(client,token,'get_ai_team_brief',dict(project_id=self.project,kind='graphics',graphic_ids=[graphic['id']]))
        self.assertEqual(response.status_code,200,response.json)
        evidence=response.json['result']['structuredContent']['graphics'][0]
        command=dict(project_id=self.project,kind='graphics',role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(graphic_id=graphic['id'],expected_snapshot_digest=evidence['digest'],
                actions=[dict(name='update_graphic_text',arguments=dict(graphic_id=graphic['id'],locale=evidence['locale'],
                    expected_revision=evidence['localization']['revision'],expected_graphic_revision=evidence['graphic_revision'],
                    expected_source_version_id=evidence['current_source_version_id'],target_text='Rozpocznij grę'))],
                rationale='Compact target-language label.',issues=[],verdict='revise')])
        result=self.rpc(client,token,'submit_ai_team_decisions',command).json['result']
        self.assertFalse(result.get('isError',False),result)
        receipt=result['structuredContent']
        self.assertEqual(self.rpc(client,token,'submit_ai_team_decisions',command).json['result']['structuredContent'],receipt)
        detail=self.rpc(client,token,'get_ai_team_run',dict(project_id=self.project,run_id=receipt['run_id'])).json['result']['structuredContent']
        self.assertEqual(detail['run']['kind'],'graphics')
        self.assertIsNone(detail['run']['document_id'])
        self.assertEqual(detail['run']['state'],'completed')
        self.assertEqual(detail['proposals']['items'][0]['execution']['outcome'],'applied')
        self.assertEqual(detail['proposals']['items'][0]['actions'],command['proposals'][0]['actions'])
        current=self.runtime.project_graphics.read(Actor(1),self.project,graphic['id'])['graphic']
        self.assertEqual(current['localization']['target_text'],'Rozpocznij grę')
        self.assertEqual(current['current_source_version_id'],graphic['current_source_version_id'])
        self.assertFalse(detail['attempts'])

    def test_stale_malformed_and_unconsented_project_fail_without_new_content(self):
        client,pair = self.authorize(write=True)
        token = pair['access_token']
        entry = self.current_entry(client,token)
        command = self.command(entry)
        changed = self.rpc(client,token,'update_dialogue',dict(project_id=self.project,document_id=self.document,
            entry_id=entry['id'],expected_revision=entry['revision'],operation_id=uuid4().hex,changes={'target_text':'Human baseline'}))
        self.assertFalse(changed.json['result'].get('isError',False))
        stale = self.rpc(client,token,'submit_ai_team_decisions',command).json['result']
        self.assertIn('conflict',stale['content'][0]['text'])
        other = self.runtime.projects.create(1,dict(name='Private team',folder='Private-team',templates=[]))['id']
        forbidden = self.rpc(client,token,'submit_ai_team_decisions',dict(command,project_id=other)).json['result']
        self.assertIn('forbidden',forbidden['content'][0]['text'])
        for bad in [dict(command,user_id=1),dict(command,role='administrator'),
                    dict(command,proposals=[dict(command['proposals'][0],entry_id=True)]),
                    dict(command,proposals=command['proposals']*2)]:
            with self.subTest(arguments=bad):
                error = self.rpc(client,token,'submit_ai_team_decisions',bad).json['result']
                self.assertTrue(error.get('isError',False),error)
        with fixture.data().connection() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM ai_team_runs').fetchone()[0],0)

    def test_revoked_write_grant_does_not_replay_or_submit_more_proposals(self):
        client,pair = self.authorize(write=True)
        token = pair['access_token']
        command = self.command(self.current_entry(client,token))
        response = self.rpc(client,token,'submit_ai_team_decisions',command)
        self.assertFalse(response.json['result'].get('isError',False))
        principal = self.runtime.mcp_oauth.verify_token(token)
        self.assertEqual(self.admin.delete('/api/v1/self/mcp-connections/'+principal.grant_id).status_code,200)
        self.assertEqual(self.rpc(client,token,'submit_ai_team_decisions',command).status_code,401)
        self.assertEqual(self.rpc(client,token,'get_ai_team_brief',dict(project_id=self.project,
            kind='dialogues',document_id=self.document,entry_ids=[command['proposals'][0]['entry_id']])).status_code,401)
        with fixture.data().connection() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM ai_team_runs').fetchone()[0],1)

    def test_graphic_cached_receipt_revalidates_grant_after_read_before_writer(self):
        client,pair=self.authorize(write=True);token=pair['access_token']
        gid,command=self.graphic_decision(client,token)
        first=self.rpc(client,token,'submit_ai_team_decisions',command)
        self.assertEqual(first.status_code,200,first.json)
        self.assertFalse(first.json['result'].get('isError',False),first.json)
        tables=('ai_team_runs','ai_team_graphic_proposals','project_graphic_versions',
                'project_graphic_activity','graphic_ai_action_receipts')
        def counts():
            with fixture.data().connection() as connection:
                return {table:connection.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in tables}
        before=counts();calls=[]
        original=AiTeam.confirm_graphic_replay
        def revoke_between_read_and_writer(team,actor,pid,body,source):
            calls.append((actor.user_id,pid,body['operation_id']))
            self.runtime.mcp_oauth.revoke_token(token,mcp_fixture.CLIENT)
            return original(team,actor,pid,body,source)
        with patch.object(AiTeam,'confirm_graphic_replay',new=revoke_between_read_and_writer):
            rejected=self.rpc(client,token,'submit_ai_team_decisions',command)
        self.assertEqual(rejected.status_code,200,rejected.json)
        error=rejected.json['result'];self.assertTrue(error.get('isError',False),error)
        self.assertIn('unauthorized',error['content'][0]['text'])
        self.assertNotIn('structuredContent',error)
        self.assertEqual(calls,[(1,self.project,command['operation_id'])])
        self.assertEqual(counts(),before)
        current=self.runtime.project_graphics.read(Actor(1),self.project,gid)['graphic']
        self.assertEqual(current['localization']['target_text'],'Rozpocznij grę')
        self.assertEqual(self.rpc(client,token,'submit_ai_team_decisions',command).status_code,401)

    def test_actual_graphic_upload_decoding_has_no_open_writer_transaction(self):
        fixture.set_project_features('Fixture',allow_graphics=True)
        uploaded=self.runtime.graphic_uploads.stage(Actor(1),self.project,dict(operation_id=uuid4().hex),
            BytesIO(png('blue')),'localized.png')
        client,pair=self.authorize(write=True);token=pair['access_token']
        gid,command=self.graphic_decision(client,token,upload_id=uploaded['upload_id'])
        active=local();decode_calls=[]
        original_enter,original_exit=UnitOfWork.__enter__,UnitOfWork.__exit__
        original_decode=self.runtime.project_graphics.images.prepare
        def enter(work):
            result=original_enter(work)
            if not hasattr(active,'works'):active.works=[]
            active.works.append(work)
            return result
        def leave(work,*args):
            try:return original_exit(work,*args)
            finally:
                self.assertIs(active.works.pop(),work)
        def decode(*args,**kwargs):
            held=[work for work in getattr(active,'works',[]) if work.write and work.connection.in_transaction]
            self.assertEqual(held,[],'Private image decoding must not hold a canonical/MCP writer')
            decode_calls.append(True)
            return original_decode(*args,**kwargs)
        with patch.object(UnitOfWork,'__enter__',new=enter),patch.object(UnitOfWork,'__exit__',new=leave),\
                patch.object(self.runtime.project_graphics.images,'prepare',side_effect=decode):
            response=self.rpc(client,token,'submit_ai_team_decisions',command)
        self.assertEqual(response.status_code,200,response.json)
        self.assertFalse(response.json['result'].get('isError',False),response.json)
        self.assertGreaterEqual(len(decode_calls),2)
        with fixture.data().connection() as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM project_graphic_versions WHERE graphic_id=?',(gid,)).fetchone()[0],2)
            self.assertEqual(connection.execute('SELECT state FROM graphic_upload_sessions WHERE id=?',(uploaded['upload_id'],)).fetchone()[0],'consumed')

    def test_large_saved_exchange_is_read_in_bounded_literal_chunks(self):
        client,pair = self.authorize()
        token = pair['access_token']
        entry = self.current_entry(client,token)
        team = self.runtime.ai_team
        team.provider_plan = lambda saved,context:dict(roles={
            role:dict(provider='fixture',model='cached',version='1',implementation_hash='a'*64,settings={'model':'cached'})
            for role,row in saved['roles'].items() if row['enabled']},timeout=1,
            technical_prompt='Exact IDs.',default_project_prompt='Translate naturally.')
        config = team.configuration(1,self.project)
        saved = team.configure(1,self.project,dict(revision=config['revision'],settings=defaults()|{'enabled':True},operation_id=uuid4().hex))
        run = team.start(1,self.project,dict(kind='dialogues',document_id=self.document,entry_ids=[entry['id']],
            config_revision=saved['revision'],operation_id=uuid4().hex,confirm_cost=True))['run']
        claimed = team.claim('cached-test-owner')
        attempt = claimed['attempt']['id']
        system = 'Literal system reference. '*10000
        response = '界'*100000
        team.capture_request(run['id'],attempt,'cached-test-owner',system,'User message')
        team.capture_response(run['id'],attempt,'cached-test-owner',response,0)
        args = dict(project_id=self.project,run_id=run['id'],attempt_id=attempt,text_limit=16000)
        first = self.rpc(client,token,'get_ai_team_run',args).json['result']
        self.assertFalse(first.get('isError',False),first)
        chunk = first['structuredContent']['exchange']
        self.assertEqual(chunk['field'],'response')
        self.assertEqual(chunk['text'],response[:16000])
        self.assertEqual(chunk['total'],len(response))
        self.assertNotIn('response',first['structuredContent']['attempts'][0])
        later = self.rpc(client,token,'get_ai_team_run',dict(args,text_offset=16000)).json['result']['structuredContent']['exchange']
        self.assertEqual(later['text'],response[16000:32000])
        requested = self.rpc(client,token,'get_ai_team_run',dict(args,exchange_field='system',text_offset=16000)).json['result']['structuredContent']['exchange']
        self.assertEqual(requested['text'],system[16000:32000])
        missing = self.rpc(client,token,'get_ai_team_run',dict(args,attempt_id=uuid4().hex)).json['result']
        self.assertIn('not_found',missing['content'][0]['text'])
