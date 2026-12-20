"""Graphics stay usable while task links, counts and receipts respect task access."""

from uuid import uuid4

import test_plugin_app as fixture
import test_project_graphics as graphic_fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.graphic_actions import GraphicsActions


class GraphicTaskModuleTests(fixture.AppTestCase):
    create = graphic_fixture.GraphicsTests.create

    def setUp(self):
        graphic_fixture.GraphicsTests.setUp(self)
        self.created = self.create()
        self.gid = self.created['graphic']['id']
        self.actions = GraphicsActions(self.service)

    def disable_tasks(self):
        before = self.runtime.module_access.read(1, 'account', 2)
        self.runtime.module_access.update(1, 'account', 2,
            dict(operation_id=uuid4().hex, revision=before['revision'], modules=before['modules'] | dict(tasks=False)))

    def linked_task(self):
        command = dict(operation_id=uuid4().hex, version_id=self.created['version']['id'],
                       task=dict(title='Private graphic task', body='Task-only text'))
        saved = self.service.task(Actor(2), self.project, self.gid, command)
        return command, saved

    def test_task_counts_links_and_activity_are_masked_without_hiding_graphics(self):
        command, linked = self.linked_task()
        before = self.service.activity(Actor(2), self.project, self.gid)
        event = next(row for row in before['activity'] if row['action'] == 'task_linked')
        self.assertEqual(self.service.read(Actor(2), self.project, self.gid)['graphic']['open_task_count'], 1)
        self.disable_tasks()
        self.assertEqual(self.service.read(Actor(2), self.project, self.gid)['graphic']['open_task_count'], 0)
        page = self.service.page(Actor(2), self.project)
        self.assertEqual(page['graphics'][0]['open_task_count'], 0)
        self.assertEqual(self.service.task_links(Actor(2), self.project, self.gid)['tasks'], [])
        after = self.service.activity(Actor(2), self.project, self.gid)
        self.assertEqual(after['total'], before['total'] - 1)
        self.assertFalse(any(row['action'] == 'task_linked' for row in after['activity']))
        with self.assertRaises(EditError) as caught:
            self.service.activity_event(Actor(2), self.project, self.gid, event['id'])
        self.assertEqual(caught.exception.code, 'not_found')
        for body in (command, dict(operation_id=uuid4().hex, task_id=linked['link']['task_id'])):
            with self.assertRaises(EditError) as caught:
                self.service.task(Actor(2), self.project, self.gid, body)
            self.assertEqual(caught.exception.code, 'forbidden')

    def test_old_graphic_and_ai_action_receipts_do_not_restore_hidden_counts(self):
        self.linked_task()
        before = self.service.read(Actor(2), self.project, self.gid)['graphic']
        body = dict(operation_id=uuid4().hex, expected_revision=before['revision'], description='Graphic note')
        first = self.service.update(Actor(2), self.project, self.gid, body)
        self.assertEqual(first['graphic']['open_task_count'], 1)
        action = dict(name='update_graphic_metadata', arguments=dict(graphic_id=self.gid,
            expected_revision=first['graphic']['revision'], changes=dict(description='AI graphic note')))
        operation = uuid4().hex
        result = self.actions.apply(Actor(2), self.project, action, operation)
        self.assertEqual(result['graphic']['open_task_count'], 1)
        snapshot = self.actions.snapshot(Actor(2), self.project, self.gid)
        self.assertEqual(len(snapshot['task_links']), 1)
        self.disable_tasks()
        replay = self.service.update(Actor(2), self.project, self.gid, body)
        self.assertEqual(replay['graphic']['open_task_count'], 0)
        self.assertEqual(self.actions.replay(Actor(2), self.project, action, operation)['graphic']['open_task_count'], 0)
        self.assertEqual(self.actions.snapshot(Actor(2), self.project, self.gid)['task_links'], [])
        # The retained content and administrator's original links remain intact.
        self.assertEqual(len(self.service.task_links(Actor(1), self.project, self.gid)['tasks']), 1)

    def test_ai_task_action_receipt_requires_current_tasks_permission(self):
        action = dict(name='create_graphic_task', arguments=dict(graphic_id=self.gid,
            version_id=self.created['version']['id'], task=dict(title='Private AI task')))
        operation = uuid4().hex
        self.actions.apply(Actor(2), self.project, action, operation)
        self.disable_tasks()
        with self.assertRaises(EditError) as caught:
            self.actions.replay(Actor(2), self.project, action, operation)
        self.assertEqual(caught.exception.code, 'forbidden')

