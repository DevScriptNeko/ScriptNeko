"""Independent regression cases for untrusted, declarative locale files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scriptneko.localization import CatalogError, Localizations, read_catalog


def catalog(language, messages):
    return {'schema_version': 1, 'language': language, 'name': language,
            'native_name': language, 'direction': 'ltr', 'messages': messages}


class LocalizationSecurityTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='scriptneko-localization-security-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.write(self.root, 'en', {'example.label': 'Example'})

    @staticmethod
    def write(root, language, messages):
        # ASCII encoding preserves surrogate escape sequences for decoder tests.
        path = root / (language + '.json')
        path.write_text(json.dumps(catalog(language, messages)), encoding='utf-8')
        return path

    def test_invalid_unicode_scalar_in_optional_catalog_is_excluded(self):
        self.write(self.root, 'de', {'example.label': '\ud800'})
        snapshot = Localizations(self.root).snapshot()
        self.assertNotIn('de', snapshot['catalogs'])
        self.assertEqual(len(snapshot['diagnostics']), 1)

    def test_invalid_unicode_scalar_in_source_is_catalog_error(self):
        self.write(self.root, 'en', {'example.label': '\udfff'})
        with self.assertRaises(CatalogError):
            Localizations(self.root)

    def test_deep_json_document_is_catalog_error(self):
        path = self.root / 'de.json'
        path.write_text('[' * 2000 + '0' + ']' * 2000, encoding='utf-8')
        with self.assertRaises(CatalogError):
            read_catalog(path, self.root)

    def test_plugin_source_collision_cannot_create_translations_without_english(self):
        # Rejecting only the EN file is insufficient: a valid translated subset
        # could otherwise enter PL while the shared EN baseline lacks its key.
        self.write(self.root, 'en', {'example.label': 'Example', 'plugins.demo.occupied': 'Host-owned'})
        self.write(self.root, 'pl', {})
        package = self.root / 'demo'
        locales = package / 'locales'
        locales.mkdir(parents=True)
        self.write(locales, 'en', {'occupied': 'Collision', 'safe': 'Plugin source'})
        self.write(locales, 'pl', {'safe': 'Plugin translation'})
        plugins = SimpleNamespace(records={'demo': {'path': package}})
        snapshot = Localizations(self.root, plugins).snapshot()
        source = snapshot['catalogs']['en']
        for language, messages in snapshot['catalogs'].items():
            self.assertTrue(set(messages).issubset(source), (language, set(messages) - set(source)))
        self.assertEqual(source['plugins.demo.occupied'], 'Host-owned')

    def test_generated_plugin_keys_obey_browser_safety_and_length_contract(self):
        for pid, key in (('constructor', 'name'), ('demo', 'x' * 256)):
            with self.subTest(plugin=pid):
                package = self.root / pid
                locales = package / 'locales'
                locales.mkdir(parents=True)
                self.write(locales, 'en', {key: 'Plugin source'})
                plugins = SimpleNamespace(records={pid: {'path': package}})
                snapshot = Localizations(self.root, plugins).snapshot()
                self.assertNotIn('plugins.' + pid + '.' + key, snapshot['catalogs']['en'])
                self.assertTrue(snapshot['diagnostics'])

    def test_symlinked_locale_root_is_rejected(self):
        alias = self.root / 'alias'
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except OSError as error:
            self.skipTest('Directory symlinks unavailable: ' + str(error))
        self.addCleanup(alias.unlink)
        with self.assertRaises(CatalogError):
            Localizations(alias)


if __name__ == '__main__':
    unittest.main()
