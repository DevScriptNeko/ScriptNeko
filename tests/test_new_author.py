"""Install independently authored packages; only the host fixture uses internals.

Extension sources and their selftest use public SDK imports only. This host
acceptance additionally exercises HTTP, real jobs, recipes and theme discovery.
"""
from fixture_data import fixture_source

from appearance_admin_helpers import select_template
from plugin_admin_helpers import post_settings
from contextlib import ExitStack
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from uuid import uuid4

import test_plugin_app as fixture
from author_fixture import write_author_theme

ROOT = Path(__file__).resolve().parents[1]


class NewAuthorTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.plugin = self.root / 'plugins/phrasebook'
        shutil.copytree(ROOT / 'examples/plugins/phrasebook', self.plugin,
                        ignore=shutil.ignore_patterns('__pycache__'))
        write_author_theme(self.root / 'appearance')
        self.app = self.stack.enter_context(fixture.application_fixture(
            plugin_root=self.root / 'plugins', appearance_root=self.root / 'appearance'))
        self.runtime = self.app.extensions['scriptneko']
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        response = post_settings(self.client, '/api/v1/settings/plugins/phrasebook', json={'enabled': True})
        self.assertEqual(response.status_code, 200, response.json)
        response = self.client.post('/api/v1/recipes', json={
            'operation_id': uuid4().hex, 'revision': None,
            'recipe': json.loads((self.plugin / 'recipe.json').read_text(encoding='utf-8'))})
        self.assertEqual(response.status_code, 200, response.json)
        response = self.client.post('/api/v1/projects', json={'folder': 'Author', 'name': 'Author',
            'engine': 'phrasebook', 'templates': ['Phrasebook messages'], 'source_locale': 'en', 'target_locale': 'pl'})
        self.assertEqual(response.status_code, 201, response.json)
        self.project_id = response.json['id']
        self.source = self.runtime.paths.projects / 'Author/a.phrasebook'
        self.source.write_text(json.dumps({'messages': {'greeting': {'source': 'Hello', 'speaker': 'A'}},
                                          'metadata': [42]}), encoding='utf-8')

    def test_author_selftest_runs_from_external_directory_without_private_imports(self):
        result = subprocess.run([sys.executable, str(self.plugin / 'selftest.py'), '-v'],
                                cwd=self.root, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))

    def test_external_provider_real_job_editor_ai_save_conflict_and_export(self):
        # Host test driver advances jobs deterministically; plugin has no runner access.
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.source), self.runtime.config.get_all(), 'Phrasebook messages', 1)
        for _ in range(10):
            result = self.runtime.jobs.run_once(job['id'])
            if result and result['state'] == 'completed':
                break
        else:
            self.fail('External provider did not finish: ' + str(result))
        ai = self.client.post(fixture.dialogue_translation_url('Author'), json={'source': 'Goodbye'})
        self.assertEqual(ai.status_code, 200, ai.json)
        self.assertEqual(ai.json['translated'], 'Do widzenia')
        rows = self.client.get(fixture.dialogue_query_url('Author', 'entries', 'a.phrasebook')).json['dialogues']
        self.assertEqual(rows[0]['target_text'], 'Cześć')
        row = rows[0]
        payload = {'id': row['id'], 'expected_revision': row['revision'],
                   'operation_id': 'author-manual-edit-0001', 'content': ''}
        saved = fixture.patch_entry(self.client, 'Author', payload)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(fixture.patch_entry(self.client, 'Author', payload).json, saved.json)
        conflict = fixture.patch_entry(self.client, 'Author', payload | {
            'operation_id': 'author-manual-edit-0002', 'content': 'Stale'})
        self.assertEqual(conflict.status_code, 409, conflict.json)
        with self.client.get(fixture.export_url('Author')) as response:
            self.assertEqual(response.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
                exported = json.loads(archive.read('a.phrasebook'))
        self.assertEqual(exported['messages']['greeting'], {'source': 'Hello', 'target': '', 'speaker': 'A'})
        self.assertEqual(exported['metadata'], [42])

    def test_reviewed_import_and_disabled_plugin_do_not_silently_fallback(self):
        response = self.client.post(fixture.document_import_url('Author'), json={
            'source_key': 'a.phrasebook', 'recipe_name': 'Phrasebook messages'})
        self.assertEqual(response.status_code, 200, response.json)
        plan = response.json['plan']
        response = self.client.post(fixture.document_import_url('Author',plan['id']), json={
            'choices': {change['key']: 'import' for change in plan['changes']}})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.client.get(fixture.dialogue_query_url('Author', 'entries', 'a.phrasebook')).json['total'], 1)
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/phrasebook', json={'enabled': False}).status_code, 200)
        self.assertEqual(self.client.post(fixture.dialogue_translation_url('Author'), json={'source': 'Hello'}).status_code, 400)
        self.assertEqual(self.client.post(fixture.document_import_url('Author'), json={
            'source_key': 'a.phrasebook', 'recipe_name': 'Phrasebook messages'}).status_code, 400)

    def test_project_recipes_keep_injected_plugin_registry(self):
        from scriptneko.adapters.project_recipes import ProjectRecipes
        facade = ProjectRecipes(catalog=self.runtime.project_catalog, store=self.runtime.recipe_store)
        recipe = facade.get_template('Phrasebook messages')
        self.assertIsNotNone(recipe)
        self.assertEqual(recipe.extract_texts(self.source)[0][2], 'Hello')

    def test_recipe_registry_is_explicit_and_does_not_follow_ambient_runtime(self):
        from scriptneko.adapters.project_recipes import ProjectRecipes
        from scriptneko.formats import FormatRegistry
        from scriptneko.sdk import FormatError
        from scriptneko import create_app
        empty = self.root / 'empty-plugins'
        empty.mkdir()
        other = create_app(self.root / 'other-data', environ={}, testing=True, plugin_root=empty)
        other_runtime = other.extensions['scriptneko']
        try:
            with other_runtime.context():
                with self.assertRaises(FormatError):
                    other_runtime.templates.registry.get('phrasebook:messages')
            self.assertIsNotNone(self.runtime.templates.registry.get('phrasebook:messages'))
            explicit = FormatRegistry()
            blank = self.root / 'empty-recipes'
            blank.mkdir()
            from scriptneko.adapters.recipe_store import RecipeStore
            from scriptneko.bootstrap.recipe_migration import migrate_recipes
            migrate_recipes(blank)
            store = RecipeStore(blank, explicit)
            with other_runtime.context():
                chosen = ProjectRecipes(catalog=self.runtime.project_catalog, store=store)
                self.assertIs(chosen.registry, explicit)
                self.assertEqual(chosen.get_project(self.project_id)['folder'], 'Author')
                host = ProjectRecipes(catalog=self.runtime.project_catalog, store=self.runtime.recipe_store)
                self.assertIsNotNone(host.registry.get('phrasebook:messages'))
                self.assertEqual(host.get_template('Phrasebook messages').extract_texts(self.source)[0][2], 'Hello')
        finally:
            other_runtime.close()

    def test_new_theme_selects_own_assets_and_preserves_editor_contract(self):
        self.assertEqual(self.runtime.appearance.errors, [])
        selected = select_template(self.client, 'author_mint')
        self.assertEqual(selected.status_code, 200, selected.json)
        for route in ('/', '/translator/Author/', '/editor/Author/'):
            response = self.client.get(route)
            self.assertEqual(response.status_code, 200, route)
            self.assertIn('/appearance/assets/author_mint/theme.css', response.text)
        editor = self.client.get('/editor/Author/').text
        self.assertIn('id="tgt-ta"', editor)
        self.assertIn('/appearance/assets/author_mint/overlay-editor.css', editor)
        with self.client.get('/appearance/assets/author_mint/theme.css') as asset:
            self.assertEqual(asset.status_code, 200)
            self.assertIn('#247b64', asset.text)
        self.assertEqual(self.client.get('/appearance/assets/author_mint/template.json').status_code, 404)


if __name__ == '__main__':
    unittest.main()
