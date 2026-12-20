"""Character-scan optimization preserves the former fail-closed contract."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scriptneko.localization import CatalogError, Localizations, _well_formed, read_catalog


NAME_ERROR = 'Language names must be nonempty text up to 100 characters'
MESSAGE_ERROR = 'Messages must be text up to 16384 characters without control characters'


def legacy_well_formed(value):
    return not any(0xd800 <= ord(char) <= 0xdfff for char in value)


def legacy_valid(field, value):
    if field in ('name', 'native_name'):
        return (isinstance(value, str) and bool(value.strip()) and legacy_well_formed(value)
                and len(value) <= 100 and not any(ord(char) < 32 for char in value))
    return (isinstance(value, str) and legacy_well_formed(value) and len(value) <= 16384
            and not any(ord(char) < 32 and char not in '\n\r\t' for char in value))


class LocalizationCharacterValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='scriptneko-locale-characters-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, language='en', field='message', value='Welcome {name}'):
        catalog = {'schema_version': 1, 'language': language, 'name': language,
                   'native_name': language, 'direction': 'ltr',
                   'messages': {'example.label': 'Welcome {name}', 'example.other': 'Fallback'}}
        if field == 'message':
            catalog['messages']['example.label'] = value
        else:
            catalog[field] = value
        path = self.root / (language + '.json')
        # Exercise actual JSON escape decoding, including surrogate pairs.
        raw = json.dumps(catalog, ensure_ascii=True)
        path.write_text(raw, encoding='utf-8')
        decoded = json.loads(raw)
        return path, (decoded['messages']['example.label'] if field == 'message' else decoded[field])

    def assert_legacy_outcome(self, field, value):
        path, decoded = self.write(field=field, value=value)
        if legacy_valid(field, decoded):
            accepted = read_catalog(path, self.root)
            actual = accepted['messages']['example.label'] if field == 'message' else accepted[field]
            self.assertEqual(actual, decoded)
        else:
            with self.assertRaises(CatalogError) as caught:
                read_catalog(path, self.root)
            self.assertEqual(str(caught.exception), MESSAGE_ERROR if field == 'message' else NAME_ERROR)

    def test_surrogate_predicate_matches_legacy_for_every_surrogate_and_boundaries(self):
        points = list(range(0xd800, 0xe000)) + [0, 0x1f, 0x20, 0x7f, 0x80, 0xd7fe,
                                                  0xd7ff, 0xe000, 0xe001, 0xffff, 0x10000,
                                                  0x1f600, 0x10fffe, 0x10ffff]
        for point in points:
            for value in (chr(point), 'żółw ' + chr(point) + ' 日本語'):
                with self.subTest(point=hex(point), length=len(value)):
                    self.assertEqual(_well_formed(value), legacy_well_formed(value))
        self.assertTrue(_well_formed(''))
        self.assertFalse(_well_formed('\ud800\udfff'))

    def test_all_c0_controls_and_unicode_boundaries_match_decoded_catalog_contract(self):
        values = [None, False, 1, [], {}, '', ' ', 'żółw 日本語 😀', 'x' * 100, 'x' * 101]
        points = list(range(32)) + [0x20, 0x7f, 0x80, 0x85, 0x9f, 0xa0, 0xd7ff,
                                   0xd800, 0xdbff, 0xdc00, 0xdfff, 0xe000, 0xffff,
                                   0x10000, 0x10ffff]
        values += ['left' + chr(point) + 'right' for point in points]
        values += ['\ud800\udfff', 'a\udbff\udfffb', 'x' * 16384, 'x' * 16385]
        for field in ('name', 'native_name', 'message'):
            for value in values:
                with self.subTest(field=field, value=repr(value)[:80]):
                    self.assert_legacy_outcome(field, value)

    def test_invalid_english_fails_with_exact_diagnostic(self):
        for field, value, error in (('name', 'English\t', NAME_ERROR),
                                    ('native_name', 'English\ud800', NAME_ERROR),
                                    ('message', 'Welcome\x00{name}', MESSAGE_ERROR),
                                    ('message', 'Welcome\udfff{name}', MESSAGE_ERROR)):
            with self.subTest(field=field, value=repr(value)):
                self.write(field=field, value=value)
                with self.assertRaises(CatalogError) as caught:
                    Localizations(self.root)
                self.assertEqual(str(caught.exception), error)

    def test_invalid_optional_catalog_is_excluded_and_rendering_preserves_allowed_text(self):
        self.write(value='Welcome {name}\t\n\r😀')
        translated = 'Witaj {name}\t\n\rżółw 日本語 😀'
        self.write('pl', value=translated)
        invalid = [('name', 'German\x1f', NAME_ERROR), ('native_name', 'Deutsch\udfff', NAME_ERROR),
                   ('message', 'Hallo\x0b{name}', MESSAGE_ERROR), ('message', 'Hallo\ud800{name}', MESSAGE_ERROR)]
        for field, value, error in invalid:
            with self.subTest(field=field, value=repr(value)):
                self.write('de', field, value)
                registry = Localizations(self.root)
                snapshot = registry.snapshot()
                self.assertEqual(set(snapshot['catalogs']), {'en', 'pl'})
                self.assertEqual(snapshot['diagnostics'], [{'file': 'locales/de.json', 'error': error}])
                self.assertEqual(registry.text('example.label', 'pl', {'name': 'Ada'}),
                                 translated.replace('{name}', 'Ada'))
                self.assertEqual(registry.text('example.label', 'de', {'name': 'Ada'}),
                                 'Welcome Ada\t\n\r😀')
                self.assertEqual(registry.text('example.other', 'pl'), 'Fallback')


if __name__ == '__main__':
    unittest.main()
