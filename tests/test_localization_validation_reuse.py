"""Validation reuse never reuses file trust, message contents or source parameters."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import scriptneko.localization as locale


def catalog(language, messages):
    return {'schema_version': 1, 'language': language, 'name': language,
            'native_name': language, 'direction': 'ltr', 'messages': messages}


class ValidationReuseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, language, messages, root=None):
        root = root or self.root
        root.mkdir(parents=True, exist_ok=True)
        path = root / (language + '.json')
        path.write_text(json.dumps(catalog(language, messages)), encoding='utf-8')
        return path

    def test_shared_keys_are_validated_once_per_rebuild_but_all_values_remain_checked(self):
        self.write('en', {'example.title': 'Hello {name}', 'example.other': 'Other'})
        self.write('pl', {'example.title': 'Witaj {name}', 'example.other': 'Inne'})
        self.write('de', {'example.title': 'Hallo {name}', 'example.other': 'Andere'})
        original = locale._valid_key
        with patch.object(locale, '_valid_key', wraps=original) as validate:
            registry = locale.Localizations(self.root)
        self.assertEqual(validate.call_count, 2)
        # A reused identifier never makes a new invalid value acceptable.
        self.write('pl', {'example.title': '\ud800', 'example.other': 'Inne'})
        with patch.object(locale, '_valid_key', wraps=original) as validate:
            result = registry.snapshot()
        self.assertEqual(validate.call_count, 2)
        self.assertNotIn('pl', result['catalogs'])
        self.assertIn('de', result['catalogs'])
        self.assertEqual(result['diagnostics'][0]['file'], 'locales/pl.json')

    def test_direct_catalog_reads_always_validate_keys_independently(self):
        path = self.write('en', {'example.title': 'Title'})
        with patch.object(locale, '_valid_key', wraps=locale._valid_key) as validate:
            locale.read_catalog(path, self.root)
            locale.read_catalog(path, self.root)
        self.assertEqual(validate.call_count, 2)

    def test_key_reuse_is_bounded_and_uncached_identifiers_are_still_validated(self):
        validated = set()
        with patch.object(locale, 'LIMIT_MESSAGES', 2), patch.object(locale, '_valid_key', wraps=locale._valid_key) as validate:
            for index in range(5):
                path = self.write('en', {'example.key' + str(index): 'Text'})
                locale._read_catalog(path, self.root, validated)
            invalid = self.write('en', {'example.constructor': 'Invalid'})
            with self.assertRaisesRegex(locale.CatalogError, 'Invalid message key'):
                locale._read_catalog(invalid, self.root, validated)
        self.assertEqual(len(validated), 2)
        self.assertEqual(validate.call_count, 6)

    def test_duplicate_json_and_control_characters_are_rejected_after_key_reuse(self):
        self.write('en', {'example.title': 'Title'})
        self.write('de', {'example.title': 'bad\x00value'})
        duplicate = self.write('pl', {'example.title': 'First'})
        text = duplicate.read_text(encoding='utf-8').replace('"First"', '"First", "example.title": "Second"')
        duplicate.write_text(text, encoding='utf-8')
        result = locale.Localizations(self.root).snapshot()
        self.assertEqual(set(result['catalogs']), {'en'})
        self.assertEqual({item['file'] for item in result['diagnostics']}, {'locales/de.json', 'locales/pl.json'})

    def test_host_and_plugin_parameters_are_isolated_and_refreshed_with_english(self):
        self.write('en', {'title': 'Host {person}'})
        self.write('pl', {'title': 'Host PL {person}'})
        package = self.root / 'plugin'
        contributions = package / 'locales'
        self.write('en', {'title': 'Plugin {item}'}, contributions)
        self.write('pl', {'title': 'Plugin PL {item}'}, contributions)
        registry = locale.Localizations(self.root, SimpleNamespace(records={'demo': {'path': package}}))
        self.assertEqual(registry.snapshot()['diagnostics'], [])
        self.assertEqual(registry.text('plugins.demo.title', 'pl', {'item': 'X'}), 'Plugin PL X')
        self.write('en', {'title': 'Plugin {changed}'}, contributions)
        changed = registry.snapshot()
        self.assertEqual(changed['catalogs']['en']['plugins.demo.title'], 'Plugin {changed}')
        self.assertNotIn('plugins.demo.title', changed['catalogs']['pl'])
        self.assertEqual(changed['catalogs']['pl']['title'], 'Host PL {person}')
        self.assertEqual(changed['diagnostics'], [{'file': 'plugins/demo/locales/pl.json',
                                                 'error': 'Message parameters differ from English: title'}])

    def test_invalid_optional_keys_cannot_enter_the_reuse_set(self):
        self.write('en', {'example.title': 'Title'})
        self.write('de', {'constructor': 'Invalid'})
        self.write('pl', {'constructor': 'Also invalid'})
        with patch.object(locale, '_valid_key', wraps=locale._valid_key) as validate:
            result = locale.Localizations(self.root).snapshot()
        self.assertEqual([call.args[0] for call in validate.call_args_list].count('constructor'), 2)
        self.assertEqual(set(result['catalogs']), {'en'})


if __name__ == '__main__':
    unittest.main()
