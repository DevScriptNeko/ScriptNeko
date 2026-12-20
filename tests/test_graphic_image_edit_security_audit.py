"""Independent offline race/privacy regressions for approved pixel edits."""
from unittest.mock import patch
from copy import deepcopy
from uuid import uuid4

import test_plugin_app as fixture
import test_graphic_image_edits as images_fixture
from scriptneko.adapters.editable_images import prepare_editable_image
from scriptneko.adapters.persistence.ai_assistant_limits import AiAssistantLimitsRepository
from scriptneko.adapters.persistence.graphic_image_edits import GraphicImageEditsRepository
from scriptneko.sdk import ImageEditResponse
from scriptneko.services.edits import EditError
from scriptneko.domain.project_graphics import digest


class PixelSecurityAuditTests(fixture.AppTestCase):
    def setUp(self):
        images_fixture.GraphicImageEditTests.setUp(self)

    body=images_fixture.GraphicImageEditTests.body
    ready=images_fixture.GraphicImageEditTests.ready

    def saved(self,job_id):
        with self.edits.work() as work:
            return GraphicImageEditsRepository(work.connection).read(self.project,job_id)

    def test_role_revocation_after_claim_before_dispatch_prevents_paid_call(self):
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_editor','graphics_ai'])
        job=self.edits.start(2,self.project,self.body())['job']
        original=self.edits.claim
        def revoked(owner):
            result=original(owner)
            self.runtime.projects.assign(1,self.project,2,roles=['translator'])
            return result
        with patch.object(self.edits,'claim',side_effect=revoked):self.runner.run_once()
        self.assertEqual(self.editor.calls,0)
        with self.edits.work() as work:
            self.assertEqual(AiAssistantLimitsRepository(work.connection).reservation(job['id'])['charged_tokens'],0)

    def test_retirement_after_claim_before_dispatch_prevents_network_and_erases_private_bytes(self):
        job=self.edits.start(1,self.project,self.body())['job']
        original=self.edits.claim
        def retired(owner):
            result=original(owner)
            self.edits.retire(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
            return result
        with patch.object(self.edits,'claim',side_effect=retired):self.runner.run_once()
        self.assertEqual(self.editor.calls,0)
        row=self.saved(job['id'])
        self.assertEqual(row['state'],'cancelled');self.assertEqual(row['input_image'],b'')
        self.assertIsNone(row['raw_output']);self.assertIsNone(row['output_image'])

    def test_received_result_retirement_erases_bytes_but_keeps_actual_paid_usage(self):
        job=self.edits.start(1,self.project,self.body())['job'];owner=uuid4().hex
        self.edits.claim(owner);self.edits.begin_dispatch(job['id'],owner)
        self.edits.capture(job['id'],owner,ImageEditResponse(prepare_editable_image(self.blue),tokens=7))
        self.edits.retire(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
        self.edits.complete(job['id'])
        row=self.saved(job['id'])
        self.assertEqual(row['state'],'cancelled');self.assertEqual(row['input_image'],b'')
        self.assertIsNone(row['raw_output']);self.assertIsNone(row['output_image']);self.assertIsNone(row['output_metadata'])
        with self.edits.work() as work:
            ledger=AiAssistantLimitsRepository(work.connection).reservation(job['id'])
            self.assertEqual(ledger['state'],'settled');self.assertEqual(ledger['charged_tokens'],7)

    def test_localized_text_revision_changed_after_admission_prevents_paid_dispatch(self):
        job=self.edits.start(1,self.project,self.body())['job']
        self.service.localization(self.admin,self.project,self.gid,'pl',dict(operation_id=uuid4().hex,expected_revision=0,target_text='A newer manual translation',notes='New editorial direction'))
        self.runner.run_once()
        self.assertEqual(self.editor.calls,0);self.assertEqual(self.saved(job['id'])['state'],'failed')
        with self.edits.work() as work:self.assertEqual(AiAssistantLimitsRepository(work.connection).reservation(job['id'])['charged_tokens'],0)

    def test_localized_text_revision_changed_after_ready_blocks_application(self):
        job=self.ready()
        self.service.localization(self.admin,self.project,self.gid,'pl',dict(operation_id=uuid4().hex,expected_revision=0,target_text='A newer manual translation'))
        with self.assertRaises(EditError) as error:self.edits.apply(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
        self.assertEqual(error.exception.code,'conflict')
        self.assertEqual(self.service.versions(self.admin,self.project,self.gid)['total'],1)

    def test_known_unpaid_cancelled_admissions_do_not_consume_daily_call_budget(self):
        job=self.edits.start(1,self.project,self.body())['job']
        self.edits.retire(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
        self.assertEqual(self.editor.calls,0)
        with self.edits.work() as work:
            used=AiAssistantLimitsRepository(work.connection).totals(1000.,uid=1)
        self.assertEqual(used['daily_calls'],0);self.assertEqual(used['daily_tokens'],0)

    def test_expired_unstarted_lease_cannot_start_a_paid_dispatch(self):
        job=self.edits.start(1,self.project,self.body())['job'];owner=uuid4().hex
        self.edits.claim(owner)
        self.edits.clock=lambda:2000.
        with self.assertRaises(EditError):self.edits.begin_dispatch(job['id'],owner)
        self.assertEqual(self.editor.calls,0)

    def test_retired_metadata_rows_do_not_permanently_exhaust_live_image_capacity(self):
        job=self.edits.start(1,self.project,self.body())['job']
        self.edits.retire(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
        retired=self.saved(job['id'])
        with self.edits.work(write=True) as work:
            repo=GraphicImageEditsRepository(work.connection)
            for _ in range(100):
                row=deepcopy(retired);row['id']=uuid4().hex;row['operation_id']=uuid4().hex
                row['body']['operation_id']=row['operation_id'];row['fingerprint']=digest(['image_edit',self.project,row['body']])
                repo.record(row)
            work.commit()
        self.assertEqual(self.editor.calls,0)
        # Fresh data must fit after the prior image bytes were deliberately
        # retired, regardless of bounded metadata retained for exact replay.
        with self.edits.work() as work:self.edits.capacity(work,1,reserve=1)


if __name__=='__main__':
    import unittest
    unittest.main()
