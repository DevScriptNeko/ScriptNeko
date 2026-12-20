"""Notifications and live delivery recheck module ceilings on disposable data."""

from base64 import b64decode
from io import BytesIO
import json
from uuid import uuid4

import test_plugin_app as fixture
from fixture_data import context_snapshot, insert_task
from scriptneko.services.edits import Actor


PNG = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGP4/x8AAwAB//wl3FEAAAAASUVORK5CYII=')


class ModuleDeliveryTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin, self.member = self.app.test_client(), self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, 'Fixture', 1)
        self.pid = fixture.project_id()
        fixture.set_project_features('Fixture', allow_graphics=True)
        self.runtime.editing.import_units(Actor(1), *fixture.document('Fixture', 'story.json'),
                                         [{'unit_id': 'first', 'source_text': 'Secret dialogue', 'order': 0}])
        self.entry = self.runtime.editing.entries(*fixture.document('Fixture', 'story.json'))[0]
        with fixture.data().connection() as conn:
            self.did = conn.execute('SELECT document_id FROM translator_editor_entries WHERE id=?',
                                    (self.entry['id'],)).fetchone()[0]
            self.tid = insert_task(conn, self.pid, document_id=self.did,
                                   entry_id=self.entry['id'], title='Private task', created_by=1).lastrowid

    def set_modules(self, kind='account', subject=2, **changes):
        current = self.runtime.module_access.read(1, kind, subject)
        return self.runtime.module_access.update(1, kind, subject,
            dict(operation_id=uuid4().hex, revision=current['revision'], modules=current['modules'] | changes))

    def socket(self, client):
        socket = self.runtime.socketio.test_client(self.app, flask_test_client=client)
        self.addCleanup(lambda: socket.disconnect() if socket.is_connected() else None)
        self.assertTrue(socket.is_connected())
        self.assertTrue(socket.emit('account.v1.subscribe', {}, callback=True)['success'])
        joined = socket.emit('presence.v1.join', {'project_id': self.pid}, callback=True)
        self.assertTrue(joined['success'], joined)
        socket.get_received()
        return socket, joined

    def seed_notification(self, kind, *, uid=2, gid=None):
        with fixture.data().connection() as conn:
            did = self.did if kind in {'task', 'entry'} else None
            eid = self.entry['id'] if kind in {'task', 'entry'} else None
            tid = self.tid if kind == 'task' else None
            snapshot = (json.dumps(dict(version=1, project_id=self.pid, project_folder='Fixture',
                                        graphic_id=gid, version_id=None, comment_id=None))
                        if kind == 'graphic' else context_snapshot(conn, self.pid, did, eid,
                                                                   task_id=tid, notification=True))
            return conn.execute('''INSERT INTO translator_editor_notifications
                (user_id,project_id,document_id,entry_id,task_id,target_kind,context_snapshot,message)
                VALUES (?,?,?,?,?,?,?,?)''',
                (uid, self.pid, did if kind == 'entry' else None,
                 eid if kind == 'entry' else None, tid, kind, snapshot, 'secret-' + kind)).lastrowid

    def test_hidden_notifications_are_filtered_before_count_page_and_mark(self):
        entries = [self.seed_notification('entry') for _ in range(14)]
        tasks = [self.seed_notification('task') for _ in range(25)]
        old = self.member.get('/api/v1/notifications').json
        self.set_modules(tasks=False)
        self.assertEqual(self.member.get('/api/v1/notifications',
                                        query_string={'cursor': old['next_cursor']}).status_code, 409)
        page = self.member.get('/api/v1/notifications').json
        self.assertEqual(page['unread'], 14)
        self.assertEqual(len(page['notifications']), 10)
        rows = page['notifications']
        later = self.member.get('/api/v1/notifications', query_string={'cursor': page['next_cursor']}).json
        rows += later['notifications']
        self.assertEqual({item['id'] for item in rows}, set(entries))
        self.assertIsNone(later['next_cursor'])
        self.assertNotIn('secret-task', json.dumps(rows))
        self.assertEqual(self.member.put('/api/v1/notifications/' + str(tasks[0]) + '/read-state',
                                        json={'read': True}).status_code, 404)
        self.assertEqual(self.member.put('/api/v1/notifications/read-state',
                                        json={'snapshot': page['snapshot']}).status_code, 200)
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute("SELECT SUM(is_read) FROM translator_editor_notifications WHERE target_kind='task'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT SUM(is_read) FROM translator_editor_notifications WHERE target_kind='entry'").fetchone()[0], 14)

    def test_project_off_applies_to_admin_and_task_links_do_not_reveal_dialogues(self):
        self.seed_notification('task')
        self.seed_notification('entry', uid=1)
        self.set_modules(dialogues=False)
        row = self.member.get('/api/v1/notifications').json['notifications'][0]
        for key in ('document_id', 'file_key', 'entry_id', 'unit_id'):
            self.assertIsNone(row[key])
        self.assertIn('task=', row['editor_url'])
        self.set_modules('project', self.pid, dialogues=False)
        self.assertEqual(self.admin.get('/api/v1/notifications').json['unread'], 0)
        self.assertEqual(self.admin.get('/api/v1/notifications').json['notifications'], [])

    def test_graphic_notifications_disappear_without_changing_original_content(self):
        asset = self.runtime.project_graphics.import_asset(Actor(1), self.pid,
            dict(operation_id=uuid4().hex, name='menu.png'), BytesIO(PNG), 'menu.png')
        identity = self.seed_notification('graphic', gid=asset['graphic']['id'])
        self.assertEqual(self.member.get('/api/v1/notifications').json['unread'], 1)
        self.set_modules(graphics=False)
        self.assertEqual(self.member.get('/api/v1/notifications').json['unread'], 0)
        self.assertEqual(self.member.get('/api/v1/notifications').json['notifications'], [])
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT is_read,message FROM translator_editor_notifications WHERE id=?',
                                          (identity,)).fetchone()[1], 'secret-graphic')

    def test_current_event_modules_block_existing_socket_and_deliver_safe_invalidation(self):
        socket, joined = self.socket(self.member)
        self.set_modules(dialogues=False, tasks=False, translation=False, graphics=False, chat=False)
        changed = [item for item in socket.get_received() if item['name'] == 'modules.v1.changed']
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]['args'][0]['subject_id'], 2)
        self.assertIn('subscription_id', changed[0]['args'][0])
        for event in ('entry_updated', 'task_updated', 'dialogue_tags_changed',
                      'project_graphics_changed', 'ai_team_changed', 'translation_changed', 'chat_message'):
            self.runtime.presence.broadcast(self.pid, event, {'text': 'must not leak'})
        self.assertEqual(socket.get_received(), [])
        selection = socket.emit('presence.v1.select', dict(project_id=self.pid,
            subscription_id=joined['subscription_id'], selection_revision=1,
            document_id=self.did, entry_id=self.entry['id']), callback=True)
        self.assertEqual(selection['code'], 'forbidden')
        self.set_modules('project', self.pid, notes=False)
        event = next(row for row in socket.get_received() if row['name'] == 'modules.v1.changed')
        self.assertEqual(event['args'][0], dict(kind='project', subject_id=self.pid, project_id=self.pid))

    def test_presence_masks_selection_and_ai_resource_identifiers(self):
        admin, joined = self.socket(self.admin)
        member, _ = self.socket(self.member)
        self.assertTrue(admin.emit('presence.v1.select', dict(project_id=self.pid,
            subscription_id=joined['subscription_id'], selection_revision=1,
            document_id=self.did, entry_id=self.entry['id']), callback=True)['success'])
        self.runtime.presence.ai_participants = lambda _: [dict(participant_id='ai:fixture', kind='ai',
            resource_kind='dialogues', file_key='story.json', document_id=self.did,
            entry_id=self.entry['id'], entry_ids=[self.entry['id']]),
            dict(participant_id='ai:graphic', kind='ai', resource_kind='graphics',
                 graphic_id='f' * 32, graphic_ids=['f' * 32])]
        self.set_modules(dialogues=False, graphics=False)
        received = member.get_received()
        snapshot = next(item['args'][0] for item in reversed(received) if item['name'] == 'presence.v1.snapshot')
        self.assertFalse(any(item.get('kind') == 'ai' for item in snapshot['users']))
        self.assertTrue(all(item['entry_id'] is None and item['document_id'] is None
                            and item['file_key'] is None for item in snapshot['users']))

    def test_chat_caps_hide_counts_contacts_delivery_and_online_status(self):
        member, _ = self.socket(self.member)
        admin, _ = self.socket(self.admin)
        with fixture.data().connection() as conn:
            conn.execute("INSERT INTO translator_chat_messages(from_user_id,to_user_id,body) VALUES (1,2,'private direct')")
        self.assertEqual(self.member.get('/api/v1/chat/unread').json['count'], 1)
        self.set_modules(chat=False)
        member.get_received()
        admin.get_received()
        self.assertEqual(self.member.get('/api/v1/chat/unread').json['count'], 0)
        contacts = self.admin.get(f'/api/v1/projects/{self.pid}/chat/contacts').json
        self.assertNotIn(2, [item['id'] for item in contacts['users']])
        self.assertFalse(self.runtime.presence.is_online(2))
        self.runtime.presence.emit_to_user(2, 'chat_message', {'body': 'hidden'}, project_id=self.pid)
        self.runtime.presence.emit('account.v1.status', dict(user_id=2, online=True))
        self.assertEqual(member.get_received(), [])
        self.assertEqual(admin.get_received(), [])

