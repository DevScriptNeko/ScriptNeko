"""Read-only graphics workflow MCP projections and exact leased AI presence."""
from copy import deepcopy
from functools import partial
from types import SimpleNamespace
import json
import unittest
from unittest.mock import patch

import test_graphic_ai_workflow_transfer as transfer_fixture
from scriptneko.adapters.persistence.ai_team import AiTeamWork
from scriptneko.adapters.persistence.ai_team_presence import AiTeamPresenceWork
from scriptneko.adapters.persistence.project_graphics import GraphicsWork
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.ai_team_presence import AiTeamPresence
from scriptneko.services.graphic_actions import GraphicsActions
from scriptneko.services.graphic_ai_workflow import GraphicAiWorkflow
from scriptneko.services.project_graphics import ProjectGraphics
from scriptneko.services.mcp_ai_team import McpAiTeam
from scriptneko.services.mcp_oauth import OAuthError
from scriptneko.services.mcp_workspace import MCPWorkspaceError


class WorkflowFixture:
    seed_graphic=transfer_fixture.GraphicAiWorkflowTransferTests.seed_graphic
    seed_workflow=transfer_fixture.GraphicAiWorkflowTransferTests.seed_workflow
    export=transfer_fixture.GraphicAiWorkflowTransferTests.export
    destination=transfer_fixture.GraphicAiWorkflowTransferTests.destination

    def setUp(self):
        transfer_fixture.GraphicAiWorkflowTransferTests.setUp(self)
        self.run,self.items=self.seed_workflow(count=6,attempt_count=21)
        self.team=AiTeam(partial(AiTeamWork,self.database),None,None,None,None,
                         graphics_actions=GraphicsActions(self.service),clock=lambda:1100.)
        self.team.graphics_workflow=GraphicAiWorkflow(self.team,None,None,clock=lambda:1100.)
        self.presence=AiTeamPresence(partial(AiTeamPresenceWork,self.database),clock=lambda:1100.)

    def set_run(self,**values):
        self.conn.execute('UPDATE ai_team_runs SET '+','.join(key+'=?' for key in values)+' WHERE id=?',
                          (*values.values(),self.run['id']));self.conn.commit()

    def set_enabled(self,enabled):
        metadata=json.loads(self.conn.execute('SELECT metadata FROM projects WHERE id=?',(self.project,)).fetchone()[0])
        metadata['_graphics_ai']['enabled']=enabled
        self.conn.execute('UPDATE projects SET metadata=? WHERE id=?',(json.dumps(metadata),self.project));self.conn.commit()


class GraphicAiPresenceBoundaryTests(WorkflowFixture,unittest.TestCase):
    def vision(self):
        attempt=self.conn.execute('SELECT id FROM ai_team_attempts WHERE run_id=? AND number=21',(self.run['id'],)).fetchone()[0]
        self.conn.execute("UPDATE ai_team_attempts SET state='dispatching',role='graphic_detector' WHERE id=?",(attempt,))
        self.conn.execute("UPDATE ai_team_graphic_workflow_items SET stage='detect',state='running',attempt_id=? WHERE run_id=? AND graphic_id=?",
                          (attempt,self.run['id'],self.items[-1]['graphic_id']))
        self.set_run(state='running',lease_owner='leased-worker',lease_until=1200.,control_request=None)

    def image(self):
        self.conn.execute("UPDATE ai_team_graphic_workflow_items SET stage='edit',state='waiting',attempt_id=NULL WHERE run_id=? AND graphic_id=?",
                          (self.run['id'],self.items[-1]['graphic_id']))
        self.conn.execute("UPDATE graphic_image_edits SET state='running',lease_owner='image-worker',lease_until=1200. WHERE id=?",(self.job_ids[-1],))
        self.set_run(state='queued',lease_owner=None,lease_until=None,control_request=None)

    def test_detection_presence_identifies_exactly_the_current_asset_from_six_selected(self):
        self.vision();rows=self.presence.snapshot(self.project)
        self.assertEqual(len(rows),1);row=rows[0]
        self.assertEqual(row['role'],'graphic_detector')
        self.assertEqual(row['graphic_ids'],[self.items[-1]['graphic_id']])
        self.assertEqual(row['graphic_id'],self.items[-1]['graphic_id']);self.assertIsNone(row['user_id'])
        self.assertFalse(row['is_admin']);self.assertEqual(row['entry_ids'],[])
        self.assertEqual(self.presence.snapshot('e'*32),[])

    def test_image_edit_presence_identifies_the_same_exact_asset_and_expires(self):
        self.image();rows=self.presence.snapshot(self.project)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['role'],'graphic_editor')
        self.assertEqual(rows[0]['graphic_ids'],[self.items[-1]['graphic_id']])
        self.conn.execute('UPDATE graphic_image_edits SET lease_until=1099 WHERE id=?',(self.job_ids[-1],));self.conn.commit()
        self.assertEqual(self.presence.snapshot(self.project),[])

    def test_vision_presence_disappears_after_pause_disable_and_actor_revocation(self):
        self.vision();self.set_run(control_request='pause');self.assertEqual(self.presence.snapshot(self.project),[])
        self.set_run(control_request=None);self.set_enabled(False);self.assertEqual(self.presence.snapshot(self.project),[])
        self.set_enabled(True);self.conn.execute("UPDATE translator_users SET role='translator' WHERE id=1");self.conn.commit()
        self.assertEqual(self.presence.snapshot(self.project),[])

    def test_image_presence_disappears_for_paused_cancelled_disabled_or_inactive_actor(self):
        self.image()
        for state in ('paused','cancelled','failed','uncertain','imported'):
            self.set_run(state=state);self.assertEqual(self.presence.snapshot(self.project),[],state)
        self.set_run(state='queued');self.set_enabled(False);self.assertEqual(self.presence.snapshot(self.project),[])
        self.set_enabled(True);self.conn.execute('UPDATE translator_users SET is_active=0 WHERE id=1');self.conn.commit()
        self.assertEqual(self.presence.snapshot(self.project),[])


class GraphicAiMcpReadBoundaryTests(WorkflowFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.current=SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read',),client_id='https://chatgpt.com/client')
        self.authorizations=0;self.revoke_after=None;self.commands=0
        def authorize(_principal):
            self.authorizations+=1
            if self.revoke_after is not None and self.authorizations>self.revoke_after:
                raise OAuthError('invalid_token','Synthetic revoked grant')
            return self.current
        def command(*_):
            self.commands+=1;raise AssertionError('Read-only tests cannot dispatch any command')
        self.mcp=McpAiTeam(self.team,command,authorize)

    def invoke(self,**arguments):
        return self.mcp.invoke('get_ai_team_run',dict(project_id=self.project,run_id=self.run['id'])|arguments,self.current)

    def test_kind_filter_checkpoint_and_attempt_pagination_are_readonly_and_lazy(self):
        before=tuple(self.conn.iterdump())
        page=self.mcp.invoke('list_ai_team_runs',dict(project_id=self.project,kind='graphics',limit=1,offset=0),self.current)
        self.assertEqual(page['total'],1)
        empty=self.mcp.invoke('list_ai_team_runs',dict(project_id=self.project,kind='dialogues'),self.current)
        self.assertEqual(empty['total'],0)
        with (patch.object(self.team,'read_attempt',wraps=self.team.read_attempt) as raw,
              patch.object(self.team.graphics_workflow,'read_item',wraps=self.team.graphics_workflow.read_item) as full):
            detail=self.invoke(limit=2,offset=1)
            self.assertEqual(len(detail['attempts']),2);self.assertEqual(detail['attempts_total'],21)
            self.assertTrue(all('response' not in attempt and 'request' not in attempt and 'results' not in attempt for attempt in detail['attempts']))
            summary=detail['graphics_workflow']['items'];self.assertEqual(summary['total'],6)
            self.assertEqual(len(summary['items']),2)
            self.assertNotIn('detected_text',summary['items'][0]['result'])
            self.assertIn('localized_version_id',summary['items'][0]['result'])
            self.assertEqual(raw.call_count,0);self.assertEqual(full.call_count,0)
        self.assertEqual(tuple(self.conn.iterdump()),before);self.assertEqual(self.commands,0)

    def test_selected_asset_exposes_complete_ocr_qa_and_pixel_evidence_on_demand(self):
        gid=self.items[-1]['graphic_id']
        with patch.object(self.team.graphics_workflow,'read_item',wraps=self.team.graphics_workflow.read_item) as full:
            result=self.invoke(graphic_id=gid,analysis_stage='detect',fragment_limit=1,fragment_offset=0)
            self.assertEqual(full.call_count,1)
        analysis=result['analysis'];self.assertEqual(analysis['fragments']['total'],1)
        self.assertEqual(analysis['fragments']['items'][0]['text'],'開始')
        self.assertEqual(analysis['fragments']['items'][0]['box'],[0,0,1,1])
        self.assertEqual(analysis['image_reference'],dict(kind='project_version',id=self.items[-1]['source_version_id']))
        self.assertEqual(analysis['evidence']['original_sha256'],self.items[-1]['source_sha256'])
        quality=self.invoke(graphic_id=gid,analysis_stage='quality')['analysis']
        self.assertEqual(quality['fragments']['items'][0]['text'],'Graj');self.assertTrue(quality['summary']['qa_passed'])
        self.assertNotIn('do-not-transfer-this-setting',json.dumps(result));self.assertEqual(self.commands,0)

    def test_technical_exchange_is_explicitly_paged_and_bound_to_its_run(self):
        attempt=self.conn.execute('SELECT id,request FROM ai_team_attempts WHERE run_id=? AND number=1',(self.run['id'],)).fetchone()
        expected=json.loads(attempt['request'])['user']
        result=self.invoke(attempt_id=attempt['id'],exchange_field='user',text_offset=6,text_limit=10)
        self.assertEqual(result['exchange']['text'],expected[6:16]);self.assertEqual(result['exchange']['total'],len(expected))
        with self.assertRaises(MCPWorkspaceError) as failure:self.invoke(attempt_id='e'*32)
        self.assertEqual(failure.exception.code,'not_found');self.assertEqual(self.commands,0)

    def test_missing_scope_unconsented_project_and_current_acl_reject_reads(self):
        for change,code in ((dict(scopes=()),'insufficient_scope'),
                            (dict(project_ids=('e'*32,)),'forbidden'),(dict(user_id=2),'not_found')):
            original=deepcopy(self.current)
            for key,value in change.items():setattr(self.current,key,value)
            with self.subTest(change=change),self.assertRaises(MCPWorkspaceError) as failure:self.invoke()
            self.assertEqual(failure.exception.code,code)
            self.current=original
        self.assertEqual(self.commands,0)

    def test_revoked_grant_after_read_discards_the_result_and_unknown_detail_arguments_reject(self):
        self.revoke_after=1
        with self.assertRaises(MCPWorkspaceError) as failure:self.invoke(graphic_id=self.items[-1]['graphic_id'])
        self.assertEqual(failure.exception.code,'unauthorized')
        self.revoke_after=None
        for arguments in (dict(fragment_offset=0),dict(text_offset=0),dict(graphic_id='e'*32),dict(analysis_stage='unbounded')):
            with self.subTest(arguments=arguments),self.assertRaises(MCPWorkspaceError):self.invoke(**arguments)
        self.assertEqual(self.commands,0)

    def test_imported_full_observations_are_readable_without_plugins_jobs_or_execution(self):
        package=self.export();target=self.destination();pid='9'*32
        maps=self.engine.apply(target,package,project_id=pid,folder='ReadOnlyImported').id_maps
        target.commit();database=target.execute('PRAGMA database_list').fetchone()['file']
        graphics=ProjectGraphics(partial(GraphicsWork,database),self.service.images,None)
        team=AiTeam(partial(AiTeamWork,database),None,None,None,None,graphics_actions=GraphicsActions(graphics))
        team.graphics_workflow=GraphicAiWorkflow(team,None,None)
        principal=SimpleNamespace(user_id=99,project_ids=(pid,),scopes=('scriptneko:read',),client_id='https://chatgpt.com/client')
        mcp=McpAiTeam(team,self.mcp.command_factory,lambda current:current)
        result=mcp.invoke('get_ai_team_run',dict(project_id=pid,run_id=maps['ai_team_runs'][self.run['id']],
            graphic_id=maps['project_graphics'][self.items[-1]['graphic_id']],analysis_stage='quality'),principal)
        self.assertEqual(result['run']['state'],'imported')
        self.assertEqual(result['analysis']['fragments']['items'][0]['text'],'Graj')
        self.assertEqual(result['analysis']['image_reference']['kind'],'project_version')
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_image_edits').fetchone()[0],0)
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_analysis_cache').fetchone()[0],0)
        self.assertEqual(self.commands,0)

    def test_retired_private_quality_image_keeps_observations_with_an_explicit_missing_reference(self):
        item=self.items[-1]
        outcome=deepcopy(item['result']);outcome.pop('localized_version_id')
        self.conn.execute('UPDATE ai_team_graphic_workflow_items SET result=? WHERE run_id=? AND graphic_id=?',
                          (json.dumps(outcome),self.run['id'],item['graphic_id']))
        self.conn.execute("UPDATE graphic_image_edits SET state='cancelled',input_image=X'',raw_output=NULL,output_image=NULL,output_metadata=NULL,applied_version_id=NULL WHERE id=?",(self.job_ids[-1],))
        self.conn.commit()
        result=self.invoke(graphic_id=item['graphic_id'],analysis_stage='quality')['analysis']
        self.assertEqual(result['fragments']['items'][0]['text'],'Graj')
        self.assertEqual(result['image_reference']['kind'],'external_missing')
        self.assertEqual(result['image_reference']['source_job_id'],self.job_ids[-1])
        self.assertEqual(result['image_reference']['sha256'],result['evidence']['original_sha256'])
        self.assertEqual(self.commands,0)


if __name__=='__main__':unittest.main()
