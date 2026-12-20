"""E11 collaboration and media acceptance with real HTTP, sessions and SQLite."""
from fixture_data import fixture_project_id
from base64 import b64decode
from uuid import uuid4
from io import BytesIO

import test_plugin_app as fixture
from scriptneko.services.edits import Actor
from scriptneko.services.speakers import speaker_id

PNG = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGP4/x8AAwAB//wl3FEAAAAASUVORK5CYII=')


class CollaborationScenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        self.guest = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.assertEqual(self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2)).status_code, 204)
        created = self.admin.post('/api/v1/projects', json={'folder': 'Other', 'name': 'Other'})
        self.assertEqual(created.status_code, 201)
        self.runtime.editing.import_units(Actor(1), *fixture.document('Fixture', 'a.json'),
            [{'unit_id': 'first', 'source_text': 'Hello', 'speaker': 'Alice', 'order': 0}])
        self.runtime.editing.import_units(Actor(1), *fixture.document('Other', 'a.json'),
            [{'unit_id': 'foreign', 'source_text': 'Other', 'order': 0}])
        self.entry = self.runtime.editing.entries(*fixture.document('Fixture', 'a.json'))[0]['id']
        self.foreign = self.runtime.editing.entries(*fixture.document('Other', 'a.json'))[0]['id']
        self.base = '/editor/Fixture/api/'

    def ok(self, response):
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json['success'], response.json)
        return response.json

    def test_comments_mentions_notifications_and_revocation(self):
        text = '@all Literal <img src=x onerror=alert(1)>'
        self.ok(self.admin.post(fixture.discussion_url('Fixture', self.entry), json={'text': text, 'operation_id':uuid4().hex}))
        comments = self.ok(self.member.get(fixture.discussion_url('Fixture', self.entry)))['comments']
        self.assertEqual(comments[0]['comment_text'], text)
        project_id = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))['id']
        location = self.ok(self.member.get(f'/api/v1/projects/{project_id}/entries/{self.entry}/location'))
        self.assertEqual(location['file_key'], 'a.json')
        notes = self.ok(self.member.get('/api/v1/notifications'))
        self.assertEqual(notes['unread'], 1)
        identity = notes['notifications'][0]['id']
        self.assertEqual(self.admin.put(f'/api/v1/notifications/{identity}/read-state', json={'read':True}).status_code, 404)
        self.assertEqual(self.member.get('/api/v1/notifications').json['unread'], 1)
        self.ok(self.member.put(f'/api/v1/notifications/{identity}/read-state', json={'read':True}))
        self.assertEqual(self.member.get('/api/v1/notifications').json['unread'], 0)
        self.ok(self.admin.post(fixture.discussion_url('Fixture', self.entry), json={'text': '@all second', 'operation_id':uuid4().hex}))
        self.ok(self.member.put('/api/v1/notifications/read-state', json={'snapshot':self.member.get('/api/v1/notifications').json['snapshot']}))
        self.assertEqual(self.member.get('/api/v1/notifications').json['unread'], 0)
        for method, data in [('GET', None), ('POST', {'text': 'foreign', 'operation_id':uuid4().hex})]:
            self.assertEqual(self.admin.open(fixture.discussion_url('Fixture', self.foreign), method=method, json=data).status_code, 404)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.member.get(fixture.discussion_url('Fixture', self.entry)).status_code, 403)
        self.assertEqual(self.member.get('/api/v1/notifications').json['notifications'], [])

    def test_task_lifecycle_ownership_and_foreign_ids(self):
        base = fixture.tasks_url('Fixture')
        task = self.ok(self.admin.post(base, json={'command_version': 2, 'title': 'Review <literal>',
            'body': 'Inspect translation', 'assigned_to': 2, 'document_id': fixture.document('Fixture', 'a.json')[1], 'entry_id': self.entry, 'category': 'typo',
            'operation_id':uuid4().hex}))['task_id']
        url = f'{base}/{task}'
        self.assertEqual(self.member.get('/api/v1/notifications').json['unread'], 1)
        self.ok(self.member.post(url + '/comments', json={'text': 'Fixed <literal>', 'operation_id':uuid4().hex}))
        self.assertEqual(self.admin.get(url + '/comments').json['comments'][0]['body'], 'Fixed <literal>')
        self.ok(self.member.patch(url, json={'status': 'resolved', 'expected_revision':0, 'operation_id':uuid4().hex}))
        self.ok(self.admin.patch(url, json={'category': 'other', 'expected_revision':1, 'operation_id':uuid4().hex}))
        row = next(t for t in self.member.get(base).json['tasks'] if t['id'] == task)
        self.assertEqual((row['status'], row['category']), ('resolved', 'other'))
        self.assertFalse(row['can_delete'])
        self.assertEqual(self.member.delete(url, json={'expected_revision':2, 'operation_id':uuid4().hex}).status_code, 403)
        for suffix, method, payload in [('/comments', 'GET', None), ('/comments', 'POST', {'text': 'foreign'}),
                                       ('', 'PATCH', {'status': 'todo', 'expected_revision':2}), ('', 'DELETE', {'expected_revision':2})]:
            if payload is not None: payload['operation_id'] = uuid4().hex
            self.assertEqual(self.admin.open(fixture.tasks_url('Other', task)+suffix, method=method, json=payload).status_code, 404)
        self.ok(self.admin.delete(url, json={'expected_revision':2, 'operation_id':uuid4().hex}))
        self.assertEqual(self.member.get(url + '/comments').status_code, 404)
        self.assertEqual(self.member.get(base).json['tasks'], [])

    def test_direct_chat_unread_disabled_and_revoked_access(self):
        base = fixture.chat_url()
        send = lambda body: {'body':body, 'operation_id':uuid4().hex}
        self.ok(self.admin.post(base + '/users/2/messages', json=send('Hello <literal>')))
        unread = '/api/v1/chat/unread'
        self.assertEqual(self.member.get(unread).json['count'], 1)
        thread = self.ok(self.member.get(base + '/users/1/messages'))
        self.assertEqual([m['body'] for m in thread['messages']], ['Hello <literal>'])
        self.assertEqual(self.member.get(unread).json['count'], 1)
        self.ok(self.member.put(base + '/users/1/read-state', json={'through_id':thread['through_id']}))
        self.assertEqual(self.member.get(unread).json['count'], 0)
        self.assertEqual(self.member.get(fixture.chat_url('Other','/users/1/messages')).status_code, 403)
        self.ok(fixture.patch_project_features(self.admin, 'Fixture', allow_chat=False))
        self.assertEqual(self.member.post(base + '/users/1/messages', json=send('blocked')).status_code, 403)
        self.assertEqual(self.member.get(base + '/users/1/messages').status_code, 403)
        self.ok(fixture.patch_project_features(self.admin, 'Fixture', allow_chat=True))
        reply=self.ok(self.member.post(base + '/users/1/messages', json=send('Reply')))['message']
        self.assertEqual(self.admin.get(unread).json['count'], 1)
        self.ok(self.admin.put(base + '/users/2/read-state', json={'through_id':reply['id']}))
        self.assertEqual(self.admin.get(unread).json['count'], 0)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.member.get(base + '/users/1/messages').status_code, 403)

    def test_group_chat_membership_foreign_ids_and_revoked_unread(self):
        base=fixture.chat_url(); unread='/api/v1/chat/unread'
        group=self.ok(self.admin.post(base+'/groups', json={'name':'Review','member_ids':[2],'operation_id':uuid4().hex}))['group_id']
        url=base+f'/groups/{group}'
        send=lambda: {'body':'Group <literal>','operation_id':uuid4().hex}
        self.ok(self.admin.post(url+'/messages', json=send()))
        self.assertEqual(self.member.get(unread).json['count'],1)
        thread=self.ok(self.member.get(url+'/messages'))
        self.assertEqual(thread['messages'][0]['body'],'Group <literal>')
        self.ok(self.member.put(url+'/read-state',json={'through_id':thread['through_id']}))
        self.assertEqual(self.member.get(unread).json['count'],0)
        foreign=fixture.chat_url('Other',f'/groups/{group}/messages')
        self.assertEqual(self.admin.get(foreign).status_code,404)
        self.assertEqual(self.admin.post(foreign,json=send()).status_code,404)
        update=lambda members,rev: {'name':'Renamed','member_ids':members,'expected_revision':rev,'operation_id':uuid4().hex}
        self.ok(self.admin.patch(url,json=update([],0)))
        self.assertEqual(self.member.get(url+'/messages').status_code,403)
        self.assertEqual(self.member.post(url+'/messages',json=send()).status_code,403)
        self.ok(self.admin.patch(url,json=update([2],1)))
        self.ok(self.admin.post(url+'/messages',json=send()))
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.member.get(url+'/messages').status_code,403)
        self.assertEqual(self.member.get(unread).json['count'],0)
        self.assertEqual(self.admin.put(fixture.project_member_url(self.admin,'Fixture',2)).status_code,204)
        self.assertEqual(self.member.get(unread).json['count'],1)
        self.ok(self.admin.delete(url,json={'expected_revision':2,'operation_id':uuid4().hex}))
        self.assertEqual(self.admin.get(base+'/groups').json['groups'],[])

    def test_attachment_roundtrip_permissions_and_deletion(self):
        upload = lambda: {'file': (BytesIO(PNG), 'reference.png'), 'operation_id':uuid4().hex}
        response = self.ok(self.member.post(fixture.attachments_url('Fixture',self.entry), data=upload()))
        att = response['attachment_id']
        media = fixture.attachments_url('Fixture',self.entry,att) + '/content'
        with self.member.get(media) as response:
            self.assertEqual(response.data, PNG)
        self.assertEqual(self.admin.get(fixture.attachments_url('Other',self.entry,att) + '/content').status_code, 404)
        self.assertEqual(self.admin.post(fixture.attachments_url('Fixture',self.foreign), data=upload()).status_code, 404)
        self.ok(fixture.patch_project_features(self.admin, 'Fixture', allow_user_uploads=False))
        self.assertEqual(self.member.post(fixture.attachments_url('Fixture',self.entry), data=upload()).status_code, 403)
        self.assertEqual(self.member.delete(fixture.attachments_url('Fixture',self.entry,att), json={'operation_id':uuid4().hex}).status_code, 403)
        self.ok(self.admin.delete(fixture.attachments_url('Fixture',self.entry,att), json={'operation_id':uuid4().hex}))
        self.assertEqual(self.admin.get(media).status_code, 404)
        self.assertEqual(self.member.get(fixture.attachments_url('Fixture',self.entry)).json['attachments'], [])
        self.assertEqual(list((self.runtime.paths.projects / f'Fixture/attachments/{self.entry}').iterdir()), [])

    def test_avatar_project_info_and_guest_restrictions(self):
        project = fixture.file_catalog_url('Fixture').removesuffix('/files')
        speakers = project + '/speakers'
        character_id = uuid4().hex
        configuration = self.admin.get(project + '/configuration').json
        configured = self.admin.patch(project + '/configuration', json={
            'revision': configuration['revision'],
            'characters': [{'id': character_id, 'name': 'Alice', 'gender': 'N', 'desc': '',
                            'aliases': [], 'speakers': ['Alice'], 'external_refs': []}],
        })
        self.assertEqual(configured.status_code, 200, configured.json)
        self.assertEqual(configured.json['characters'][0]['id'], character_id)
        # Portrait ownership uses the saved character ID; source spelling has no write route.
        self.assertEqual(self.admin.put(speakers + '/' + speaker_id('Alice') + '/avatar',
            data={'file': (BytesIO(PNG), 'avatar.png')}).status_code, 404)
        image = project + '/characters/' + character_id + '/portrait'
        revision = self.admin.get(image).json['revision']
        portrait = self.ok(self.admin.put(image, data={
            'revision': revision, 'operation_id': uuid4().hex, 'file': (BytesIO(PNG), 'avatar.png')}))
        self.assertEqual(self.member.get(speakers).json['speakers'], [{
            'id': speaker_id('Alice'), 'speaker': 'Alice', 'character_id': character_id,
            'has_avatar': True, 'portrait': portrait['portrait']}])
        with self.member.get(image + '/content') as response:
            self.assertEqual(response.data, PNG)
        self.assertEqual(self.member.put(image, data={'revision': portrait['revision'],
            'operation_id': uuid4().hex, 'file': (BytesIO(PNG), 'avatar.png')}).status_code, 403)
        old_json = (self.runtime.paths.root / 'projects.json').read_bytes()
        info = fixture.project_info_url('Fixture')
        revision = self.admin.get(info).json['revision']
        self.ok(self.admin.patch(info, json={'info_text': 'Notes <literal>', 'revision':revision}))
        self.assertEqual(self.member.get(info).json['info_text'], 'Notes <literal>')
        self.assertEqual((self.runtime.paths.root / 'projects.json').read_bytes(), old_json)
        self.assertEqual(self.member.patch(info, json={'info_text': 'blocked', 'revision':revision}).status_code, 403)
        self.ok(fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True))
        self.assertEqual(self.guest.get(info).json['info_text'], 'Notes <literal>')
        self.assertEqual(self.guest.post(fixture.tasks_url('Fixture'), json={'command_version': 2, 'title': 'blocked', 'operation_id':uuid4().hex}).status_code, 403)
        self.assertEqual(self.guest.post(fixture.attachments_url('Fixture',self.entry), data={'file': (BytesIO(PNG), 'avatar.png'), 'operation_id':uuid4().hex}).status_code, 403)
        self.assertEqual(self.guest.get('/api/v1/notifications').status_code, 401)


class LocalCollaborationTests(CollaborationScenarios, fixture.AppTestCase):
    profile = 'local'


class TeamCollaborationTests(CollaborationScenarios, fixture.AppTestCase):
    profile = 'team'
