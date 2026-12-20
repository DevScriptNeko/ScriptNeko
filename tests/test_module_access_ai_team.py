"""Closed AI-team source/context scopes; synthetic providers never call a model."""

from uuid import uuid4

import test_ai_team as dialogue_fixture
import test_ai_team_graphics as graphics_fixture
import test_graphic_ai_workflow as workflow_fixture
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError


class ModuleControls:
    def modules(self, pid, *, uid=None, **changes):
        kind, subject = ('account', uid) if uid is not None else ('project', pid)
        current = self.runtime.module_access.read(1, kind, subject)
        return self.runtime.module_access.update(1, kind, subject,
            dict(operation_id=uuid4().hex, revision=current['revision'], modules=current['modules'] | changes))

    def context(self, pid):
        before = self.runtime.project_configuration.read(1, pid, admin=True)
        self.runtime.project_configuration.update(1, pid,
            dict(revision=before['revision'], story_context='Private story spoiler',
                 glossary=[dict(term='Secret relic', trans='Sekretny relikt')]))

    def denied(self, call):
        with self.assertRaises(EditError) as caught:
            call()
        self.assertEqual(caught.exception.code, 'forbidden')


class DialogueTeamModuleTests(ModuleControls, fixture.AppTestCase):
    prepare = dialogue_fixture.AiTeamTests.prepare
    enable = dialogue_fixture.AiTeamTests.enable
    start = dialogue_fixture.AiTeamTests.start

    def setUp(self):
        dialogue_fixture.AiTeamTests.setUp(self)

    def test_source_off_blocks_brief_start_and_new_worker_claim(self):
        self.enable()
        run = self.start()
        self.modules(self.project, dialogues=False)
        self.denied(lambda: self.team.brief(1, self.project, kind='dialogues',
                                           document_id=self.document, entry_ids=self.ids))
        self.denied(self.start)
        self.denied(lambda: self.team.read(1, self.project, run['id']))
        self.assertEqual(self.team.runs(1, self.project)['total'], 0)
        self.assertIsNone(self.team.claim(uuid4().hex))
        with self.team.work() as work:
            stored = work.ai_team.run(self.project, run['id'])
            self.assertEqual((stored['state'], stored['error_code'], stored['calls_used']), ('failed', 'forbidden', 0))
            self.assertEqual(work.ai_team.attempts(run['id']), [])

    def test_retained_context_is_hidden_after_revoke_and_existing_worker_cancels(self):
        self.context(self.project)
        self.enable()
        run = self.start()
        claim = self.team.claim(uuid4().hex)
        attempt = claim['attempt']
        owner = claim['run']['lease_owner']
        self.team.capture_request(run['id'], attempt['id'], owner, 'fixture', 'Private story spoiler')
        self.team.capture_response(run['id'], attempt['id'], owner, 'Retained private answer', 5)
        self.modules(self.project, glossary=False)
        self.denied(lambda: self.team.read(1, self.project, run['id']))
        self.denied(lambda: self.team.read_attempt(1, self.project, run['id'], attempt['id']))
        self.assertEqual(self.team.runs(1, self.project, kind='dialogues')['total'], 0)
        self.assertTrue(self.team.should_cancel(run['id'], owner))
        self.denied(lambda: self.team.capture_request(run['id'], attempt['id'], owner, 'again', 'again'))
        self.modules(self.project, glossary=True, characters=False)
        self.denied(lambda: self.team.read(1, self.project, run['id']))
        self.assertEqual(self.team.runs(1, self.project)['total'], 0)
        self.modules(self.project, characters=True)
        self.assertEqual(self.team.read(1, self.project, run['id'])['run']['id'], run['id'])

    def test_new_frozen_context_and_brief_omit_disabled_optional_modules(self):
        self.context(self.project)
        self.modules(self.project, characters=False, glossary=False)
        brief = self.team.brief(1, self.project, kind='dialogues',
                               document_id=self.document, entry_ids=self.ids)
        self.assertEqual(brief['context']['glossary'], [])
        self.assertEqual(brief['context']['characters'], [])
        self.assertEqual(brief['context']['story_context'], '')
        self.enable()
        run = self.start()
        claim = self.team.claim(uuid4().hex)
        self.assertEqual(claim['run']['id'], run['id'])
        self.assertEqual(claim['context']['glossary'], [])
        self.assertEqual(claim['context']['story_context'], '')


class GraphicsTeamModuleTests(ModuleControls, fixture.AppTestCase):
    prepare = staticmethod(graphics_fixture.GraphicsTeamTests.prepare)
    enable = graphics_fixture.GraphicsTeamTests.enable
    start = graphics_fixture.GraphicsTeamTests.start
    result = graphics_fixture.GraphicsTeamTests.result
    external = graphics_fixture.GraphicsTeamTests.external

    def setUp(self):
        graphics_fixture.GraphicsTeamTests.setUp(self)

    def test_graphics_only_member_reads_and_submits_without_dialogue_access(self):
        self.runtime.projects.assign(1, self.pid, 2, roles=['graphics_editor'])
        self.modules(self.pid, uid=2, dialogues=False)
        self.assertFalse(self.team.authorize(2, self.pid)['can_start'])
        self.assertTrue(self.team.configuration(2, self.pid)['graphics_available'])
        brief = self.team.brief(2, self.pid, kind='graphics', graphic_ids=[self.gid])
        self.assertEqual(brief['graphics'][0]['graphic_id'], self.gid)
        evidence = brief['graphics'][0]
        body = dict(kind='graphics', role='proofreader', operation_id=uuid4().hex,
                    proposals=[self.result(evidence) | dict(expected_snapshot_digest=evidence['digest'])])
        run = self.team.external_submit(Actor(2), self.pid, body)['run']
        self.assertEqual(self.team.read(2, self.pid, run['id'])['run']['kind'], 'graphics')
        self.assertEqual(self.team.runs(2, self.pid, kind='graphics')['total'], 1)
        self.denied(lambda: self.team.runs(2, self.pid, kind='dialogues'))
        self.modules(self.pid, uid=2, graphics=False)
        self.denied(lambda: self.team.read(2, self.pid, run['id']))
        self.assertEqual(self.team.runs(2, self.pid)['total'], 0)


class GraphicAutomationModuleTests(ModuleControls, fixture.AppTestCase):
    enable = workflow_fixture.GraphicWorkflowTests.enable
    start = workflow_fixture.GraphicWorkflowTests.start

    def setUp(self):
        workflow_fixture.GraphicWorkflowTests.setUp(self)

    def test_graphics_automation_masks_context_and_rechecks_source_before_dispatch(self):
        self.context(self.project)
        self.modules(self.project, characters=False, glossary=False, dialogues=False)
        self.enable()
        run = self.start()
        with self.team.work() as work:
            context = work.ai_team.run(self.project, run['id'])['snapshot']['context']
        self.assertEqual(context['glossary'], [])
        self.assertEqual(context['characters'], [])
        self.assertEqual(context['story_context'], '')
        self.modules(self.project, graphics=False)
        self.assertIsNone(self.team.claim(uuid4().hex))
        self.assertEqual(self.analysis.calls, 0)
        self.assertEqual(self.editor.calls, 0)
        self.denied(lambda: self.team.read(1, self.project, run['id']))

