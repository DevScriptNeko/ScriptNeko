"""Disposable locale discovery, fallback, author errors and public transport."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from flask import Flask
from scriptneko.localization import CatalogError, Localizations, read_catalog
from scriptneko.adapters.http.localization import install


def catalog(language='en', messages=None):
    return {'schema_version': 1, 'language': language, 'name': language,
            'native_name': language, 'direction': 'ltr',
            'messages': {'example.title': 'Welcome {name}', 'example.other': 'Other text'} if messages is None else messages}


class LocalizationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='scriptneko-locales-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.write('en', catalog())

    def write(self, language, value):
        path = self.root / (language + '.json')
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        return path

    def test_selected_language_loads_only_it_and_english_with_fallback(self):
        self.write('pl', catalog('pl', {'example.title': 'Witaj {name}'}))
        self.write('fr', catalog('fr', {'example.title': 'Bonjour {name}'}))
        from scriptneko import localization
        with patch.object(localization, '_read_catalog', wraps=localization._read_catalog) as read:
            registry = Localizations(self.root, only_language='pl')
        self.assertEqual({call.args[0].name for call in read.call_args_list}, {'en.json', 'pl.json'})
        self.assertEqual({item['language'] for item in registry.snapshot()['languages']}, {'en', 'pl'})
        self.assertEqual(registry.text('example.title', 'pl', {'name': 'Ada'}), 'Witaj Ada')
        self.assertEqual(registry.text('example.other', 'pl'), 'Other text')
        with self.assertRaises(CatalogError):
            Localizations(self.root, only_language='../pl')

    def test_selected_language_still_rejects_invalid_catalogs(self):
        self.write('pl', catalog('pl', {'example.title': 'Witaj {wrong}'}))
        registry = Localizations(self.root, only_language='pl')
        self.assertEqual([row['language'] for row in registry.snapshot()['languages']], ['en'])
        self.assertEqual(registry.text('example.title', 'pl', {'name': 'Ada'}), 'Welcome Ada')

    def test_existing_bundled_catalogs_have_matching_keys_and_parameters(self):
        registry = Localizations()
        value = registry.snapshot()
        bundled = Path(__file__).resolve().parents[1] / 'locales'
        expected = {read_catalog(path, bundled)['language'] for path in bundled.glob('*.json')}
        self.assertEqual({item['language'] for item in value['languages']}, expected)
        self.assertTrue({'en', 'pl', 'ko'} <= expected)
        self.assertEqual(value['diagnostics'], [])
        self.assertGreater(len(value['catalogs']['en']), 1460)
        self.assertEqual(registry.text('v3.projects.heading', 'pl'), 'Projekty')
        korean = read_catalog(bundled / 'ko.json', bundled)['messages']
        key = 'v3.shell.openNavigation'
        self.assertEqual(registry.text(key, 'ko'), korean.get(key, value['catalogs']['en'][key]))

    def test_partial_new_language_is_discovered_without_restart_and_deleted_language_falls_back(self):
        registry = Localizations(self.root)
        original = registry.snapshot()['revision']
        self.write('de', catalog('de', {'example.title': 'Hallo {name}'}))
        result = registry.snapshot()
        self.assertNotEqual(result['revision'], original)
        self.assertIn('de', [item['language'] for item in result['languages']])
        self.assertEqual(registry.text('example.title', 'de', {'name': 'Ada'}), 'Hallo Ada')
        self.assertEqual(registry.text('example.other', 'de'), 'Other text')
        (self.root / 'de.json').unlink()
        registry.snapshot()
        self.assertEqual(registry.text('example.title', 'de', {'name': 'Ada'}), 'Welcome Ada')

    def test_label_lookup_uses_accepted_catalog_without_disk_discovery_or_copying(self):
        registry = Localizations(self.root)
        with patch.object(registry, '_sources', side_effect=AssertionError('Render performed filesystem discovery')):
            for _ in range(100):
                self.assertEqual(registry.text('example.title', 'en', {'name': 'Ada'}), 'Welcome Ada')
        self.write('pl', catalog('pl', {'example.title': 'Witaj {name}'}))
        self.assertEqual(registry.text('example.title', 'pl', {'name': 'Ada'}), 'Welcome Ada')
        registry.bundle('pl')
        self.assertEqual(registry.text('example.title', 'pl', {'name': 'Ada'}), 'Witaj Ada')

    def test_empty_translation_is_missing_and_blank_english_is_configuration_error(self):
        self.write('de', catalog('de', {'example.other': ''}))
        registry = Localizations(self.root)
        self.assertEqual(registry.text('example.other', 'de'), 'Other text')
        self.write('en', catalog('en', {'example.other': ''}))
        with self.assertRaises(CatalogError):
            registry.snapshot()

    def test_invalid_optional_files_are_reported_and_do_not_disable_other_languages(self):
        self.write('pl', catalog('pl', {'example.title': 'Witaj {name}'}))
        self.write('de', catalog('de', {'example.title': 'Hallo {incorrect}'}))
        self.write('fr', catalog('fr', {'unknown.key': 'Unknown'}))
        self.write('es', catalog('es', {'constructor': 'Bad'}))
        self.write('it', catalog('pt', {}))
        (self.root / 'ko.json').write_text('{broken', encoding='utf-8')
        value = Localizations(self.root).snapshot()
        self.assertEqual([item['language'] for item in value['languages']], ['en', 'pl'])
        self.assertEqual(len(value['diagnostics']), 5)
        self.assertTrue(all(set(item) == {'file', 'error'} for item in value['diagnostics']))

    def test_duplicate_json_properties_and_unsafe_or_large_files_are_rejected(self):
        path = self.root / 'de.json'
        path.write_text('{"language":"de","language":"en"}', encoding='utf-8')
        with self.assertRaisesRegex(CatalogError, 'Duplicate'):
            read_catalog(path, self.root)
        with self.assertRaisesRegex(CatalogError, 'inside'):
            read_catalog(self.root / 'en.json', self.root / 'subdirectory')
        path.write_bytes(b'x' * (2 * 1024 * 1024 + 1))
        with self.assertRaisesRegex(CatalogError, '2 MiB'):
            read_catalog(path, self.root)

    def test_cached_snapshot_cannot_be_modified_by_callers(self):
        registry = Localizations(self.root)
        value = registry.snapshot()
        value['catalogs']['en']['example.title'] = 'Corrupted'
        value['languages'].clear()
        self.assertEqual(registry.text('example.title', values={'name': 'Ada'}), 'Welcome Ada')
        self.assertEqual(len(registry.snapshot()['languages']), 1)

    def test_composed_app_policy_allows_catalog_loading_without_account(self):
        from scriptneko import create_app
        with tempfile.TemporaryDirectory(prefix='scriptneko-ui-language-app-') as directory:
            app = create_app(directory, environ={}, testing=True)
            self.addCleanup(app.extensions['scriptneko'].close)
            client = app.test_client()
            value = client.get('/api/v1/localization?language=pl')
            self.assertEqual(value.status_code, 200)
            self.assertEqual(value.json['language'], 'pl')
            self.assertEqual(set(value.json['catalogs']), {'en', 'pl'})
            page = client.get('/login')
            self.assertEqual(page.status_code, 200)
            self.assertIn(b'id="scriptneko-localization-bootstrap"', page.data)
            self.assertIn(b'data-i18n="login.username"', page.data)
            app.extensions['scriptneko'].close()

    def test_plugins_use_isolated_namespaces_and_fall_back_to_plugin_english(self):
        self.write('pl', catalog('pl', {}))
        package = self.root / 'plugin'; locale = package / 'locales'; locale.mkdir(parents=True)
        (locale / 'en.json').write_text(json.dumps(catalog('en', {'title': 'Extension', 'other': 'Extension fallback'})), encoding='utf-8')
        (locale / 'pl.json').write_text(json.dumps(catalog('pl', {'title': 'Rozszerzenie'})), encoding='utf-8')
        manager = SimpleNamespace(records={'my-plugin': {'path': package}})
        registry = Localizations(self.root, manager)
        self.assertEqual(registry.text('plugins.my-plugin.title', 'pl'), 'Rozszerzenie')
        self.assertEqual(registry.text('plugins.my-plugin.other', 'pl'), 'Extension fallback')
        self.assertEqual(registry.text('example.other', 'pl'), 'Other text')
        # Changing a contribution is discovered without reinitializing the manager.
        (locale / 'pl.json').write_text(json.dumps(catalog('pl', {'title': 'Nowe rozszerzenie'})), encoding='utf-8')
        registry.snapshot()
        self.assertEqual(registry.text('plugins.my-plugin.title', 'pl'), 'Nowe rozszerzenie')

    def test_public_read_only_api_and_host_bootstrap_share_one_validated_snapshot(self):
        app = Flask(__name__); registry = Localizations(self.root)
        app.extensions['scriptneko'] = SimpleNamespace(localization=registry)
        install(app, registry)
        client = app.test_client()
        value = client.get('/api/v1/localization')
        self.assertEqual(value.status_code, 200)
        self.assertEqual(value.headers['Cache-Control'], 'no-store')
        self.assertEqual(value.json, registry.bundle())
        self.write('de', catalog('de', {}))
        self.assertIn('de', [item['language'] for item in client.get('/api/v1/localization').json['languages']])
        self.assertEqual(client.get('/api/v1/localization?path=private').status_code, 400)
        self.assertEqual(client.get('/api/v1/localization?language=../private').status_code, 400)
        self.assertEqual(client.get('/api/v1/localization?language=en&language=pl').status_code, 400)
        german = client.get('/api/v1/localization?language=de').json
        self.assertEqual(set(german['catalogs']), {'en', 'de'})
        self.assertEqual(german['language'], 'de')
        self.assertEqual(client.post('/api/v1/localization').status_code, 405)
        with app.test_request_context():
            context = {}; app.update_template_context(context)
            self.assertEqual(context['localization_bootstrap'], registry.bundle())
        client.set_cookie('scriptneko_ui_language', 'de')
        self.assertEqual(client.get('/api/v1/localization').json['language'], 'de')

    def test_bundle_copies_only_selected_messages_and_detaches_all_mutable_data(self):
        class Unselected(dict):
            def __deepcopy__(self, memo):
                raise AssertionError('Copied unselected messages')

        self.write('de', catalog('de', {'example.title': 'Hallo {name}'}))
        self.write('pl', catalog('pl', {'example.title': 'Witaj {name}'}))
        self.write('fr', catalog('fr', {'unknown': 'Invalid'}))
        registry = Localizations(self.root)
        expected = registry.snapshot()
        catalogs = registry._snapshot['catalogs']
        with patch.dict(catalogs, {'de': Unselected(catalogs['de'])}):
            result = registry.bundle('pl')
            self.assertEqual(set(result['catalogs']), {'en', 'pl'})
            result['catalogs']['en'].clear()
            result['catalogs']['pl'].clear()
            result['languages'][0]['name'] = 'Changed'
            result['diagnostics'][0]['error'] = 'Changed'
            self.assertEqual(registry.bundle('zz')['language'], 'en')
        self.assertEqual(registry.snapshot(), expected)
        self.write('pl', catalog('pl', {'example.title': 'Nowy tekst {name}'}))
        self.assertEqual(registry.bundle('pl')['catalogs']['pl']['example.title'], 'Nowy tekst {name}')

    def test_bundle_size_is_independent_of_number_of_unselected_languages(self):
        for language in ('de', 'fr', 'pl', 'ko'):
            self.write(language, catalog(language, {'example.title': language + ' {name}'}))
        registry = Localizations(self.root)
        value = registry.bundle('de')
        self.assertEqual(len(value['languages']), 5)
        self.assertEqual(set(value['catalogs']), {'en', 'de'})
        self.assertEqual(registry.bundle('unknown')['language'], 'en')


if __name__ == '__main__':
    unittest.main()
