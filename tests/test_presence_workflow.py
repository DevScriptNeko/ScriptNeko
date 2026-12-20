"""Real socket sessions: versioned presence, ownership and revoked authority."""
import json
from pathlib import Path
from unittest.mock import patch
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor


class Scenarios:
    def setUp(self):
        self.app=fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.runtime=fixture.application._get_current_object()
        self.presence=self.runtime.presence
        fixture.data().grant(2,'Fixture',1)
        self.admin=self.app.test_client();self.member=self.app.test_client()
        fixture.authenticate(self.admin);fixture.authenticate(self.member,admin=False)
        self.a=self.socket(self.admin);self.m=self.socket(self.member)
        self.project=fixture.project_id()
        self.runtime.editing.import_units(Actor(1),*fixture.document('Fixture', 'a.json'),[{'unit_id':'one','source_text':'Hello','order':0}])
        self.runtime.editing.import_units(Actor(1),*fixture.document('Fixture', 'b.json'),[{'unit_id':'two','source_text':'Other','order':0}])
        self.entry=self.runtime.editing.entries(*fixture.document('Fixture', 'a.json'))[0]
        self.other=self.runtime.editing.entries(*fixture.document('Fixture', 'b.json'))[0]
        with self.runtime.project_work() as work:
            self.docs={r['file_key']:r['id'] for r in work.connection.execute('SELECT id,file_key FROM documents WHERE project_id=?',(self.project,))}
        foreign=self.runtime.projects.create(1,{'folder':'Other','name':'Other'})
        self.runtime.editing.import_units(Actor(1),*fixture.document('Other', 'a.json'),[{'unit_id':'one','source_text':'Other','order':0}])
        self.foreign=self.runtime.editing.entries(*fixture.document('Other', 'a.json'))[0]
        self.foreign_project=foreign['id']

    def socket(self, browser):
        socket=self.runtime.socketio.test_client(self.app,flask_test_client=browser)
        self.addCleanup(lambda: socket.disconnect() if socket.is_connected() else None)
        return socket

    def join(self, socket):
        result=socket.emit('presence.v1.join',{'project_id':self.project},callback=True)
        self.assertTrue(result['success'],result)
        return result

    def select(self,socket,joined,revision,entry=None,document='a.json'):
        return socket.emit('presence.v1.select',dict(project_id=self.project,subscription_id=joined['subscription_id'],
            selection_revision=revision,document_id=self.docs[document],entry_id=entry),callback=True)

    def users(self):
        sid=next(s for s,c in self.presence.sessions.items() if c.credentials.get('user_id')==1)
        return self.presence.publish(self.project,sid)['users']

    def test_late_selection_cannot_move_user_back_to_an_older_file(self):
        self.join(self.a);j=self.join(self.m)
        self.assertTrue(self.select(self.m,j,3,self.entry['id'])['success'])
        for revision in (2,3,True,-1,'4',None):
            self.assertFalse(self.select(self.m,j,revision,document='b.json')['success'])
        row=next(r for r in self.users() if r['user_id']==2)
        self.assertEqual((row['file_key'],row['entry_id']),('a.json',self.entry['id']))
        self.assertNotIn('selection_revision',row)
        self.assertTrue(self.select(self.m,j,4,document='b.json')['success'])
        self.assertFalse(self.select(self.m,j,3,self.entry['id'])['success'])
        row=next(r for r in self.users() if r['user_id']==2)
        self.assertEqual((row['file_key'],row['entry_id']),('b.json',None))

    def test_snapshots_are_ordered_and_scoped_to_subscription(self):
        j=self.join(self.a);before=j['snapshot']
        self.a.get_received();self.select(self.a,j,1,self.entry['id'])
        after=next(m for m in self.a.get_received() if m['name']=='presence.v1.snapshot')['args'][0]
        self.assertGreater(after['revision'],before['revision'])
        self.assertEqual(after['project_id'],self.project)
        self.assertEqual(after['subscription_id'],j['subscription_id'])
        self.assertIsNone(before['users'][0]['entry_id'])
        self.assertEqual(after['users'][0]['entry_id'],self.entry['id'])
        newer=self.join(self.a)
        self.assertNotEqual(j['subscription_id'],newer['subscription_id'])
        self.assertFalse(self.select(self.a,j,100,self.entry['id'])['success'])

    def test_identity_wave_and_selection_belong_to_session_and_project(self):
        a=self.join(self.a);m=self.join(self.m)
        self.assertEqual({u['participant_id'] for u in self.users()},{'user:1','user:2'})
        self.a.get_received()
        result=self.m.emit('presence.v1.wave',dict(project_id=self.project,subscription_id=m['subscription_id'],to_participant_id='user:1'),callback=True)
        self.assertTrue(result['success'])
        wave=next(m for m in self.a.get_received() if m['name']=='presence.v1.wave')['args'][0]
        self.assertEqual(wave['from_name'],'fixture-member');self.assertEqual(wave['subscription_id'],a['subscription_id'])
        self.assertFalse(self.select(self.m,m,1,self.foreign['id'])['success'])
        self.assertFalse(self.select(self.m,m,1,self.other['id'])['success'])
        self.assertFalse(self.select(self.m,m,1,True)['success'])
        self.assertFalse(self.m.emit('presence.v1.join',{'project_id':self.project,'name':'forged'},callback=True)['success'])
        self.assertFalse(self.m.emit('presence.v1.wave',dict(project_id=self.project,subscription_id=m['subscription_id'],to_participant_id='user:1',from_name='forged'),callback=True)['success'])
        self.assertFalse(self.m.emit('presence.v1.join',{'project_id':[]},callback=True)['success'])
        self.assertFalse(self.m.emit('presence.v1.join',{'project_id':self.foreign_project},callback=True)['success'])

    def test_revoke_blocks_wave_and_presence_delivery(self):
        self.join(self.a);m=self.join(self.m);self.a.get_received();self.m.get_received()
        fixture.data().revoke(2,'Fixture')
        result=self.m.emit('presence.v1.wave',dict(project_id=self.project,subscription_id=m['subscription_id'],to_participant_id='user:1'),callback=True)
        self.assertFalse(result['success'])
        self.assertFalse(self.select(self.m,m,1,self.entry['id'])['success'])
        self.assertFalse(self.a.get_received())
        self.presence.broadcast(self.project,'probe',{'value':'private'})
        self.assertFalse(self.m.get_received())
        self.assertEqual([u['user_id'] for u in self.users()],[1])

    def test_graphic_updates_skip_unrelated_sockets_and_recheck_subscriber_access(self):
        fixture.set_project_features('Fixture', allow_graphics=True)
        other = self.a.emit('presence.v1.join', {'project_id': self.foreign_project}, callback=True)
        self.assertTrue(other['success'], other)
        self.assertTrue(self.m.emit('account.v1.subscribe', {}, callback=True)['success'])
        self.a.get_received()
        self.m.get_received()
        publish = self.runtime.project_graphics.publish
        policy = self.presence.policy
        with patch.object(policy, 'project', wraps=policy.project) as authorize:
            publish(self.project, 'a' * 32)
            authorize.assert_not_called()
        self.assertFalse(self.a.get_received())
        self.assertFalse(self.m.get_received())

        self.join(self.m)
        self.m.get_received()
        with patch.object(policy, 'project', wraps=policy.project) as authorize:
            publish(self.project, 'b' * 32)
            authorize.assert_called_once()
            self.assertFalse(authorize.call_args.kwargs['guests'])
            self.assertEqual(authorize.call_args.kwargs['module'], 'graphics')
        events = [row['args'][0] for row in self.m.get_received() if row['name'] == 'project_graphics_changed']
        self.assertEqual(events, [{'project_id': self.project, 'graphic_id': 'b' * 32}])
        self.assertFalse(self.a.get_received())

        fixture.data().revoke(2, 'Fixture')
        publish(self.project, 'c' * 32)
        self.assertFalse(self.m.get_received())

    def test_multiple_project_subscriptions_carry_authoritative_event_scope(self):
        self.join(self.a)
        self.join(self.m)
        fixture.data().grant(2, 'Other', 1)
        joined = self.m.emit('presence.v1.join', {'project_id': self.foreign_project}, callback=True)
        self.assertTrue(joined['success'], joined)
        self.m.get_received()
        self.presence.broadcast(self.foreign_project, 'task_updated', {'task_id': 5, 'project_id': self.project})
        event = next(row for row in self.m.get_received() if row['name'] == 'task_updated')
        self.assertEqual(event['args'][0], {'task_id': 5, 'project_id': self.foreign_project})
        fixture.data().revoke(2, 'Other')
        self.presence.broadcast(self.foreign_project, 'task_updated', {'task_id': 6})
        self.assertFalse(self.m.get_received())
        self.presence.broadcast(self.project, 'task_updated', {'task_id': 7})
        event = next(row for row in self.m.get_received() if row['name'] == 'task_updated')
        self.assertEqual(event['args'][0]['project_id'], self.project)

    def test_signed_in_guest_receives_editor_events_but_not_member_chat(self):
        fixture.set_guest_policy('Fixture',allow_guest_edit=True,password='synthetic-password')
        fixture.data().revoke(2,'Fixture')
        self.m.disconnect()
        result=self.member.post(fixture.guest_entry_url(),json={'password':'synthetic-password'})
        self.assertEqual(result.status_code,200,result.json)
        self.m=self.socket(self.member);j=self.join(self.m)
        self.assertEqual(j['participant_id'],'user:2')
        self.m.get_received();self.presence.broadcast(self.project,'probe',{'value':'editor'})
        self.assertIn('probe',[m['name'] for m in self.m.get_received()])
        self.presence.emit_to_user(2,'chat_probe',{},project_id=self.project)
        self.assertFalse(self.m.get_received())
        fixture.set_guest_policy('Fixture',password='rotated-password')
        self.assertFalse(self.select(self.m,j,1,self.entry['id'])['success'])
        self.presence.broadcast(self.project,'probe',{'value':'private'})
        self.assertFalse(self.m.get_received())

    def test_anonymous_guest_identity_is_stable_across_tabs_without_account_privileges(self):
        fixture.set_guest_policy('Fixture',allow_guest_edit=True)
        guest=self.app.test_client();guest.get('/editor/Fixture/')
        first=self.socket(guest);second=self.socket(guest)
        a=self.join(first);b=self.join(second)
        self.assertEqual(a['participant_id'],b['participant_id'])
        self.assertTrue(a['participant_id'].startswith('guest:'))
        self.assertEqual(len(b['snapshot']['users']),1)
        self.assertFalse(first.emit('account.v1.subscribe',{},callback=True)['success'])
        self.assertFalse(first.emit('presence.v1.wave',dict(project_id=self.project,subscription_id=a['subscription_id'],to_participant_id=a['participant_id']),callback=True)['success'])

    def test_multiple_tabs_deduplicate_identity_and_restore_remaining_selection(self):
        self.join(self.a);m=self.join(self.m)
        second=self.socket(self.member);other=self.join(second)
        self.select(self.m,m,1,self.entry['id'])
        self.select(second,other,1,self.other['id'],'b.json')
        rows=[u for u in self.users() if u['user_id']==2]
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['entry_id'],self.other['id'])
        second.disconnect()
        self.assertEqual(next(u for u in self.users() if u['user_id']==2)['entry_id'],self.entry['id'])

    def test_disconnect_during_authorization_cannot_resurrect_subscription(self):
        original=self.presence.policy.project
        def disconnect(*args,**kwargs):
            result=original(*args,**kwargs)
            self.m.disconnect()
            return result
        with patch.object(self.presence.policy,'project',side_effect=disconnect):
            self.m.emit('presence.v1.join',{'project_id':self.project},callback=True)
        self.assertFalse(any(c.projects for c in self.presence.sessions.values()))

    def test_no_presence_lock_during_policy_or_transport_and_safe_unavailable_ack(self):
        original=self.presence.policy.project
        def unlocked(*args,**kwargs):
            self.assertFalse(self.presence.lock._is_owned())
            return original(*args,**kwargs)
        send=self.presence.send
        def transport(*args):
            self.assertFalse(self.presence.lock._is_owned());return send(*args)
        with patch.object(self.presence.policy,'project',side_effect=unlocked),patch.object(self.presence,'send',side_effect=transport):
            self.join(self.a);j=self.join(self.m);self.select(self.m,j,1,self.entry['id'])
        with patch.object(self.presence.policy,'project',side_effect=RuntimeError('secret path')):
            result=self.m.emit('presence.v1.join',{'project_id':self.project},callback=True)
        self.assertEqual(result['code'],'unavailable');self.assertNotIn('secret path',str(result))

    def test_online_counts_current_accounts_and_remaining_tabs(self):
        second=self.socket(self.member)
        for socket in (self.m,second):
            self.assertTrue(socket.emit('account.v1.subscribe',{},callback=True)['success'])
        self.assertTrue(self.presence.is_online(2))
        second.disconnect();self.assertTrue(self.presence.is_online(2))
        fixture.data().active(2,False)
        self.assertFalse(self.presence.is_online(2))
        self.assertFalse(self.m.emit('account.v1.subscribe',{},callback=True)['success'])

    def test_removed_socket_names_have_no_handlers(self):
        for name in ('editor_presence_join','editor_presence_file','editor_presence_entry','editor_wave','chat_join'):
            self.assertNotIn(name,self.runtime.socketio.server.handlers['/'])

    def test_account_password_rotation_revokes_existing_socket_and_new_handshake(self):
        m=self.join(self.m);self.m.get_received()
        fixture.application.accounts.password(1,2,'synthetic-changed-password')
        self.assertFalse(self.select(self.m,m,1,self.entry['id'])['success'])
        self.presence.broadcast(self.project,'probe',{'private':True})
        self.assertFalse(self.m.get_received())
        denied=self.runtime.socketio.test_client(self.app,flask_test_client=self.member)
        self.assertFalse(denied.is_connected())

    def test_event_schema_matches_real_acks_and_current_snapshot(self):
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/presence.events.schema.json').read_text(encoding='utf-8'))
        j=self.join(self.a)
        for name,value in [('JoinAck',j),('Snapshot',j['snapshot']),('SelectionAck',self.select(self.a,j,1,self.entry['id'])),
            ('AccountAck',self.a.emit('account.v1.subscribe',{},callback=True)),
            ('Failure',self.a.emit('presence.v1.select',{},callback=True))]:
            Draft202012Validator({'$ref':'#/$defs/'+name,'$defs':schema['$defs']}).validate(value)

    def test_notification_hint_is_account_private_subscription_bound_and_rechecks_activity(self):
        own = self.m.emit('account.v1.subscribe', {}, callback=True)
        self.a.emit('account.v1.subscribe', {}, callback=True)
        second = self.socket(self.member)
        second_ack = second.emit('account.v1.subscribe', {}, callback=True)
        unsubscribed = self.socket(self.member)
        self.a.get_received(); self.m.get_received(); second.get_received()
        self.presence.notifications_changed(2)
        received = self.m.get_received()
        event = next(row['args'][0] for row in received if row['name'] == 'notifications.v1.changed')
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/presence.events.schema.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/$defs/NotificationChanged', '$defs': schema['$defs']}).validate(event)
        self.assertEqual(set(event), {'user_id', 'revision', 'stream_id', 'subscription_id'})
        self.assertEqual((event['user_id'], event['stream_id'], event['subscription_id']),
                         (2, own['stream_id'], own['subscription_id']))
        other_event = next(row['args'][0] for row in second.get_received() if row['name'] == 'notifications.v1.changed')
        self.assertEqual(other_event['subscription_id'], second_ack['subscription_id'])
        self.assertEqual(other_event['revision'], event['revision'])
        self.assertFalse(self.a.get_received())
        self.assertFalse(unsubscribed.get_received())
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        self.presence.notifications_changed(2)
        self.assertFalse(self.m.get_received())
        self.assertFalse(second.get_received())

    def test_stopping_rejects_new_connections_and_commands(self):
        self.runtime.closing.set()
        try:
            denied=self.runtime.socketio.test_client(self.app,flask_test_client=self.member)
            self.assertFalse(denied.is_connected())
            result=self.m.emit('presence.v1.join',{'project_id':self.project},callback=True)
            self.assertEqual(result['code'],'unavailable')
        finally:
            self.runtime.closing.clear()


class LocalPresenceTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamPresenceTests(Scenarios,fixture.AppTestCase):
    profile='team'
