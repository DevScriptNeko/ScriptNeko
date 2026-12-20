"""Native import binds languages before lazy editor initialization."""
from hashlib import sha256
from uuid import uuid4

from fixture_data import insert_entry
import test_game_asset_imports as native_fixture
import test_plugin_app as fixture


class NativeLanguageBindingTests(fixture.AppTestCase):
    setUp = native_fixture.NativeImportTests.setUp
    post = native_fixture.NativeImportTests.post
    ready = native_fixture.NativeImportTests.ready

    def _assert_no_entries(self, identity):
        with self.runtime.project_work() as work:
            self.assertFalse(work.projects.has_entries(identity))

    def _snapshot(self, identity):
        with self.runtime.project_work() as work:
            project = work.projects.get(identity)
            metadata = work.connection.execute(
                'SELECT metadata FROM projects WHERE id=?', (identity,)
            ).fetchone()[0]
            context_version = work.projects.context_version(identity)
        native = project.metadata.get('_game_assets_import')
        receipts = {}
        if native:
            root = self.service._directory(native)
            for name in ('job.json', 'workspace/workspace.json', 'publication.json'):
                receipts[name] = sha256((root / name).read_bytes()).hexdigest()
        return metadata, context_version, receipts

    def _assert_bound(self, identity):
        base = f'/api/v1/projects/{identity}'
        current = self.client.get(base + '/configuration')
        self.assertEqual(current.status_code, 200, current.json)
        pair = {key: current.json[key] for key in ('source_locale', 'target_locale')}
        before = self._snapshot(identity)
        for route in ('languages', 'configuration'):
            for change in ({'source_locale': 'ja'}, {'target_locale': 'de'}):
                with self.subTest(route=route, change=change):
                    values = change
                    if route == 'configuration':
                        values = dict(revision=current.json['revision'],
                                      story_context='Must roll back with the rejected pair',
                                      glossary=[{'term': 'Hello', 'trans': 'Rejected'}],
                                      **change)
                    rejected = self.client.patch(base + '/' + route, json=values)
                    self.assertEqual(rejected.status_code, 409, rejected.json)
                    self.assertEqual(rejected.json['code'], 'native_language_bound')
                    self.assertEqual(self._snapshot(identity), before)
                    self.assertEqual(self.client.get(base + '/configuration').json, current.json)
        same = self.client.patch(base + '/languages', json=pair)
        self.assertEqual(same.status_code, 200, same.json)
        self.assertEqual(self._snapshot(identity), before)
        allowed = self.client.patch(base + '/configuration', json=dict(
            revision=current.json['revision'], story_context='Allowed context edit', **pair))
        self.assertEqual(allowed.status_code, 200, allowed.json)
        self.assertEqual(allowed.json['story_context'], 'Allowed context edit')
        self.assertEqual({key: allowed.json[key] for key in pair}, pair)
        self._assert_no_entries(identity)

    def _ordinary(self):
        response = self.client.post('/api/v1/projects', json=dict(
            name='Ordinary draft', folder='Ordinary-' + uuid4().hex[:12],
            status='draft', engine='', templates=['fixture'],
            source_locale='en', target_locale='pl', prompt_mode='default'))
        self.assertEqual(response.status_code, 201, response.json)
        identity = response.json['id']
        with self.runtime.project_work() as work:
            self.assertNotIn('_game_assets_import', work.projects.get(identity).metadata)
        self._assert_no_entries(identity)
        return response.json

    def test_native_draft_languages_are_bound_before_editor_entries_exist(self):
        self.assertEqual(self.post().status_code, 202)
        imported = self.ready()
        identity = imported['project']['id']
        self.assertEqual(imported['project']['status'], 'draft')
        self.assertEqual(imported['inspection']['dialogue'], 1)
        self._assert_no_entries(identity)
        self._assert_bound(identity)

    def test_graphics_only_native_project_keeps_the_same_language_binding(self):
        self.assertEqual(self.post({'image.int': self.inputs['image.int']}).status_code, 202)
        imported = self.ready()
        identity = imported['project']['id']
        self.assertEqual(imported['inspection']['dialogue'], 0)
        self.assertEqual(imported['inspection']['image'], 1)
        self.assertEqual(imported['templates'], [])
        self._assert_no_entries(identity)
        self._assert_bound(identity)

    def test_ordinary_draft_can_change_languages_through_both_routes(self):
        project = self._ordinary()
        base = f"/api/v1/projects/{project['id']}"
        first = self.client.patch(base + '/languages', json={'source_locale': 'ja'})
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual((first.json['source_locale'], first.json['target_locale']), ('ja', 'pl'))
        current = self.client.get(base + '/configuration').json
        second = self.client.patch(base + '/configuration', json=dict(
            revision=current['revision'], target_locale='de', story_context='Ordinary edit'))
        self.assertEqual(second.status_code, 200, second.json)
        self.assertEqual((second.json['source_locale'], second.json['target_locale']), ('ja', 'de'))
        self.assertEqual(second.json['story_context'], 'Ordinary edit')
        self._assert_no_entries(project['id'])

    def test_ordinary_project_with_entries_retains_its_existing_guard(self):
        project = self._ordinary()
        with fixture.data().connection() as connection:
            insert_entry(connection, project['folder'], 'generated.json',
                         unit_id='generated', source_text='Generated text')
        base = f"/api/v1/projects/{project['id']}"
        current = self.client.get(base + '/configuration').json
        before = self._snapshot(project['id'])
        for route in ('languages', 'configuration'):
            with self.subTest(route=route):
                values = {'target_locale': 'de'}
                if route == 'configuration':
                    values['revision'] = current['revision']
                response = self.client.patch(base + '/' + route, json=values)
                self.assertEqual(response.status_code, 409, response.json)
                self.assertEqual(response.json['code'], 'conflict')
                self.assertEqual(self._snapshot(project['id']), before)
