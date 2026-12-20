"""Portable provenance tests use only disposable SQLite databases."""
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import TestCase

from scriptneko.adapters.persistence.migrations import MIGRATIONS, Migration, migrate
from scriptneko.adapters.persistence.package_people import (
    package_people, create_person, attribute, export_person, label_sql,
    record_poll_vote, portable_poll_votes,
)
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.dialogue_discussion import DiscussionRepository
from scriptneko.adapters.persistence.review_discussion import ReviewRepository
from scriptneko.adapters.persistence.dialogue_queries import DialogueQueriesRepository
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.adapters.persistence.statistics import StatisticsRepository
from scriptneko.adapters.persistence.chat import ChatRepository
from scriptneko.adapters.persistence.file_catalog import FileCatalogRepository
from scriptneko.adapters.persistence.file_workflow import FileWorkflowRepository
from scriptneko.services.edits import Actor, EditError


V42 = (*MIGRATIONS[:41], Migration(42, 'portable-project-participants', package_people, True))


class PortablePeopleTests(TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'synthetic.db'
        # Repositories exercise the current schema; migration-specific tests
        # below still build V41 and apply the frozen V42 registry explicitly.
        migrate(self.path)
        self.conn = connect(self.path)
        self.addCleanup(self.conn.close)
        self.conn.executemany('INSERT INTO translator_users(id,username,password_hash,role) VALUES (?,?,?,?)',
                             [(1, 'Local admin', 'synthetic hash', 'admin'), (2, 'Local member', 'synthetic hash', 'translator')])
        self.conn.executemany('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             [('project', 'Portable', 'portable', '{"folder":"Portable"}'),
                              ('other', 'Other', 'other', '{"folder":"Other"}')])
        self.conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('document','project','a.json')")
        self.entry_id = self.conn.execute("""INSERT INTO translator_editor_entries(document_id,unit_id,source_text,target_text)
            VALUES ('document','line','Original','Translated')""").lastrowid
        self.entry = dict(id=self.entry_id, document_id='document', unit_id='line')
        self.alice = create_person(self.conn, 'project', 'Original Alice', 'user:21')
        self.bob = create_person(self.conn, 'project', 'Original Bob', 'user:22', 2)

    def task(self):
        snapshot = dict(version=1, project_id='project', folder='Portable', document_id=None,
                        entry_id=None, file_key=None, unit_id=None)
        identity = self.conn.execute("""INSERT INTO translator_tasks(project_id,title,context_snapshot,kind)
            VALUES ('project','Imported poll',?,'poll')""", (json.dumps(snapshot),)).lastrowid
        self.conn.execute('INSERT INTO task_polls(task_id) VALUES (?)', (identity,))
        options = [self.conn.execute('INSERT INTO task_poll_options(task_id,position,text) VALUES (?,?,?)',
                                    (identity, position, text)).lastrowid for position, text in enumerate(('Yes', 'No'))]
        return identity, options

    def history(self, person, user_id=None):
        identity = self.conn.execute('INSERT INTO translator_editor_history(entry_id,user_id,new_text) VALUES (?,?,?)',
                                     (self.entry_id, user_id, 'Translated')).lastrowid
        attribute(self.conn, 'translator_editor_history', identity, 'user_id', person)
        return identity

    def test_original_history_comment_entry_labels_and_distinct_contributor_counts(self):
        self.history(self.alice)
        self.history(self.alice)
        self.history(self.bob, 2)
        attribute(self.conn, 'translator_editor_entries', self.entry_id, 'last_edited_by', self.alice)
        comment = self.conn.execute("INSERT INTO translator_comments(kind,entry_id,comment_text) VALUES ('editor',?,'Old comment')",
                                    (self.entry_id,)).lastrowid
        attribute(self.conn, 'translator_comments', comment, 'user_id', self.alice)
        review = self.conn.execute("INSERT INTO translator_edit_history(document_id,unit_id,new_text) VALUES ('document','line','Reviewed')").lastrowid
        attribute(self.conn, 'translator_edit_history', review, 'user_id', self.alice)
        repo = DiscussionRepository(self.conn)
        self.assertEqual([row['username'] for row in repo.history(self.entry_id)],
                         ['Original Bob', 'Original Alice', 'Original Alice'])
        self.assertEqual(repo.comments(self.entry_id, limit=10, offset=0, around=None)['comments'][0]['username'], 'Original Alice')
        self.assertEqual(ReviewRepository(self.conn).history(self.entry)[0]['username'], 'Original Alice')
        self.assertEqual(repo.activity('project', 10, 0)[1], 4)
        rows, count = DialogueQueriesRepository(self.conn).page('project', 'filter',
                                                              dict(edited_by='Original Alice'), 10, 0)
        self.assertEqual((count, rows[0]['editor_name']), (1, 'Original Alice'))
        stats = StatisticsRepository(self.conn).page('project', 2)
        self.assertEqual(stats['leaderboard'], [{'username': 'Original Alice', 'edits': 2}, {'username': 'Original Bob', 'edits': 1}])
        self.assertEqual(stats['user'], {'edits': 1, 'comments': 0})
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 2)
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM translator_project_access').fetchone()[0], 0)
        with self.assertRaises(EditError):
            TasksRepository(self.conn).authorize(Actor(2), 'project')

    def test_task_authors_attachments_chat_and_file_assignment_are_display_only(self):
        task, _ = self.task()
        for field in ('assigned_to', 'created_by'):
            attribute(self.conn, 'translator_tasks', task, field, self.alice)
        comment = self.conn.execute("INSERT INTO translator_task_comments(task_id,body) VALUES (?,'Reply')", (task,)).lastrowid
        attribute(self.conn, 'translator_task_comments', comment, 'user_id', self.alice)
        upload = self.conn.execute("""INSERT INTO task_attachments(task_id,filename,size,sha256,content)
            VALUES (?,'note.txt',1,'synthetic',?)""", (task, b'x')).lastrowid
        attribute(self.conn, 'task_attachments', upload, 'user_id', self.bob)
        for person in (self.alice, self.bob):
            event = self.conn.execute("INSERT INTO task_activity(task_id,action,revision,changes) VALUES (?,'created',0,'{}')", (task,)).lastrowid
            attribute(self.conn, 'task_activity', event, 'user_id', person)
        tasks = TasksRepository(self.conn)
        self.assertEqual(tasks.get('project', task)['assignee_username'], 'Original Alice')
        self.assertEqual(tasks.get('project', task)['creator_username'], 'Original Alice')
        self.assertFalse(tasks.can_assign('project', 2))
        self.assertEqual(tasks.comments(task, limit=10, offset=0, around=None)['comments'][0]['username'], 'Original Alice')
        self.assertEqual(tasks.attachments(task)[0]['username'], 'Original Bob')
        events = tasks.activity(task, limit=10, offset=0, around=None, q='original')
        self.assertEqual(events['total'], 2)
        self.assertEqual([row['username'] for row in events['authors']], ['Original Alice', 'Original Bob'])
        group = self.conn.execute("INSERT INTO translator_chat_groups(project_id,name) VALUES ('project','Imported group')").lastrowid
        message = self.conn.execute("INSERT INTO translator_chat_group_messages(group_id,body) VALUES (?,'Historical text')", (group,)).lastrowid
        attribute(self.conn, 'translator_chat_group_messages', message, 'from_user_id', self.alice)
        self.assertEqual(ChatRepository(self.conn).thread('group', group, 1, 0, 10)[0]['from_username'], 'Original Alice')
        self.conn.execute("INSERT INTO translator_file_assignments(document_id,user_id,assigned_at) VALUES ('document',NULL,'2020-01-02')")
        attribute(self.conn, 'translator_file_assignments', 'document', 'user_id', self.alice)
        expected = {'user_id': None, 'username': 'Original Alice'}
        self.assertEqual(FileCatalogRepository(self.conn).files('project')['a.json']['assigned_to'], expected)
        self.assertEqual(FileWorkflowRepository(self.conn).snapshot({'document_id': 'document', 'file_key': 'a.json'})['assigned_to'], expected)
        tasks.update(task, {'title': 'Changed description'})
        self.assertEqual(tasks.get('project', task)['assignee_username'], 'Original Alice')
        tasks.update(task, {'assigned_to': 2})
        self.assertEqual(tasks.get('project', task)['assignee_username'], 'Local member')

    def test_votes_have_correct_totals_explicit_mapped_ownership_and_reexport(self):
        task, options = self.task()
        record_poll_vote(self.conn, task, self.alice, options[0], '2020-01-01')
        record_poll_vote(self.conn, task, self.bob, options[1], '2020-01-02')
        repo = TasksRepository(self.conn)
        self.assertEqual((repo.poll(task, 1)['total_votes'], repo.poll(task, 1)['my_option_id']), (2, None))
        self.assertEqual(repo.poll(task, 2)['my_option_id'], options[1])
        self.assertEqual(len(portable_poll_votes(self.conn, [task])), 2)
        same_account = create_person(self.conn, 'project', 'Bob old identity', 'user:23', 2)
        record_poll_vote(self.conn, task, same_account, options[0], '2021-01-01')
        self.assertEqual(repo.poll(task, 2)['total_votes'], 2)
        self.assertEqual(repo.poll(task, 2)['my_option_id'], options[0])
        self.conn.execute('INSERT INTO task_poll_votes(task_id,user_id,option_id) VALUES (?,?,?)', (task, 2, options[1]))
        self.assertEqual(repo.poll(task, 2)['total_votes'], 2)
        self.assertEqual(len(portable_poll_votes(self.conn, [task])), 1)
        repo.vote(task, 2, None)
        self.assertEqual((repo.poll(task, 2)['total_votes'], repo.poll(task, 2)['my_option_id']), (1, None))
        self.assertEqual(portable_poll_votes(self.conn, [task])[0]['participant']['label'], 'Original Alice')
        self.conn.execute('DELETE FROM translator_tasks WHERE id=?', (task,))
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM package_poll_votes').fetchone()[0], 0)

    def test_attributions_validate_targets_preserve_null_fk_reexports_and_cleanup(self):
        history = self.history(self.alice)
        original = export_person(self.conn, 'translator_editor_history', history, 'user_id')
        self.assertEqual(original['label'], 'Original Alice')
        self.assertIsNone(self.conn.execute('SELECT user_id FROM translator_editor_history WHERE id=?', (history,)).fetchone()[0])
        alien = create_person(self.conn, 'other', 'Other contributor', 'user:1')
        for args in [('translator_users', 1, 'password_hash', self.alice),
                     ('translator_editor_history', history, 'bad; DROP TABLE projects', self.alice),
                     ('translator_editor_history', history, 'user_id', alien),
                     ('translator_editor_history', True, 'user_id', self.alice)]:
            with self.assertRaises(ValueError):
                attribute(self.conn, *args)
        with self.assertRaises(ValueError):
            label_sql('translator_editor_history', 'h; DROP TABLE projects', 'user_id', 'u.username')
        with self.assertRaises(ValueError):
            create_person(self.conn, 'project', 'Invalid', 'user:5', 999)
        self.conn.execute('DELETE FROM translator_editor_history WHERE id=?', (history,))
        self.assertIsNone(export_person(self.conn, 'translator_editor_history', history, 'user_id'))
        task, options = self.task()
        with self.assertRaises(ValueError):
            record_poll_vote(self.conn, task, alien, options[0])
        with self.assertRaises(sqlite3.IntegrityError):
            record_poll_vote(self.conn, task, self.alice, 999)
        self.assertEqual(list(self.conn.execute('PRAGMA foreign_key_check')), [])


class PortablePeopleMigrationTests(TestCase):
    def test_account_deletion_retains_chat_and_assignment_and_high_water_id(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'synthetic.db'
            migrate(path, migrations=MIGRATIONS[:41])
            with connect(path) as conn:
                conn.execute("INSERT INTO translator_users(id,username,password_hash) VALUES (1,'Synthetic','hash')")
                conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES ('p','Portable','portable','{}')")
                conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('d','p','a.json')")
                conn.execute("INSERT INTO translator_file_assignments(document_id,user_id,assigned_by,assigned_at) VALUES ('d',1,1,'2020-01-01')")
                conn.execute("INSERT INTO translator_chat_groups(id,project_id,name) VALUES (1,'p','Group')")
                conn.execute("INSERT INTO translator_chat_group_messages(id,group_id,from_user_id,body) VALUES (51,1,1,'Retain')")
                conn.execute("INSERT INTO translator_chat_group_messages(id,group_id,from_user_id,body) VALUES (99,1,1,'Remove')")
                conn.execute('DELETE FROM translator_chat_group_messages WHERE id=99')
                conn.commit()
            self.assertEqual(migrate(path, migrations=V42), 1)
            with connect(path) as conn:
                self.assertEqual(conn.execute("SELECT seq FROM sqlite_sequence WHERE name='translator_chat_group_messages'").fetchone()[0], 99)
                conn.execute('DELETE FROM translator_users WHERE id=1')
                self.assertEqual(tuple(conn.execute('SELECT id,from_user_id,body FROM translator_chat_group_messages').fetchone()), (51, None, 'Retain'))
                self.assertEqual(tuple(conn.execute('SELECT user_id,assigned_by,assigned_at FROM translator_file_assignments').fetchone()), (None, 1, '2020-01-01'))
                self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
                conn.commit()
            self.assertEqual(migrate(path, migrations=V42), 0)
