"""Folder-shaped HTML routes resolve once into the canonical project model."""
import json
import re
import sqlite3
from html import unescape
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.services.edits import Actor


class PageIdentityTests(fixture.AppTestCase):
    paths = ('/editor/Fixture/', '/editor/Fixture/stats', '/editor/Fixture/access')

    def bootstrap(self, response, marker='scriptneko-editor-bootstrap'):
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True)[:500])
        match = re.search(r'id="' + re.escape(marker) + r'">(.*?)</script>',
                          response.get_data(as_text=True), re.S)
        self.assertIsNotNone(match)
        return json.loads(match[1])

    def assert_unavailable(self, response, status=404):
        self.assertEqual(response.status_code, status, response.get_data(as_text=True)[:500])
        html = response.get_data(as_text=True)
        self.assertNotIn('id="scriptneko-editor-bootstrap"', html)
        self.assertNotIn('id="page-bootstrap"', html)
        self.assertNotIn('Replacement sentinel', html)

    def assert_destination(self, url, path, values):
        parsed = urlsplit(url)
        self.assertEqual(parsed.path, path)
        self.assertEqual(parse_qs(parsed.query, keep_blank_values=True),
                         {key: [str(value)] for key, value in values.items()})

    def login_target(self, response):
        self.assertEqual(response.status_code, 302)
        parsed = urlsplit(response.location)
        self.assertEqual(parsed.path, '/login')
        return parse_qs(parsed.query)['next'][0]

    def access_destination(self, response, values, destination):
        # /access deliberately renders before any navigation so its first
        # blocking script can remove a capability fragment. An HTTP redirect
        # here would propagate that fragment to the editor/login destination.
        boot = self.bootstrap(response, 'page-bootstrap')
        self.assertNotIn('Location', response.headers)
        self.assertEqual(boot['projectId'], values['project_id'])
        self.assertEqual(boot['destination'], destination)
        self.assert_destination(boot['editorUrl'], '/editor/Fixture/', values)
        login = urlsplit(boot['loginUrl'])
        self.assertEqual(login.path, '/login')
        self.assertEqual(set(parse_qs(login.query)), {'next'})
        self.assert_destination(parse_qs(login.query)['next'][0], '/editor/Fixture/', values)
        self.assertNotIn('id="scriptneko-editor-bootstrap"', response.get_data(as_text=True))
        return boot['editorUrl']

    def replace_location(self, project_id):
        runtime = fixture.application._get_current_object()
        runtime.projects.retire(1, project_id, delete_folder=False)
        # Retirement deliberately reserves its folder. Explicit disposable SQL
        # models a later historical relocation/import, not normal deletion.
        with fixture.data().connection() as conn:
            conn.execute('UPDATE projects SET folder=?,storage_key=? WHERE id=?',
                         ('HistoricalFixture', 'historicalfixture', project_id))
        # Move only the disposable fixture's owned directory; canonical create
        # must publish fresh storage instead of adopting the retired contents.
        root = runtime.paths.projects.resolve()
        source, target = root / 'Fixture', root / 'HistoricalFixture'
        self.assertEqual(source.resolve().parent, root)
        self.assertEqual(target.resolve().parent, root)
        self.assertFalse(target.exists())
        source.rename(target)
        replacement = runtime.projects.create(1, {'folder': 'Fixture',
            'name': 'Replacement sentinel', 'target_locale': 'ja',
            'allow_guest_edit': True, 'stats_public': True})
        return replacement['id']

    def test_editor_reads_current_policy_and_locale_instead_of_id_lookup_defaults(self):
        runtime = fixture.application._get_current_object()
        project_id = fixture.project_id()
        with runtime.project_work(write=True) as work:
            work.projects.patch(project_id, {'name': 'Current name', 'target_locale': 'de',
                                            'allow_chat': False, 'download_allow_user': False})
            work.projects.grant(project_id, 2, 1)
            work.commit()
        member = runtime.app.test_client()
        fixture.authenticate(member, admin=False)
        response = member.get('/editor/Fixture/')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        bootstrap = json.loads(re.search(
            r'id="scriptneko-editor-bootstrap">(.*?)</script>', html, re.S)[1])
        self.assertEqual(bootstrap['PROJECT_ID'], project_id)
        self.assertEqual(bootstrap['TARGET_LOCALE'], 'de')
        self.assertIn('lang="de"', html)
        self.assertNotIn('id="chat-bell"', html)
        self.assertNotIn('id="download-files-btn"', html)
        self.assertEqual(member.get('/editor/' + project_id + '/').status_code, 403)

    def test_guest_html_honors_password_gate_and_current_project_grant(self):
        runtime = fixture.application._get_current_object()
        admin, guest = runtime.app.test_client(), runtime.app.test_client()
        fixture.authenticate(admin)
        fixture.patch_guest_policy(admin, 'Fixture', allow_guest_edit=True, password='secret-fixture-password',
                                   download_allow_guest=False)
        response = guest.get('/editor/Fixture/')
        self.assertEqual(response.status_code, 302)
        self.assert_destination(response.location, '/editor/Fixture/access',
                                {'project_id': fixture.project_id()})
        self.assertEqual(guest.post(fixture.guest_entry_url(), json={'password': 'secret-fixture-password'}).status_code, 200)
        self.assertEqual(guest.get('/editor/Fixture/').status_code, 200)
        fixture.patch_guest_policy(admin, 'Fixture', password='rotated-fixture-password')
        self.assertEqual(guest.get('/editor/Fixture/').status_code, 302)

    def test_id_shaped_folder_does_not_steal_project_queries_or_html_context(self):
        runtime = fixture.application._get_current_object()
        project_id = fixture.project_id()
        other = runtime.projects.create(1, {'folder': project_id, 'name': 'Other',
                                          'target_locale': 'ja'})
        admin = runtime.app.test_client()
        fixture.authenticate(admin)
        self.assertEqual(runtime.projects.get(1, project_id)['folder'], 'Fixture')
        html = admin.get('/editor/' + project_id + '/').get_data(as_text=True)
        bootstrap = json.loads(re.search(
            r'id="scriptneko-editor-bootstrap">(.*?)</script>', html, re.S)[1])
        self.assertEqual(bootstrap['PROJECT_ID'], other['id'])
        self.assertEqual(bootstrap['TARGET_LOCALE'], 'ja')

    def test_retired_links_never_bootstrap_a_replacement_at_the_same_location(self):
        runtime = fixture.application._get_current_object()
        old_id = fixture.project_id()
        admin, guest = runtime.app.test_client(), runtime.app.test_client()
        fixture.authenticate(admin)
        replacement_id = self.replace_location(old_id)
        self.assertNotEqual(replacement_id, old_id)
        for client in (admin, guest):
            for path in self.paths:
                with self.subTest(actor=client is admin, path=path):
                    self.assert_unavailable(client.get(path, query_string={'project_id': old_id}))
                    self.assert_unavailable(client.get(path, query_string={
                        'project_id': old_id, 'task': '1', 'overlay': '1'}))
        self.assertEqual(self.bootstrap(guest.get('/editor/Fixture/'))['PROJECT_ID'], replacement_id)
        self.assertEqual(self.bootstrap(guest.get('/editor/Fixture/stats'), 'page-bootstrap')['projectId'],
                         replacement_id)
        self.access_destination(guest.get('/editor/Fixture/access'),
                                {'project_id': replacement_id}, 'editor')

    def test_pinned_owner_must_exist_at_the_exact_folder_and_have_one_nonempty_selector(self):
        runtime = fixture.application._get_current_object()
        admin, guest = runtime.app.test_client(), runtime.app.test_client()
        fixture.authenticate(admin)
        project_id = fixture.project_id()
        other = runtime.projects.create(1, {'folder': 'Other', 'name': 'Other'})['id']
        cases = (({'project_id': other}, 404), ({'project_id': uuid4().hex}, 404),
                 ({'project_id': ''}, 400), ({'project_id': 'x' * 129}, 400),
                 ([('project_id', project_id), ('project_id', project_id)], 400),
                 ([('project_id', project_id), ('project_id', other)], 400))
        for client in (admin, guest):
            for path in self.paths:
                for values, status in cases:
                    with self.subTest(actor=client is admin, path=path, query=values):
                        self.assert_unavailable(client.get(path, query_string=values), status)

    def test_editor_login_captures_owner_and_preserves_editor_selectors(self):
        runtime = fixture.application._get_current_object()
        guest = runtime.app.test_client()
        values = {'project_id': fixture.project_id(), 'file': 'chapter 1/zażółć.json',
                  'entry': '42', 'task': '17', 'overlay': '1', 'standalone_overlay': '1'}
        for explicit_identity in (True, False):
            query = values if explicit_identity else {key: value for key, value in values.items()
                                                      if key != 'project_id'}
            with self.subTest(explicit_identity=explicit_identity):
                response = guest.get('/editor/Fixture/', query_string=query | {'unknown': 'discard me'})
                target = self.login_target(response)
                self.assert_destination(target, '/editor/Fixture/', values)
                signed_in = runtime.app.test_client()
                fixture.authenticate(signed_in)
                returned = signed_in.get(response.location)
                self.assertEqual(returned.status_code, 302)
                self.assert_destination(returned.location, '/editor/Fixture/', values)
                self.assertEqual(self.bootstrap(signed_in.get(returned.location))['PROJECT_ID'],
                                 values['project_id'])

    def test_statistics_login_captures_owner_and_keeps_statistics_destination(self):
        guest = fixture.application.app.test_client()
        values = {'project_id': fixture.project_id(), 'file': 'chapter 1/é.json',
                  'entry': '42', 'task': '17', 'overlay': '1', 'standalone_overlay': '1'}
        for explicit_identity in (True, False):
            query = values if explicit_identity else {key: value for key, value in values.items()
                                                      if key != 'project_id'}
            with self.subTest(explicit_identity=explicit_identity):
                target = self.login_target(guest.get('/editor/Fixture/stats', query_string=query))
                self.assert_destination(target, '/editor/Fixture/stats', values)

    def test_password_and_account_entry_share_the_captured_editor_destination(self):
        runtime = fixture.application._get_current_object()
        admin, guest = runtime.app.test_client(), runtime.app.test_client()
        fixture.authenticate(admin)
        fixture.patch_guest_policy(admin, 'Fixture', allow_guest_edit=True, password='secret-fixture-password')
        values = {'project_id': fixture.project_id(), 'file': 'chapter 1/你好.json',
                  'entry': '42', 'task': '17', 'overlay': '1', 'standalone_overlay': '1'}
        editor = guest.get('/editor/Fixture/', query_string=values | {'unknown': 'discard me'})
        self.assertEqual(editor.status_code, 302)
        self.assert_destination(editor.location, '/editor/Fixture/access', values)
        password_page = guest.get(editor.location)
        boot = self.bootstrap(password_page, 'page-bootstrap')
        self.assertEqual(boot['projectId'], values['project_id'])
        self.assert_destination(boot['editorUrl'], '/editor/Fixture/', values)
        html = password_page.get_data(as_text=True)
        sign_in = re.search(r'<a href="([^"]+)"[^>]*>Sign in</a>', html)
        self.assertIsNotNone(sign_in)
        self.assert_destination(parse_qs(urlsplit(unescape(sign_in[1])).query)['next'][0],
                                '/editor/Fixture/', values)
        self.assertEqual(guest.post(fixture.guest_entry_url(), json={'password': 'secret-fixture-password'}).status_code, 200)
        returned = guest.get(editor.location)
        destination = self.access_destination(returned, values, 'editor')
        self.assertEqual(self.bootstrap(guest.get(destination))['PROJECT_ID'], values['project_id'])
        self.access_destination(admin.get(editor.location), values, 'editor')

    def test_closed_guest_access_redirects_to_login_with_the_same_owner_and_selectors(self):
        guest = fixture.application.app.test_client()
        values = {'project_id': fixture.project_id(), 'file': 'chapter.json', 'entry': '42',
                  'task': '17', 'overlay': '1', 'standalone_overlay': '1'}
        self.access_destination(guest.get('/editor/Fixture/access', query_string=values),
                                values, 'login')

    def test_login_return_cannot_switch_owner_when_location_changes_during_sign_in(self):
        runtime = fixture.application._get_current_object()
        guest = runtime.app.test_client()
        old_id = fixture.project_id()
        response = guest.get('/editor/Fixture/', query_string={'file': 'a.json', 'entry': '42'})
        target = self.login_target(response)
        self.assert_destination(target, '/editor/Fixture/',
                                {'project_id': old_id, 'file': 'a.json', 'entry': '42'})
        replacement_id = self.replace_location(old_id)
        fixture.authenticate(guest)
        returned = guest.get(response.location)
        self.assertEqual(returned.location, target)
        self.assert_unavailable(guest.get(returned.location))
        self.assertEqual(self.bootstrap(guest.get('/editor/Fixture/'))['PROJECT_ID'], replacement_id)

    def test_generated_entry_and_task_notification_links_capture_the_project_identity(self):
        runtime = fixture.application._get_current_object()
        admin, member = runtime.app.test_client(), runtime.app.test_client()
        fixture.authenticate(admin)
        fixture.authenticate(member, admin=False)
        project_id = fixture.project_id()
        runtime.projects.assign(1, project_id, 2)
        runtime.editing.import_units(Actor(1), *fixture.document('Fixture', 'chapter 1/zażółć.json'),
                                    [{'unit_id': 'one', 'source_text': 'Hello', 'order': 0}])
        entry = runtime.editing.entries(project_id)[0]
        comment = admin.post(fixture.discussion_url('Fixture', entry['id']),
                             json={'text': '@all Review this entry', 'operation_id': uuid4().hex})
        self.assertEqual(comment.status_code, 200, comment.json)
        task = admin.post(fixture.tasks_url('Fixture'), json={'command_version': 2,
            'title': 'Review this task', 'assigned_to': 2, 'entry_id': entry['id'],
            'document_id': entry['document_id'], 'operation_id': uuid4().hex})
        self.assertEqual(task.status_code, 200, task.json)
        notifications = member.get('/api/v1/notifications').json['notifications']
        self.assertEqual({note['target_kind'] for note in notifications}, {'task', 'entry'})
        urls = []
        for note in notifications:
            self.assertTrue(note['target_available'])
            values = ({'task': task.json['task_id']} if note['target_kind'] == 'task' else
                      {'file': 'chapter 1/zażółć.json', 'entry': entry['id']})
            self.assert_destination(note['editor_url'], '/editor/Fixture/',
                                    {'project_id': project_id} | values)
            self.assertEqual(self.bootstrap(member.get(note['editor_url']))['PROJECT_ID'], project_id)
            urls.append(note['editor_url'])
        self.replace_location(project_id)
        for url in urls:
            self.assert_unavailable(admin.get(url))
        self.assertEqual(member.get('/api/v1/notifications').json['notifications'], [])

    def test_page_identity_read_database_failure_has_a_bounded_unavailable_response(self):
        runtime = fixture.application._get_current_object()
        admin = runtime.app.test_client()
        fixture.authenticate(admin)
        project_id = fixture.project_id()
        for query, method in (({}, 'at_location'), ({'project_id': project_id}, 'get')):
            for path in self.paths:
                with self.subTest(path=path, method=method):
                    with patch.object(ProjectsRepository, method,
                                      side_effect=sqlite3.OperationalError('private fixture database path')):
                        response = admin.get(path, query_string=query)
                    self.assert_unavailable(response, 503)
                    self.assertNotIn('private fixture database path', response.get_data(as_text=True))

    def test_page_identity_does_not_mask_a_programming_error_as_a_database_failure(self):
        admin = fixture.application.app.test_client()
        fixture.authenticate(admin)
        with patch.object(ProjectsRepository, 'at_location', side_effect=RuntimeError('fixture programming error')):
            with self.assertRaisesRegex(RuntimeError, 'fixture programming error'):
                admin.get('/editor/Fixture/')
