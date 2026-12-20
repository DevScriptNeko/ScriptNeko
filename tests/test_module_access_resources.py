"""Module ceilings protect real resources and independent project workflows."""
import json
import re
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from fixture_data import fixture_project_id
from scriptneko.sdk import TranslationResponse
from scriptneko.services.edits import Actor


class ModuleResourceTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin, self.member = self.app.test_client(), self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.pid = fixture_project_id(self.runtime, 'Fixture')
        self.runtime.projects.assign(1, self.pid, 2)
        self.base = '/api/v1/projects/' + self.pid
        self.runtime.editing.import_units(Actor(1), *fixture.document('Fixture', 'a.json'),
            [dict(unit_id='one', source_text='Private source', order=0)])
        self.entry = self.runtime.editing.entries(self.pid)[0]

    def change(self, *, account=None, **values):
        kind, subject = ('account', account) if account is not None else ('project', self.pid)
        service = self.runtime.module_access
        before = service.read(1, kind, subject)
        return service.update(1, kind, subject, dict(operation_id=uuid4().hex,
            revision=before['revision'], modules=before['modules'] | values))

    def test_tasks_only_account_can_work_without_dialogue_access(self):
        created = self.admin.post(self.base + '/tasks', json=dict(command_version=2,
            operation_id=uuid4().hex, title='Review', entry_id=self.entry['id'],
            document_id=self.entry['document_id']))
        self.assertEqual(created.status_code, 200, created.json)
        self.change(account=2, dialogues=False)
        for path in ('/files', '/dialogue-search?q=Private',
                     '/documents/' + self.entry['document_id'] + '/entries'):
            self.assertEqual(self.member.get(self.base + path).status_code, 403, path)
        read = self.member.get(self.base + '/tasks/' + str(created.json['task_id']))
        self.assertEqual(read.status_code, 200, read.json)
        self.assertIsNone(read.json['task']['entry_id'])
        self.assertIsNone(read.json['task']['file_key'])
        self.assertEqual(self.member.get(self.base + '/workflow/members').status_code, 200)
        new = self.member.post(self.base + '/tasks', json=dict(command_version=2,
            operation_id=uuid4().hex, title='Independent task'))
        self.assertEqual(new.status_code, 200, new.json)
        page = self.member.get('/editor/Fixture/?project_id=' + self.pid)
        self.assertEqual(page.status_code, 200)
        bootstrap = re.search(r'<script[^>]+id="scriptneko-editor-bootstrap"[^>]*>(.*?)</script>',
                              page.get_data(as_text=True), re.S)
        self.assertIsNotNone(bootstrap)
        self.assertFalse(json.loads(bootstrap[1])['MODULE_ACCESS']['dialogues'])
        self.assertNotIn('project-share-toggle', page.get_data(as_text=True))

    def test_project_switch_applies_to_admin_and_account_switch_never_grants_membership(self):
        self.change(tasks=False)
        for client in (self.admin, self.member):
            self.assertEqual(client.get(self.base + '/tasks').status_code, 403)
            denied = client.post(self.base + '/tasks', json=dict(command_version=2,
                operation_id=uuid4().hex, title='Forbidden'))
            self.assertEqual(denied.status_code, 403, denied.json)
        self.assertEqual(self.admin.get('/api/v1/settings/module-access/projects/' + self.pid).status_code, 200)
        self.change(tasks=True)
        fixture.data().revoke(2, 'Fixture')
        self.change(account=2, tasks=True)
        self.assertEqual(self.member.get(self.base + '/tasks').status_code, 403)

    def test_notes_characters_and_general_metadata_remain_independent(self):
        self.change(notes=False)
        self.assertEqual(self.member.get(self.base + '/info').status_code, 403)
        self.assertEqual(self.member.get(self.base + '/speakers').status_code, 200)
        self.assertEqual(self.member.get(self.base + '/cover').status_code, 200)
        self.change(notes=True, characters=False)
        self.assertEqual(self.member.get(self.base + '/info').status_code, 200)
        self.assertEqual(self.member.get(self.base + '/speakers').status_code, 403)
        self.assertEqual(self.member.get(self.base + '/cover').status_code, 200)

    def test_context_masks_denied_content_and_statistics_public_still_obeys_switch(self):
        config = self.admin.get(self.base + '/configuration').json
        desired = dict(revision=config['revision'], characters=[dict(id=uuid4().hex,
            name='Private character', gender='F', desc='Secret description',
            aliases=[], speakers=[], external_refs=[])], story_context='Secret story',
            glossary=[dict(term='Private term', trans='Private translation')])
        self.assertEqual(self.admin.patch(self.base + '/configuration', json=desired).status_code, 200)
        self.change(account=2, characters=False, glossary=False)
        masked = self.member.get(self.base + '/configuration')
        self.assertEqual(masked.status_code, 200, masked.json)
        self.assertEqual(masked.json['characters'], [])
        self.assertEqual(masked.json['glossary'], [])
        self.assertEqual(masked.json['story_context'], '')
        self.assertEqual(self.member.get(self.base + '/glossary').status_code, 403)
        fixture.data().patch_project_metadata('Fixture', dict(stats_public=True))
        self.change(statistics=False)
        for client in (self.admin, self.member, self.app.test_client()):
            self.assertIn(client.get(self.base + '/statistics/summary').status_code, (401, 403))

    def test_translation_denied_before_dispatch_and_after_revocation(self):
        self.change(translation=False)
        with patch.object(self.runtime.plugins, 'generate') as generate:
            response = self.admin.post(self.base + '/translation-suggestions', json=dict(source='Hello'))
            self.assertEqual(response.status_code, 403, response.json)
            generate.assert_not_called()
        self.change(translation=True)
        def revoke(*args):
            self.change(translation=False)
            return TranslationResponse('editor_line::Hidden answer')
        with patch.object(self.runtime.plugins, 'generate', side_effect=revoke) as generate:
            response = self.admin.post(self.base + '/translation-suggestions', json=dict(source='Hello'))
            self.assertEqual(response.status_code, 403, response.json)
            self.assertNotIn('Hidden answer', response.get_data(as_text=True))
            self.assertEqual(generate.call_count, 1)

    def test_dashboard_does_not_disclose_denied_file_catalog_or_task_counts(self):
        self.change(account=2, dialogues=False, tasks=False)
        page = self.member.get('/api/v1/dashboard')
        self.assertEqual(page.status_code, 200, page.json)
        project = page.json['projects'][self.pid]
        self.assertEqual(project['files'], {})
        self.assertFalse(project['download_allowed'])
        self.assertEqual(project['progress']['translation']['total'], 0)
        self.assertEqual(project['progress']['tasks']['total'], 0)

