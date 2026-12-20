"""Real SQLite autonomous publication; synthetic models, no paid transports."""
import json
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
import test_ai_team as dialogues
import test_ai_team_graphics as graphics
from scriptneko.domain.ai_team import defaults
from scriptneko.services.edits import Actor, Edit, EditError


class AutonomousDialogueTests(fixture.AppTestCase):
    setUp = dialogues.AiTeamTests.setUp
    prepare = dialogues.AiTeamTests.prepare
    enable = dialogues.AiTeamTests.enable
    start = dialogues.AiTeamTests.start
    complete = dialogues.AiTeamTests.complete

    def finish(self, claimed, values):
        run, attempt = claimed['run'], claimed['attempt']
        owner = run['lease_owner']
        self.team.capture_request(run['id'], attempt['id'], owner, 'Host format', 'Frozen input')
        self.team.capture_response(run['id'], attempt['id'], owner, json.dumps(values), 20)
        self.team.complete_attempt(run['id'], attempt['id'], owner, values)
        return self.team.read(1, self.project, run['id'])

    def results(self, claimed, *, verdict='revise'):
        return [dict(entry_id=row['id'], target_text=row.get('candidate_text', row['target_text']) + '!',
                     rationale='Synthetic final decision.', issues=[], verdict=verdict)
                for row in claimed['entries']]

    def test_final_role_publishes_atomically_with_explicit_ai_provenance(self):
        self.enable()
        run = self.start()
        claimed = self.team.claim('worker')
        result = self.finish(claimed, self.results(claimed))
        self.assertEqual(result['run']['state'], 'completed')
        self.assertEqual(result['proposals'][0]['execution']['outcome'], 'applied')
        for proposal in result['proposals']:
            self.assertIsNone(proposal['accepted_by'])
            self.assertIsNone(proposal['accepted_username'])
            self.assertEqual(proposal['execution']['role'], 'proofreader')
            self.assertEqual(proposal['execution']['decision'], 'revise')
            self.assertEqual(proposal['unit_id'], 'one' if proposal['entry_id'] == self.ids[0] else 'two')
            self.assertFalse(proposal['stale'])
            entry = fixture.stored_entry(proposal['entry_id'])
            self.assertEqual(entry['target_text'], proposal['proposed_text'])
            self.assertEqual(entry['entry_status'], 'edited')
            with self.team.work() as work:
                operation = proposal['execution']['operation_id']
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE entry_id=? AND operation_id=?',
                    (proposal['entry_id'], operation)).fetchone()[0], 1)
                event = work.connection.execute("SELECT payload FROM edit_outbox WHERE json_extract(payload,'$.operation_id')=?", (operation,)).fetchone()
                self.assertEqual(json.loads(event[0])['surface'], 'ai')
        with self.assertRaises(EditError):
            self.team.complete_attempt(run['id'], claimed['attempt']['id'], 'worker', self.results(claimed))
        self.assertIsNone(self.team.claim('other'))

    def test_intermediate_candidates_wait_only_for_final_ai_stage(self):
        chosen = defaults('full_localization')
        for role, value in chosen['roles'].items():
            value['enabled'] = role in ('proofreader', 'coordinator')
        self.enable(roles=chosen['roles'])
        run = self.start()
        before = [fixture.stored_entry(item)['target_text'] for item in self.ids]
        first = self.team.claim('first')
        self.finish(first, self.results(first))
        self.assertEqual([fixture.stored_entry(item)['target_text'] for item in self.ids], before)
        final = self.team.claim('final')
        self.assertEqual(final['attempt']['role'], 'coordinator')
        result = self.finish(final, self.results(final))
        self.assertEqual(result['run']['state'], 'completed')
        self.assertEqual(result['run']['calls_used'], 2)
        self.assertTrue(all(row['execution']['role'] == 'coordinator' for row in result['proposals']))
        self.assertEqual(self.team.read(1, self.project, run['id'])['run']['state'], 'completed')

    def test_final_ai_escalation_and_technical_qa_preserve_existing_text(self):
        self.enable()
        self.start()
        claim = self.team.claim('worker')
        values = self.results(claim)
        values[0].update(verdict='escalate', target_text='Witaj {name}!')
        values[1].update(target_text='')
        before = [fixture.stored_entry(item)['target_text'] for item in self.ids]
        result = self.finish(claim, values)
        self.assertEqual(result['run']['state'], 'completed')
        self.assertEqual([fixture.stored_entry(item)['target_text'] for item in self.ids], before)
        reasons = {row['entry_id']: row['execution']['reason'] for row in result['proposals']}
        self.assertEqual(reasons, {self.ids[0]: 'model_escalation', self.ids[1]: 'technical_qa'})
        self.assertTrue(all(row['state'] == 'rejected' for row in result['proposals']))

    def test_tag_corruption_is_skipped_while_independent_valid_item_saves(self):
        self.enable()
        self.start()
        claim = self.team.claim('worker')
        values = self.results(claim)
        values[0]['target_text'] = 'Witaj!'
        result = self.finish(claim, values)
        by_id = {row['entry_id']: row for row in result['proposals']}
        self.assertEqual(by_id[self.ids[0]]['execution']['reason'], 'technical_qa')
        self.assertEqual(by_id[self.ids[1]]['execution']['outcome'], 'applied')
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'], 'Cześć {name}!')

    def test_budget_before_final_role_never_publishes_partial_candidate(self):
        chosen = defaults('full_localization')
        for role, value in chosen['roles'].items():
            value['enabled'] = role in ('proofreader', 'coordinator')
        self.enable(roles=chosen['roles'], max_calls=1)
        run = self.start()
        claim = self.team.claim('first')
        self.finish(claim, self.results(claim))
        self.assertIsNone(self.team.claim('second'))
        result = self.team.read(1, self.project, run['id'])
        self.assertEqual(result['run']['state'], 'failed')
        self.assertEqual(result['run']['error_code'], 'budget')
        self.assertTrue(all(row['execution'] is None for row in result['proposals']))
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'], 'Cześć {name}!')

    def test_received_response_recovers_locally_and_publishes_exactly_once(self):
        self.enable(max_calls=1)
        run = self.start()
        claim = self.team.claim('before-crash')
        values = self.results(claim)
        self.team.capture_request(run['id'], claim['attempt']['id'], 'before-crash', 'Host', 'Frozen')
        self.team.capture_response(run['id'], claim['attempt']['id'], 'before-crash', json.dumps(values), 25)
        self.team.recover(interrupted=True)
        recovered = self.team.claim('after-crash')
        self.assertTrue(recovered['recovered'])
        self.assertEqual(recovered['run']['calls_used'], 1)
        self.team.complete_attempt(run['id'], recovered['attempt']['id'], 'after-crash', values)
        self.assertEqual(self.team.recover(interrupted=True), 0)
        self.assertIsNone(self.team.claim('again'))
        with self.team.work() as work:
            for proposal in work.ai_team.proposals(run['id']):
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE operation_id=?',
                    (proposal['execution']['operation_id'],)).fetchone()[0], 1)

    def test_paused_final_decision_resumes_without_another_provider_call(self):
        self.enable(max_calls=1)
        run = self.start()
        claim = self.team.claim('paused-final')
        self.team.capture_request(run['id'], claim['attempt']['id'], 'paused-final', 'Host format', 'Frozen input')
        self.team.control(1, self.project, run['id'], dict(action='pause', expected_revision=claim['run']['revision'],
            operation_id=uuid4().hex, confirm_retry=False))
        values = self.results(claim)
        self.team.capture_response(run['id'], claim['attempt']['id'], 'paused-final', json.dumps(values), 20)
        self.team.complete_attempt(run['id'], claim['attempt']['id'], 'paused-final', values)
        result = self.team.read(1, self.project, run['id'])
        self.assertEqual(result['run']['state'], 'paused')
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'], 'Cześć {name}!')
        self.team.control(1, self.project, run['id'], dict(action='resume', expected_revision=result['run']['revision'],
            operation_id=uuid4().hex, confirm_retry=False))
        self.assertIsNone(self.team.claim('resume-local'))
        result = self.team.read(1, self.project, run['id'])
        self.assertEqual(result['run']['state'], 'completed')
        self.assertEqual(result['run']['calls_used'], 1)
        self.assertEqual(result['proposals'][0]['execution']['outcome'], 'applied')

    def test_user_edit_after_paid_response_cannot_be_overwritten(self):
        self.enable()
        run = self.start()
        claim = self.team.claim('worker')
        values = self.results(claim)
        self.team.capture_response(run['id'], claim['attempt']['id'], 'worker', json.dumps(values), 10)
        before = fixture.stored_entry(self.ids[0])
        self.runtime.edits.apply(Actor(1), [Edit(self.project, self.document, self.ids[0], before['revision'],
            {'target_text': 'Zmiana człowieka'})], uuid4().hex)
        with self.assertRaises(EditError) as rejected:
            self.team.complete_attempt(run['id'], claim['attempt']['id'], 'worker', values)
        self.assertEqual(rejected.exception.code, 'conflict')
        self.team.fail_attempt(run['id'], claim['attempt']['id'], 'worker', 'conflict')
        result = self.team.read(1, self.project, run['id'])
        self.assertTrue(result['attempts'][0]['has_response'])
        self.assertEqual(self.team.read_attempt(1,self.project,run['id'],result['attempts'][0]['id'])['attempt']['response'],json.dumps(values))
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'], 'Zmiana człowieka')

    def test_current_admin_authority_is_rechecked_after_response(self):
        self.enable()
        run = self.start()
        claim = self.team.claim('worker')
        self.team.capture_response(run['id'], claim['attempt']['id'], 'worker', 'Cached', 10)
        with self.team.work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='translator' WHERE id=1")
            work.commit()
        with self.assertRaises(EditError):
            self.team.complete_attempt(run['id'], claim['attempt']['id'], 'worker', self.results(claim))
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'], 'Cześć {name}!')

    def test_canonical_plugin_rejection_rolls_back_only_that_item(self):
        self.enable()
        self.start()
        claim = self.team.claim('worker')
        def validate(event):
            if event['entry_id'] == self.ids[0]:
                raise EditError('invalid', 'Synthetic project validation failure')
        with patch.object(self.runtime.edits, 'validate', side_effect=validate):
            result = self.finish(claim, self.results(claim))
        by_id = {row['entry_id']: row for row in result['proposals']}
        self.assertEqual(by_id[self.ids[0]]['execution']['outcome'], 'skipped')
        self.assertEqual(by_id[self.ids[0]]['execution']['reason'], 'invalid')
        self.assertEqual(by_id[self.ids[1]]['execution']['outcome'], 'applied')


class AutonomousGraphicsTests(fixture.AppTestCase):
    setUp = graphics.GraphicsTeamTests.setUp
    prepare = staticmethod(graphics.GraphicsTeamTests.prepare)
    enable = graphics.GraphicsTeamTests.enable
    start = graphics.GraphicsTeamTests.start
    result = graphics.GraphicsTeamTests.result
    complete = graphics.GraphicsTeamTests.complete
    staged_run = graphics.GraphicsTeamTests.staged_run
    image_editor = graphics.GraphicsTeamTests.image_editor

    def test_final_graphics_bundle_applies_without_human_review(self):
        self.enable()
        run = self.start()
        claim = self.team.claim('worker')
        self.complete(claim)
        detail = self.team.read(1, self.pid, run['id'])
        self.assertEqual(detail['run']['state'], 'completed')
        self.assertEqual(detail['proposals'][0]['execution']['outcome'], 'applied')
        self.assertIsNone(detail['proposals'][0]['accepted_by'])
        self.assertEqual(self.graphics.read(Actor(1), self.pid, self.gid)['graphic']['localization']['target_text'], 'Rozpocznij grę')
        self.assertEqual(detail['proposals'][0]['execution']['results'][0]['resource'], 'graphic')

    def test_verified_prepared_version_publishes_once_without_duplicate_bytes(self):
        uploaded, run = self.staged_run()
        claim = self.team.claim('version-review')
        self.complete(claim, actions=[])
        # Revise with no actions means no pixel modification. Accept retains
        # the host-owned prepared image as the reviewed final candidate.
        self.assertEqual(self.team.read(1, self.pid, run['id'])['run']['state'], 'completed')
        uploaded, run = self.staged_run()
        claim = self.team.claim('version-accept')
        item = self.result(claim['entries'][0], actions=[])
        item['verdict'] = 'accept'
        self.team.capture_response(run['id'], claim['attempt']['id'], 'version-accept', json.dumps([item]), 20)
        self.team.complete_attempt(run['id'], claim['attempt']['id'], 'version-accept', [item])
        detail = self.team.read(1, self.pid, run['id'])
        self.assertEqual(detail['proposals'][0]['execution']['outcome'], 'applied')
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM project_graphic_blobs WHERE project_id=?', (self.pid,)).fetchone()[0], 2)
            self.assertEqual(work.connection.execute('SELECT state FROM graphic_upload_sessions WHERE id=?', (uploaded['upload_id'],)).fetchone()[0], 'consumed')
        self.assertIsNone(self.team.claim('again'))

    def test_new_paid_image_edit_is_skipped_without_admitting_cost_or_partial_metadata(self):
        self.image_editor()
        self.enable()
        run = self.start()
        claim = self.team.claim('worker')
        evidence = claim['entries'][0]
        actions = [dict(name='update_graphic_metadata', arguments=dict(graphic_id=self.gid,
            expected_revision=evidence['graphic_revision'], changes=dict(description='Must remain unchanged'))),
            dict(name='request_graphic_image_edit', arguments=dict(graphic_id=self.gid,
                version_id=evidence['current_source_version_id'], expected_graphic_revision=evidence['graphic_revision'],
                expected_source_version_id=evidence['current_source_version_id'], provider='fixture_image', model='fake',
                instruction='Replace Start game with Rozpocznij grę.'))]
        with patch.object(self.actions.image_edits, 'prepare_start', side_effect=AssertionError('No paid admission expected')):
            self.complete(claim, actions)
        detail = self.team.read(1, self.pid, run['id'])
        self.assertEqual(detail['run']['state'], 'completed')
        self.assertEqual(detail['proposals'][0]['execution']['reason'], 'additional_cost')
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM fixture_image_edit_jobs').fetchone()[0], 0)
        self.assertEqual(self.graphics.read(Actor(1), self.pid, self.gid)['graphic']['description'], '')

    def test_second_action_failure_rolls_back_entire_graphic_bundle(self):
        self.enable()
        run = self.start()
        claim = self.team.claim('worker')
        evidence = claim['entries'][0]
        actions = self.result(evidence)['actions'] + [dict(name='add_graphic_comment',
            arguments=dict(graphic_id=self.gid, body='Should not be committed'))]
        with patch.object(self.graphics, 'add_comment_in_work', side_effect=EditError('invalid', 'Synthetic failure after text write')):
            self.complete(claim, actions)
        detail = self.team.read(1, self.pid, run['id'])
        self.assertEqual(detail['proposals'][0]['execution']['outcome'], 'skipped')
        self.assertEqual(self.graphics.read(Actor(1), self.pid, self.gid)['graphic']['localization'], None)
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM graphic_ai_action_receipts').fetchone()[0], 0)

