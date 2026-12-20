"""Canonical tag routes enforce session, CSRF, bounded bodies and project scopes."""
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.services.edits import Actor


class DialogueTagsHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.project, self.document = fixture.document('Fixture', 'tags-http.json')
        self.runtime.editing.import_units(Actor(1), self.project, self.document,
            [dict(unit_id='one', source_text='The key', target_text='Klucz')])
        with self.runtime.edit_work() as work:
            self.entry = work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=?', (self.document,)).fetchone()[0]
        self.base = '/api/v1/projects/' + self.project
        self.assignment = self.base + '/documents/' + self.document + '/entries/' + str(self.entry) + '/tags'

    def create(self):
        body = dict(name='Item', color='#a78bfa', operation_id=uuid4().hex)
        response = self.client.post(self.base + '/dialogue-tags', json=body)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['tag']

    def test_catalog_assignment_filter_and_update_canonical_routes(self):
        tag = self.create()
        self.assertEqual(self.client.get(self.assignment).json['revision'], 0)
        body = dict(tag_ids=[tag['id']], expected_revision=0, operation_id=uuid4().hex)
        saved = self.client.put(self.assignment, json=body)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(saved.json['revision'], 1)
        self.assertEqual(self.client.put(self.assignment, json=body).json, saved.json)
        listed = self.client.get(self.base + '/dialogue-tags/' + tag['id'] + '/entries?q=KEY&limit=1').json
        self.assertEqual(listed['total'], 1)
        self.assertNotIn('last_edited_ip', listed['entries'][0])
        renamed = self.client.patch(self.base + '/dialogue-tags/' + tag['id'], json=dict(
            name='Quest', color='#60a5fa', expected_revision=0, operation_id=uuid4().hex))
        self.assertEqual(renamed.status_code, 200, renamed.json)
        self.assertEqual(self.client.get(self.assignment).json['tags'][0]['name'], 'Quest')

    def test_auth_csrf_queries_fields_locks_and_body_limit(self):
        anonymous = self.runtime.app.test_client()
        self.assertEqual(anonymous.get(self.base + '/dialogue-tags').status_code, 401)
        for query in ('?q=a&q=b', '?limit=101', '?limit=true', '?unknown=x', '?offset=-1'):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(self.base + '/dialogue-tags' + query).status_code, 400)
        body = dict(name='Item', color='#a78bfa', operation_id=uuid4().hex)
        denied = self.client.post(self.base + '/dialogue-tags', json=body, headers={'X-CSRF-Token': 'wrong'})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.client.post(self.base + '/dialogue-tags', json=body | {'user_id': 2}).status_code, 400)
        self.assertEqual(self.client.post(self.base + '/dialogue-tags', data=b'{' + b' ' * 20000, content_type='application/json').status_code, 413)
        tag = self.create()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_editor_entries SET is_locked=1 WHERE id=?', (self.entry,))
            work.commit()
        locked = self.client.put(self.assignment, json=dict(tag_ids=[tag['id']], expected_revision=0, operation_id=uuid4().hex))
        self.assertEqual(locked.status_code, 423)

    def test_current_nonmember_denied_before_oversized_body_parsing(self):
        member = self.runtime.app.test_client()
        fixture.authenticate(member, admin=False)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        result = member.post(self.base + '/dialogue-tags', data=b'{' + b' ' * 20000,
                             content_type='application/json')
        self.assertEqual(result.status_code, 404)
