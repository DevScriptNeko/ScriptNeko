"""Real messages/ACL: bounded read statements without changing chat projections."""
from functools import partial
from pathlib import Path
import tempfile
import unittest

from scriptneko.adapters.persistence.chat import ChatWork
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.chat import Chat
from scriptneko.services.edits import Actor, EditError


class ChatReadBatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'translator.db'
        migrate(self.database)
        with connect(self.database) as connection:
            connection.executemany('INSERT INTO translator_users(id,username,password_hash,role,is_active) VALUES (?,?,?,?,?)',
                                   [(1, 'Owner', 'synthetic', 'admin', 1), (2, 'Member', 'synthetic', 'translator', 1),
                                    (3, 'Inactive retained', 'synthetic', 'translator', 0)])
        self.work = partial(ChatWork, self.database)
        self.chat = Chat(self.work, lambda *args: None, lambda user: False, lambda *args: None)

    def project(self, identity='a' * 32, metadata='{}', grant=True):
        with connect(self.database) as connection:
            connection.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                               (identity, identity, identity, metadata))
            if grant:
                connection.execute('INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (2,?,1)', (identity,))
        return identity

    def groups(self, project, count):
        result = []
        with connect(self.database) as connection:
            for index in range(count):
                group = connection.execute('INSERT INTO translator_chat_groups(project_id,name,created_by) VALUES (?,?,1)',
                                           (project, f'Group {index:04}')).lastrowid
                result.append(group)
                connection.executemany('INSERT INTO translator_chat_group_members(group_id,user_id) VALUES (?,?)',
                                       [(group, user) for user in (1, 2, 3)])
                messages = []
                for sender in (1, 2, 3):
                    messages.append(connection.execute('INSERT INTO translator_chat_group_messages(group_id,from_user_id,body) VALUES (?,?,?)',
                                                       (group, sender, 'Stored message')).lastrowid)
                connection.execute('INSERT INTO translator_chat_group_reads VALUES (?,2,?)', (group, messages[0]))
        return result

    def test_one_fifty_five_hundred_groups_use_bounded_reads_with_exact_members_unread_order(self):
        counts = []
        for index, total in enumerate((1, 50, 500)):
            project = self.project(str(index) * 32)
            identities = self.groups(project, total)
            statements = []
            database = self.database

            class TracedWork(ChatWork):
                def __enter__(self):
                    super().__enter__()
                    self.connection.set_trace_callback(statements.append)
                    return self

            chat = Chat(partial(TracedWork, database), lambda *args: None, lambda user: False, lambda *args: None)
            contacts = chat.contacts(Actor(2), project)
            groups = chat.groups(Actor(1), project)['groups']
            counts.append(sum(statement.lstrip().startswith('SELECT') for statement in statements))
            self.assertEqual([row['id'] for row in contacts['groups']], identities)
            self.assertEqual([row['unread'] for row in contacts['groups']], [1] * total)
            self.assertEqual([row['id'] for row in groups], identities)
            for group in groups:
                self.assertEqual(group['members'], [{'id': 3, 'username': 'Inactive retained'},
                                                   {'id': 2, 'username': 'Member'}, {'id': 1, 'username': 'Owner'}])
        self.assertEqual(len(set(counts)), 1)
        # Global/project module ceilings add seven fixed authority reads. The
        # total still must be identical for one, fifty and five hundred groups.
        self.assertLessEqual(counts[0], 27)

    def test_unread_preserves_dm_and_current_project_membership_policy(self):
        visible = self.project()
        group = self.groups(visible, 1)[0]
        disabled = self.project('b' * 32, '{"allow_chat":false}')
        self.groups(disabled, 1)
        self.groups(self.project('c' * 32, None), 1)
        self.groups(self.project('d' * 32, grant=False), 1)
        with connect(self.database) as connection:
            connection.execute('INSERT INTO translator_chat_messages(from_user_id,to_user_id,body) VALUES (1,2,?)', ('DM',))
        self.assertEqual(self.chat.unread(Actor(2))['count'], 2)
        # Project module ceilings also apply to administrators. The two enabled
        # retained projects each contribute two incoming messages.
        self.assertEqual(self.chat.unread(Actor(1))['count'], 4)
        with self.assertRaises(EditError) as denied:
            self.chat.contacts(Actor(1), disabled)
        self.assertEqual(denied.exception.code, 'forbidden')
        with connect(self.database) as connection:
            connection.execute('DELETE FROM translator_chat_group_members WHERE group_id=? AND user_id=2', (group,))
        self.assertEqual(self.chat.contacts(Actor(2), visible)['groups'], [])
        self.assertEqual(self.chat.unread(Actor(2))['count'], 1)
        with connect(self.database) as connection:
            connection.execute('DELETE FROM translator_project_access WHERE project_id=? AND user_id=2', (visible,))
        with self.assertRaises(EditError):
            self.chat.contacts(Actor(2), visible)
        # No enabled shared project remains to authorize the global DM counter.
        self.assertEqual(self.chat.unread(Actor(2))['count'], 0)
        with connect(self.database) as connection:
            connection.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        with self.assertRaises(EditError):
            self.chat.unread(Actor(2))

    def test_contact_previews_are_latest_bounded_authorized_and_never_mark_read(self):
        project = self.project()
        group = self.groups(project, 1)[0]
        other = self.groups(self.project('f' * 32, grant=False), 1)[0]
        with connect(self.database) as connection:
            connection.execute('INSERT INTO translator_users(id,username,password_hash,role,is_active) VALUES (4,?,?,?,1)',
                               ('Unrelated', 'synthetic', 'translator'))
        with self.work(write=True) as work:
            work.chat.send('user', 2, 1, 'Earlier received')
            latest = work.chat.send('user', 1, 2, ' Latest\n  outgoing ' + 'x' * 220)
            work.chat.send('user', 2, 4, 'Private unrelated sender')
            group_latest = work.chat.send('group', group, 2, 'Group latest <img>')
            work.chat.send('group', other, 1, 'Not authorized')
            work.commit()
        unread = self.chat.unread(Actor(2))['count']
        contacts = self.chat.contacts(Actor(2), project)
        self.assertEqual([user['id'] for user in contacts['users']], [1])
        preview = contacts['users'][0]['last_message']
        self.assertEqual(preview['id'], latest['id'])
        self.assertEqual(preview['from_user_id'], 2)
        self.assertEqual(preview['from_username'], 'Member')
        self.assertEqual(len(preview['excerpt']), 160)
        self.assertTrue(preview['excerpt'].startswith('Latest outgoing '))
        self.assertTrue(preview['excerpt'].endswith('…'))
        self.assertNotIn('body', preview)
        self.assertEqual([row['id'] for row in contacts['groups']], [group])
        self.assertEqual(contacts['groups'][0]['last_message']['id'], group_latest['id'])
        self.assertEqual(self.chat.unread(Actor(2))['count'], unread)

    def test_empty_contacts_have_null_preview_and_removed_member_cannot_read_snippet(self):
        project = self.project()
        group = self.groups(project, 1)[0]
        self.assertIsNone(self.chat.contacts(Actor(2), project)['users'][0]['last_message'])
        with connect(self.database) as connection:
            connection.execute('DELETE FROM translator_chat_group_members WHERE group_id=? AND user_id=2', (group,))
        self.assertEqual(self.chat.contacts(Actor(2), project)['groups'], [])

    def test_group_author_send_and_replay_never_add_own_unread_or_deliver_to_author(self):
        project = self.project()
        events = []
        chat = Chat(self.work, lambda *args, **kwargs: events.append((args, kwargs)), lambda user: False, lambda *args: None)
        group = chat.mutate(Actor(1), project, 'create', {'name':'Own message', 'member_ids':[2], 'operation_id':'create-own-message-0001'})['group_id']
        events.clear()
        # A genuine earlier incoming message must stay unread when I send my own.
        chat.mutate(Actor(2), project, 'send', {'body':'Incoming', 'operation_id':'incoming-own-message-0001'}, group, 'group')
        self.assertEqual(chat.unread(Actor(1))['count'], 1)
        events.clear()
        command = {'body':'My own reply', 'operation_id':'send-own-message-0001'}
        first = chat.mutate(Actor(1), project, 'send', command, group, 'group')
        replay = chat.mutate(Actor(1), project, 'send', command, group, 'group')
        self.assertEqual(first, replay)
        self.assertEqual(chat.unread(Actor(1))['count'], 1)
        self.assertEqual(chat.unread(Actor(2))['count'], 1)
        self.assertEqual(chat.contacts(Actor(1), project)['groups'][0]['unread'], 1)
        self.assertEqual([args[0] for args, _ in events], [2])
        with connect(self.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_chat_group_reads').fetchone()[0], 0)
