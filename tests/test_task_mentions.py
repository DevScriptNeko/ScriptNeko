"""Task mentions use current project authority and the task transaction/receipt."""
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.domain.mentions import mention_names, mentioned_account_ids
from scriptneko.services.edits import Actor


class ParserTests(TestCase):
    def test_canonical_names_quotes_broadcast_and_literal_boundaries(self):
        accounts = [dict(id=1, username='user'), dict(id=2, username='Jane Doe'),
                    dict(id=3, username='a-b'), dict(id=4, username='all'),
                    dict(id=5, username='Żaneta'), dict(id=6, username='a"b\\c')]
        for text, expected in (
            ('@USER @user @user. @user!', {1}),
            ('@ŻANETA', {5}),
            ('@"Jane Doe" @"a-b"', {2, 3}),
            ('@"all"', {4}),
            ('@all @"Jane Doe"', {1, 2, 3, 4, 5, 6}),
            ('@' + json.dumps('a"b\\c'), {6}),
            ('mail@user \\@user @@user @user-name @user.name', set()),
            ('@"bad\\q" @"\\ud800" @"Unknown Person"', set()),
        ):
            with self.subTest(text=text):
                self.assertEqual(mentioned_account_ids(text, accounts), expected)
        self.assertEqual(mention_names('@user @USER'), (False, frozenset({'user'})))


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def task(self, **values):
        response = self.create(assigned_to=None, **values)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['task_id'], f"{self.base}/{response.json['task_id']}"

    def notes(self, identity):
        with fixture.data().connection() as conn:
            return [dict(row) for row in conn.execute(
                'SELECT * FROM translator_editor_notifications WHERE task_id=? ORDER BY id', (identity,))]

    def person(self, name, *, active=True, member=True, role='translator'):
        identity = fixture.data().user(name, 'fixture-only-mention-password', role)
        if member:
            fixture.data().grant(identity, 'Fixture', 1)
        if not active:
            fixture.data().active(identity, False)
        return identity

    def test_create_current_members_only_assignment_overlap_and_exact_retry(self):
        third = self.person('Jane Doe')
        self.person('Outsider', member=False)
        self.person('Inactive', active=False)
        administrator = self.person('Other Admin', member=False, role='admin')
        operation = uuid4().hex
        response = self.create(assigned_to=2, operation_id=operation,
            body='@all @"fixture-member" @"Jane Doe" @Outsider @Inactive @"fixture-admin"')
        self.assertEqual(response.status_code, 200, response.json)
        identity = response.json['task_id']
        notes = self.notes(identity)
        self.assertEqual([note['user_id'] for note in notes], [2, third, administrator])
        self.assertTrue(all(note['project_id'] == self.project and note['target_kind'] == 'task'
                            and note['from_user_id'] == 1 for note in notes))
        repeated = self.create(assigned_to=2, operation_id=operation,
            body='@all @"fixture-member" @"Jane Doe" @Outsider @Inactive @"fixture-admin"')
        self.assertEqual(repeated.json, response.json)
        self.assertEqual(self.notes(identity), notes)

    def test_reply_concurrent_receipt_self_and_unknown_mentions(self):
        identity, url = self.task()
        command = dict(text='@"fixture-member" @"FIXTURE-MEMBER" @"fixture-admin" @Nobody', operation_id=uuid4().hex)
        def send():
            return self.runtime.tasks.mutate(Actor(1), self.project, 'reply', command, identity)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: send(), range(2)))
        self.assertEqual(first, second)
        self.assertEqual([note['user_id'] for note in self.notes(identity)], [2])
        self.assertEqual(self.admin.get(url + '/comments').json['total'], 1)
        changed = self.admin.post(url + '/comments', json=command | {'text': '@all changed'})
        self.assertEqual((changed.status_code, changed.json['code']), (409, 'operation_conflict'))
        self.assertEqual(len(self.notes(identity)), 1)

    def test_edits_notify_only_new_mentions_with_assignment_deduplication(self):
        third = self.person('Jane Doe')
        fourth = self.person('New Person')
        identity, url = self.task(body='@"fixture-member" Original')
        edit = dict(body='@"fixture-member" @"Jane Doe" Updated', expected_revision=0, operation_id=uuid4().hex)
        response = self.admin.patch(url, json=edit)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.admin.patch(url, json=edit).json, response.json)
        metadata = self.admin.patch(url, json=dict(priority='high', expected_revision=1, operation_id=uuid4().hex))
        self.assertEqual(metadata.status_code, 200, metadata.json)
        assignment = self.admin.patch(url, json=dict(body='@"Jane Doe" @"New Person"',
            assigned_to=fourth, expected_revision=2, operation_id=uuid4().hex))
        self.assertEqual(assignment.status_code, 200, assignment.json)
        self.assertEqual([note['user_id'] for note in self.notes(identity)], [2, third, fourth])

    def test_revoked_inactive_recipients_and_actor_replay_authority(self):
        revoked = self.person('Revoked')
        inactive = self.person('Inactive')
        identity, url = self.task()
        fixture.data().revoke(revoked, 'Fixture')
        fixture.data().active(inactive, False)
        response = self.admin.post(url + '/comments', json=dict(
            text='@Revoked @Inactive @"fixture-member"', operation_id=uuid4().hex))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual([note['user_id'] for note in self.notes(identity)], [2])
        operation = dict(text='@"fixture-admin"', operation_id=uuid4().hex)
        self.assertEqual(self.member.post(url + '/comments', json=operation).status_code, 200)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.member.post(url + '/comments', json=operation).status_code, 403)
        self.assertEqual([note['user_id'] for note in self.notes(identity)], [2, 1])
        self.assertEqual(self.member.get('/api/v1/notifications').json['notifications'], [])

    def test_failed_receipt_rolls_back_reply_mentions_activity_and_retries_once(self):
        identity, url = self.task()
        operation = dict(text='@"fixture-member" atomic', operation_id=uuid4().hex)
        with patch.object(TasksRepository, 'record', side_effect=sqlite3.OperationalError('Synthetic failed receipt')):
            response = self.admin.post(url + '/comments', json=operation)
        self.assertEqual(response.status_code, 503, response.json)
        self.assertEqual(self.notes(identity), [])
        self.assertEqual(self.admin.get(url + '/comments').json['total'], 0)
        self.assertEqual(self.admin.get(url + '/activity').json['total'], 1)
        saved = self.admin.post(url + '/comments', json=operation)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.admin.post(url + '/comments', json=operation).json, saved.json)
        self.assertEqual([note['user_id'] for note in self.notes(identity)], [2])
        self.assertEqual(self.admin.get(url + '/comments').json['total'], 1)

    def test_notification_events_follow_commit_deduplicate_receivers_and_ignore_receipt_replay(self):
        previous = self.runtime.tasks.notifications_changed
        emitted = []
        def changed(recipient):
            # Separate connection proves the event follows the commit boundary.
            with fixture.data().connection() as conn:
                self.assertGreater(conn.execute('SELECT COUNT(*) FROM translator_editor_notifications WHERE user_id=?', (recipient,)).fetchone()[0], 0)
            emitted.append(recipient)
        self.runtime.tasks.notifications_changed = changed
        try:
            command = dict(assigned_to=2, body='@all', operation_id=uuid4().hex)
            saved = self.create(**command)
            self.assertEqual(saved.status_code, 200, saved.json)
            self.assertEqual(emitted, [2])
            self.assertEqual(self.create(**command).json, saved.json)
            self.assertEqual(emitted, [2])
            url = f"{self.base}/{saved.json['task_id']}/comments"
            reply = dict(text='@all rollback', operation_id=uuid4().hex)
            with patch.object(TasksRepository, 'record', side_effect=sqlite3.OperationalError('Synthetic receipt failure')):
                self.assertEqual(self.admin.post(url, json=reply).status_code, 503)
            self.assertEqual(emitted, [2])
            self.assertEqual(self.admin.post(url, json=reply).status_code, 200)
            self.assertEqual(emitted, [2, 2])
        finally:
            self.runtime.tasks.notifications_changed = previous


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
