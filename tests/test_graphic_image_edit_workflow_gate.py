"""Offline image queue boundaries: parent pause/cancel and current authority."""
from hashlib import sha256
from uuid import uuid4

import test_plugin_app as fixture
import test_graphic_image_edits as image_fixture
from scriptneko.adapters.persistence.ai_team import AiTeamRepository
from scriptneko.adapters.persistence.graphic_ai_workflow import GraphicAiWorkflowRepository
from scriptneko.adapters.persistence.ai_assistant_limits import AiAssistantLimitsRepository
from scriptneko.sdk import EditableImage
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import EditError


class GraphicImageWorkflowGateTests(fixture.AppTestCase):
    setUp=image_fixture.GraphicImageEditTests.setUp
    body=image_fixture.GraphicImageEditTests.body

    def linked(self,state='queued'):
        job=self.edits.start(1,self.project,self.body())['job']
        with self.service.work(write=True) as work:
            row=work.image_edits.by_id(job['id'])
            run=AiTeam.new_run(self.project,None,self.admin,dict(graphics=[]),{},
                dict(channel='internal',workflow='graphics_localization',cost_approved=True),state,1000.,kind='graphics')
            AiTeamRepository(work.connection).insert('ai_team_runs',run)
            GraphicAiWorkflowRepository(work.connection).insert(dict(run_id=run['id'],project_id=self.project,
                graphic_id=self.gid,position=0,source_version_id=self.vid,source_sha256=row['context']['source_sha256'],
                graphic_revision=row['graphic_revision'],tag_revision=0,localization_revision=0,
                stage='edit',state='waiting',attempt_id=None,analysis_cache_key=None,quality_cache_key=None,
                image_job_id=job['id'],result={},error_code=None,revision=0,created_at=1000.,updated_at=1000.))
            work.commit()
        self.parent=run['id'];self.gate_calls=[];self.gate_enabled=True
        def gate(work,row):
            self.gate_calls.append(row['id'])
            if not self.gate_enabled:
                raise EditError('disabled','Synthetic workflow authorization was revoked')
        self.edits.workflow_gate=gate
        return job

    def state(self,state,control=None):
        with self.service.work(write=True) as work:
            work.connection.execute('UPDATE ai_team_runs SET state=?,control_request=? WHERE id=?',(state,control,self.parent))
            work.commit()

    def saved(self,job):
        with self.service.work() as work:
            return work.image_edits.by_id(job['id']),AiAssistantLimitsRepository(work.connection).reservation(job['id'])

    def test_blocked_parents_never_dispatch_and_do_not_starve_ordinary_jobs(self):
        linked=self.linked()
        for state in ('paused','cancelled','failed','uncertain','imported'):
            self.state(state);self.runner.run_once()
            self.assertEqual(self.editor.calls,0,state)
            self.assertEqual(self.saved(linked)[0]['state'],'queued')
        self.state('running','pause');self.assertFalse(self.edits.has_work())
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_editor','graphics_ai'])
        ordinary=self.edits.start(2,self.project,self.body())['job']
        self.runner.run_once()
        self.assertEqual(self.editor.calls,1)
        self.assertEqual(self.saved(ordinary)[0]['state'],'ready')
        self.assertEqual(self.saved(linked)[0]['state'],'queued')
        self.assertEqual(self.gate_calls,[])

    def test_pause_after_claim_before_dispatch_retains_reservation_and_resumes_same_job(self):
        job=self.linked();self.edits.claim('owner');self.state('paused')
        with self.assertRaises(EditError) as error:
            self.edits.begin_dispatch(job['id'],'owner')
        self.assertEqual(error.exception.code,'workflow_paused')
        self.edits.fail(job['id'],'owner',error.exception.code)
        row,ledger=self.saved(job)
        self.assertEqual(row['state'],'queued');self.assertFalse(row['dispatch_started'])
        self.assertIsNone(row['lease_owner']);self.assertEqual(ledger['state'],'reserved')
        self.assertFalse(self.edits.has_work());self.assertEqual(self.editor.calls,0)
        self.state('queued');self.runner.run_once()
        self.assertEqual(self.saved(job)[0]['state'],'ready');self.assertEqual(self.editor.calls,1)

    def test_control_request_at_dispatch_is_a_gate_even_if_parent_still_running(self):
        job=self.linked();self.edits.claim('owner');self.state('running','pause')
        with self.assertRaises(EditError):self.edits.begin_dispatch(job['id'],'owner')
        self.assertEqual(self.saved(job)[0]['state'],'queued');self.assertEqual(self.editor.calls,0)

    def test_revoked_configuration_or_actor_authority_is_checked_twice_before_paid_call(self):
        job=self.linked();self.edits.claim('owner');self.gate_enabled=False
        with self.assertRaises(EditError) as error:self.edits.begin_dispatch(job['id'],'owner')
        self.assertEqual(error.exception.code,'disabled')
        self.edits.fail(job['id'],'owner',error.exception.code)
        row,ledger=self.saved(job)
        self.assertEqual(row['state'],'failed');self.assertEqual(row['error_code'],'disabled')
        self.assertFalse(row['dispatch_started']);self.assertEqual(ledger['charged_tokens'],0)
        self.assertEqual(len(self.gate_calls),2);self.assertEqual(self.editor.calls,0)

    def test_linked_job_without_workflow_gate_fails_closed(self):
        job=self.linked();self.edits.workflow_gate=None
        self.runner.run_once();row,ledger=self.saved(job)
        self.assertEqual(row['state'],'failed');self.assertEqual(row['error_code'],'workflow_unavailable')
        self.assertEqual(ledger['charged_tokens'],0);self.assertEqual(self.editor.calls,0)

    def test_inflight_pause_keeps_received_and_ready_output_without_another_call(self):
        job=self.linked();claimed=self.edits.claim('owner');self.edits.begin_dispatch(job['id'],'owner')
        self.state('paused');self.gate_enabled=False
        data=bytes(claimed['input_image'])
        image=EditableImage(data,'image/png',claimed['input_width'],claimed['input_height'],sha256(data).hexdigest())
        response=self.editor.execute(claimed,image)
        self.edits.capture(job['id'],'owner',response)
        self.assertEqual(self.saved(job)[0]['state'],'received')
        self.edits.recover(interrupted=True);self.runner.run_once()
        row,ledger=self.saved(job)
        self.assertEqual(row['state'],'ready');self.assertTrue(row['output_image'])
        self.assertEqual(ledger['charged_tokens'],7);self.assertEqual(self.editor.calls,1)
        self.assertEqual(len(self.gate_calls),2)  # claim + dispatch only, never received recovery

    def test_recovery_requeues_undispatched_paused_parent_without_charging(self):
        job=self.linked();self.edits.claim('owner');self.state('paused')
        self.edits.recover(interrupted=True)
        row,ledger=self.saved(job)
        self.assertEqual(row['state'],'queued');self.assertTrue(row['input_image'])
        self.assertEqual(ledger['state'],'reserved');self.assertEqual(self.editor.calls,0)
        self.state('queued');self.runner.run_once()
        self.assertEqual(self.saved(job)[0]['state'],'ready');self.assertEqual(self.editor.calls,1)

    def test_cancel_at_dispatch_releases_unpaid_reservation_and_cannot_resume(self):
        job=self.linked();self.edits.claim('owner');self.state('running','cancel')
        with self.service.work(write=True) as work:
            work.image_edits.update(job['id'],dict(cancel_requested=1));work.commit()
        with self.assertRaises(EditError) as error:self.edits.begin_dispatch(job['id'],'owner')
        self.edits.fail(job['id'],'owner',error.exception.code)
        row,ledger=self.saved(job)
        self.assertEqual(row['state'],'cancelled');self.assertEqual(row['input_image'],b'')
        self.assertEqual(ledger['charged_tokens'],0);self.state('queued');self.runner.run_once()
        self.assertEqual(self.editor.calls,0)
