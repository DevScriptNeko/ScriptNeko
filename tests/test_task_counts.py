"""Whole-project task metrics stay scoped, typed and independent of table filters."""

import json
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from fixture_data import insert_task
from test_tasks import Scenarios as TaskFixtures
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.services.edits import Actor, EditError


EMPTY = dict(total=0, open_count=0, relevant_unread=0, todo_count=0,
             in_progress_count=0, resolved_count=0, average_progress=0)


class Scenarios:
    setUp = TaskFixtures.setUp

    def seed(self, samples, *, project=None):
        identities = []
        with fixture.data().connection() as conn:
            for index, (status, progress, assigned_to, everyone) in enumerate(samples):
                identity = insert_task(conn, project or self.project, title=f'Metric task {index}',
                    created_by=1, status=status, assigned_to=assigned_to, assign_everyone=everyone,
                    category='translation' if index == 0 else 'testing',
                    document_id=self.entry['document_id'] if project is None else None,
                    entry_id=self.entry['id'] if project is None and index == 0 else None).lastrowid
                conn.execute('''UPDATE translator_tasks SET progress=?,priority=?,labels=?,checklist=? WHERE id=?''',
                    (progress, 'high' if index == 0 else 'normal', json.dumps(['QA'] if index == 0 else []),
                     json.dumps([dict(id=uuid4().hex, text='Completed checklist does not rewrite manual progress', done=True)]), identity))
                identities.append(identity)
        return identities

    def metrics(self, client=None, query=None):
        response = (client or self.member).get(self.base, query_string=query or {})
        self.assertEqual(response.status_code, 200, response.json)
        counts = response.json['counts']
        self.assertEqual(set(counts), set(EMPTY))
        self.assertTrue(all(type(value) is int for value in counts.values()))
        self.assertEqual(counts['todo_count'] + counts['in_progress_count'] + counts['resolved_count'], counts['total'])
        self.assertEqual(counts['todo_count'] + counts['in_progress_count'], counts['open_count'])
        self.assertTrue(0 <= counts['average_progress'] <= 100)
        return response.json

    def test_global_metrics_do_not_follow_filters_or_pagination(self):
        identities = self.seed([('todo', 0, 2, 0), ('todo', 15, None, 0),
            ('in_progress', 50, 2, 0), ('resolved', 100, None, 1), ('resolved', 100, 1, 0)])
        expected = dict(total=5, open_count=3, relevant_unread=3, todo_count=2,
                        in_progress_count=1, resolved_count=2, average_progress=53)
        self.assertEqual(self.metrics()['counts'], expected)
        for query in (
            {'status': 'resolved'}, {'status': 'todo', 'limit': '1', 'offset': '1'},
            {'category': 'translation'}, {'priority': 'high'}, {'assignee': 'me'},
            {'assignee': 'unassigned'}, {'label': 'QA'}, {'q': 'task 0'},
            {'q': 'no matching task'}, {'due': 'scheduled'}, {'entry_id': str(self.entry['id'])},
            {'sort': 'priority', 'limit': '1', 'offset': '999999'},
        ):
            self.assertEqual(self.metrics(query=query)['counts'], expected, query)
        read = self.member.put(self.base + '/read-state', json={'task_ids': [identities[0]]})
        self.assertEqual(read.status_code, 200, read.json)
        self.assertEqual(self.metrics(query={'status': 'unread', 'limit': '1'})['counts'],
                         dict(expected, relevant_unread=2))
        # Unread remains reader-specific; global status/progress metrics do not.
        self.assertEqual(self.metrics(self.admin)['counts'], dict(expected, relevant_unread=2))

    def test_empty_project_and_progress_rounding_use_manual_progress(self):
        self.assertEqual(self.metrics()['counts'], EMPTY)
        ids = self.seed([('todo', 0, None, 0), ('in_progress', 1, None, 0)])
        half = self.metrics()['counts']
        self.assertEqual(half, dict(total=2, open_count=2, relevant_unread=0, todo_count=1,
                                  in_progress_count=1, resolved_count=0, average_progress=1))
        with fixture.data().connection() as conn:
            conn.executemany('UPDATE translator_tasks SET progress=100 WHERE id=?', [(identity,) for identity in ids])
        self.assertEqual(self.metrics()['counts']['average_progress'], 100)
        with fixture.data().connection() as conn:
            conn.executemany('UPDATE translator_tasks SET progress=0 WHERE id=?', [(identity,) for identity in ids])
        self.assertEqual(self.metrics()['counts']['average_progress'], 0)

    def test_project_scope_current_access_and_guest_policy(self):
        self.seed([('todo', 20, 2, 0), ('in_progress', 80, None, 1)])
        expected = dict(total=2, open_count=2, relevant_unread=2, todo_count=1,
                        in_progress_count=1, resolved_count=0, average_progress=50)
        other = self.runtime.projects.create(1, {'folder': 'MetricsOther', 'name': 'Other'})['id']
        self.seed([('resolved', 100, None, 1)], project=other)
        foreign = self.admin.get(f'/api/v1/projects/{other}/tasks')
        self.assertEqual(foreign.status_code, 200, foreign.json)
        self.assertEqual(foreign.json['counts'], dict(total=1, open_count=0, relevant_unread=1,
            todo_count=0, in_progress_count=0, resolved_count=1, average_progress=100))
        denied = self.member.get(f'/api/v1/projects/{other}/tasks')
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn('counts', denied.json)
        self.assertEqual(self.metrics()['counts'], expected)
        self.assertEqual(self.guest.get(self.base).status_code, 401)
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        self.assertEqual(self.metrics(self.guest)['counts'], dict(expected, relevant_unread=1))
        fixture.set_guest_policy('Fixture', allow_guest_edit=False)
        self.assertEqual(self.guest.get(self.base).status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        denied = self.member.get(self.base)
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn('counts', denied.json)
        with self.assertRaises(EditError) as blocked:
            self.runtime.tasks.read(Actor(2), self.project)
        self.assertEqual(blocked.exception.code, 'forbidden')

    def test_metrics_and_page_share_one_read_snapshot(self):
        identities = self.seed([('todo', 0, None, 1), ('in_progress', 50, None, 1), ('resolved', 100, None, 1)])
        original = TasksRepository.counts

        def interleave(repo, project, actor):
            counts = original(repo, project, actor)
            with fixture.data().connection() as conn:
                added = insert_task(conn, self.project, title='Concurrent metric', created_by=1, assign_everyone=1).lastrowid
                conn.execute('UPDATE translator_tasks SET progress=80 WHERE id=?', (added,))
                conn.execute("UPDATE translator_tasks SET progress=40,status='in_progress' WHERE id=?", (identities[0],))
                conn.execute('INSERT INTO task_reads(actor_key,task_id) VALUES (?,?)', (actor.key, identities[0]))
            return counts

        with patch.object(TasksRepository, 'counts', interleave):
            before = self.metrics()
        self.assertEqual(before['counts'], dict(total=3, open_count=2, relevant_unread=3, todo_count=1,
            in_progress_count=1, resolved_count=1, average_progress=50))
        self.assertEqual(before['total'], 3)
        self.assertEqual({row['id'] for row in before['tasks']}, set(identities))
        self.assertEqual(next(row['progress'] for row in before['tasks'] if row['id'] == identities[0]), 0)
        self.assertEqual(self.metrics()['counts'], dict(total=4, open_count=3, relevant_unread=3, todo_count=1,
            in_progress_count=2, resolved_count=1, average_progress=68))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
