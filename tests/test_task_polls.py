"""Poll contract on isolated local/team apps: identities, receipts and transaction races."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def poll(self, client=None, **values):
        result = self.create(client, kind='poll', poll_options=['Tak', 'Nie'], **values)
        self.assertEqual(result.status_code, 200, result.json)
        url = self.base + '/' + str(result.json['task_id'])
        return result.json['task_id'], url, self.admin.get(url).json['task']['poll']['options']

    def vote(self, url, option_id, client=None, **values):
        return (client or self.member).put(url + '/poll/vote', json={'option_id':option_id, 'operation_id':uuid4().hex, **values})

    def test_create_vote_change_withdraw_exact_receipt_and_result_contract(self):
        identity, url, options = self.poll()
        self.assertEqual(self.member.get(url).json['task']['kind'], 'poll')
        command = dict(option_id=options[0]['id'], operation_id=uuid4().hex)
        saved = self.member.put(url + '/poll/vote', json=command)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.member.put(url + '/poll/vote', json=command).json, saved.json)
        self.assertEqual(self.member.put(url + '/poll/vote', json=dict(command, option_id=options[1]['id'])).status_code, 409)
        self.assertEqual(self.vote(url, options[1]['id'], self.admin).status_code, 200)
        own = self.member.get(url).json['task']
        self.assertEqual((own['revision'], own['poll']['total_votes'], own['poll']['my_option_id']), (0, 2, options[0]['id']))
        self.assertEqual([option['votes'] for option in own['poll']['options']], [1, 1])
        self.assertNotIn('user_id', json.dumps(own['poll']))
        schema = json.loads((Path(__file__).parents[1] / 'schemas/tasks.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema | {'$ref':'#/components/schemas/Task'}).validate(own)
        self.assertEqual(self.vote(url, options[1]['id']).status_code, 200)
        self.assertEqual(self.member.get(url).json['task']['poll']['total_votes'], 2)
        self.assertEqual(self.vote(url, None).status_code, 200)
        self.assertEqual(self.member.get(url).json['task']['poll']['my_option_id'], None)
        self.assertEqual(self.member.get(url).json['task']['poll']['total_votes'], 1)
        reply = self.member.post(url + '/comments', json=dict(text='Discussion still works', operation_id=uuid4().hex))
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(self.member.get(url + '/comments').json['total'], 1)

    def test_cross_poll_options_forged_identity_validation_and_immutable_choices(self):
        identity, url, options = self.poll()
        _, other, foreign = self.poll(title='Other')
        for payload in (
            dict(option_id=foreign[0]['id']), dict(option_id=True), dict(option_id=10**50),
            dict(option_id=options[0]['id'], user_id=1), dict(option_id=options[0]['id'], extra='x'),
        ):
            response = self.member.put(url + '/poll/vote', json=dict(operation_id=uuid4().hex, **payload))
            self.assertEqual((response.status_code, response.json['code']), (400, 'invalid'), payload)
        self.assertEqual(self.member.put(url + '/poll/vote?x=1', json=dict(option_id=None, operation_id=uuid4().hex)).status_code, 400)
        self.assertEqual(self.admin.patch(url, json=dict(poll_options=['Rewrite', 'Answers'], expected_revision=0, operation_id=uuid4().hex)).status_code, 400)
        for values in (dict(kind=[]), dict(kind='wrong'), dict(kind='poll', poll_options=['One']),
                       dict(kind='poll', poll_options=['Same', 'same']), dict(kind='poll', poll_options=['Ａ', 'a']),
                       dict(kind='poll', poll_options=['', 'Other']), dict(kind='poll', poll_options=['x'*201, 'Other']),
                       dict(kind='task', poll_options=['A', 'B'])):
            self.assertEqual(self.create(**values).status_code, 400, values)
        ordinary = self.create().json['task_id']
        response = self.vote(self.base + '/' + str(ordinary), options[0]['id'])
        self.assertEqual((response.status_code, response.json['code']), (400, 'invalid'))
        with fixture.data().connection() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('INSERT INTO task_poll_votes(task_id,user_id,option_id) VALUES (?,?,?)', (identity, 2, foreign[0]['id']))

    def test_close_owner_acl_guest_account_revocation_and_retry(self):
        identity, url, options = self.poll()
        close = dict(closed=True, expected_revision=0, operation_id=uuid4().hex)
        self.assertEqual(self.member.patch(url + '/poll', json=close).status_code, 403)
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        self.assertFalse(self.guest.get(url).json['task']['poll']['can_vote'])
        self.assertEqual(self.vote(url, options[0]['id'], self.guest).status_code, 403)
        saved = self.admin.patch(url + '/poll', json=close)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.admin.patch(url + '/poll', json=close).json, saved.json)
        self.assertEqual(saved.json['revision'], 1)
        self.assertEqual(self.vote(url, options[0]['id']).status_code, 409)
        self.assertEqual(self.admin.patch(url + '/poll', json=dict(closed=False, expected_revision=0, operation_id=uuid4().hex)).status_code, 409)
        self.assertEqual(self.admin.patch(url + '/poll', json=dict(closed=False, expected_revision=1, operation_id=uuid4().hex)).status_code, 200)
        command = dict(option_id=options[0]['id'], operation_id=uuid4().hex)
        vote = self.member.put(url + '/poll/vote', json=command)
        self.assertEqual(vote.status_code, 200)
        fixture.set_guest_policy('Fixture', allow_guest_edit=False)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.put(url + '/poll/vote', json=command).status_code, 403)
        self.assertEqual(self.member.get(url).status_code, 403)
        self.runtime.projects.assign(1, self.project, 2)
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        with self.assertRaises(EditError):
            self.runtime.tasks.poll_command(Actor(2), self.project, identity, 'vote', command)

    def test_votes_rollback_and_cascade_preserve_operation_receipts(self):
        identity, url, options = self.poll()
        token = uuid4().hex
        with patch.object(TasksRepository, 'record', side_effect=RuntimeError('Synthetic receipt failure')):
            with self.assertRaises(RuntimeError):
                self.vote(url, options[0]['id'], operation_id=token)
        self.assertEqual(self.admin.get(url).json['task']['poll']['total_votes'], 0)
        with fixture.data().connection() as conn:
            self.assertIsNone(conn.execute('SELECT 1 FROM task_operations WHERE operation_id=?', (token,)).fetchone())
        command = dict(option_id=options[0]['id'], operation_id=token)
        saved = self.member.put(url + '/poll/vote', json=command)
        self.assertEqual(saved.status_code, 200)
        deletion = dict(expected_revision=0, operation_id=uuid4().hex)
        self.assertEqual(self.admin.delete(url, json=deletion).status_code, 200)
        self.assertEqual(self.member.put(url + '/poll/vote', json=command).json, saved.json)
        with fixture.data().connection() as conn:
            for table in ('task_polls', 'task_poll_options', 'task_poll_votes'):
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM '+table).fetchone()[0], 0)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])

    def test_concurrent_duplicate_same_account_and_close_vote_race(self):
        identity, url, options = self.poll()
        command = dict(option_id=options[0]['id'], operation_id=uuid4().hex)
        with patch.object(self.runtime.tasks, 'publish', side_effect=RuntimeError('Hint offline')) as publish:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: self.runtime.tasks.poll_command(Actor(2), self.project, identity, 'vote', command), range(2)))
            self.assertEqual(results[0], results[1])
            publish.assert_called_once()
        self.assertEqual(self.admin.get(url).json['task']['poll']['total_votes'], 1)
        close = dict(closed=True, expected_revision=0, operation_id=uuid4().hex)
        change = dict(option_id=options[1]['id'], operation_id=uuid4().hex)
        def run(action):
            try:
                return self.runtime.tasks.poll_command(Actor(1 if action=='close' else 2), self.project, identity, action, close if action=='close' else change)
            except EditError as error:
                return {'code': error.code}
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, ['close', 'vote']))
        self.assertTrue(results[0]['success'])
        self.assertTrue(results[1].get('success') or results[1].get('code')=='conflict')
        poll = self.admin.get(url).json['task']['poll']
        self.assertTrue(poll['closed'])
        self.assertEqual(poll['total_votes'], 1)
        self.assertEqual(self.vote(url, options[0]['id']).status_code, 409)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'


class MigrationTests(TestCase):
    def test_v38_poll_upgrade_defaults_rollback_idempotence_and_foreign_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory)/'fixture.sqlite3'
            migrate(database, migrations=MIGRATIONS[:38])
            with connect(database) as conn:
                conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES ('p','Fixture','fixture','{}')")
                conn.execute("INSERT INTO translator_tasks(project_id,title,context_snapshot) VALUES ('p','Retained',?)", (json.dumps(dict(version=1, project_id='p', folder='Fixture', document_id=None, entry_id=None, file_key=None, unit_id=None)),))
            def fail(conn, projects_file):
                MIGRATIONS[38].apply(conn, projects_file)
                raise RuntimeError('Interrupted upgrade')
            with self.assertRaises(RuntimeError):
                migrate(database, migrations=(*MIGRATIONS[:38], replace(MIGRATIONS[38], apply=fail)))
            with connect(database) as conn:
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 38)
                self.assertNotIn('kind', [row['name'] for row in conn.execute('PRAGMA table_info(translator_tasks)')])
            self.assertEqual(migrate(database), len(MIGRATIONS)-38)
            self.assertEqual(migrate(database), 0)
            with connect(database) as conn:
                self.assertEqual(conn.execute('SELECT kind,title FROM translator_tasks').fetchone()['kind'], 'task')
                self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
