"""Portable release copy follows the project, not the editor's UI language."""
from copy import deepcopy
import unittest

from scriptneko.game_patches.branding import normalize_branding
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.localization import language, readme
from scriptneko.game_patches.reader import validate_manifest
import test_game_patches as fixtures


class PresentationTests(unittest.TestCase):
    def test_target_language_variants_and_english_fallback(self):
        for value, expected in [('pl', 'pl'), ('pl-PL', 'pl'), ('PL_pl', 'pl'), ('en-GB', 'en'),
                                ('ja', 'en'), ('de-DE', 'en'), ('', 'en'), (None, 'en')]:
            with self.subTest(locale=value):
                self.assertEqual(language(value), expected)

    def test_readme_uses_one_language_and_omits_empty_custom_sections(self):
        branding = normalize_branding({'title': 'Synthetic patch', 'version': '1'})
        polish = readme({'locale': 'pl-PL', 'branding': branding}).decode('utf-8')
        english = readme({'locale': 'en', 'branding': branding}).decode('utf-8')
        self.assertIn('Rozpakuj CAŁĄ paczkę', polish)
        self.assertNotIn('Extract the ENTIRE ZIP', polish)
        self.assertIn('Extract the ENTIRE ZIP', english)
        self.assertNotIn('Podziękowania', polish)
        self.assertNotIn('Credits', english)
        self.assertEqual(readme({'locale': 'zh-Hans', 'branding': branding}), english.encode('utf-8'))
        custom = readme({'locale': 'pl', 'branding': dict(branding, credits='Ekipa testowa')}).decode('utf-8')
        self.assertIn('Podziękowania\n\nEkipa testowa', custom)

    def test_palette_is_bounded_hex_and_unknown_fields_fail_closed(self):
        branding = {'title': 'Synthetic', 'version': '1', 'colors': {'background': '#AABBCC', 'progress': '#001122'}}
        self.assertEqual(normalize_branding(branding)['colors'], {'background': '#aabbcc', 'progress': '#001122'})
        for colors in (None, [], {'unknown': '#112233'}, {'text': 'url(file://x)'},
                       {'text': '#fff'}, {'text': 123}, {'text': '#000000\n'}):
            with self.subTest(colors=colors), self.assertRaises(PatchError):
                normalize_branding(dict(branding, colors=colors))

    def test_legacy_command_normalization_keeps_frozen_intent_shape(self):
        branding = normalize_branding({'title': 'Synthetic', 'version': '1'})
        self.assertNotIn('colors', branding)
        self.assertNotIn('readme_text', branding)
        self.assertEqual(branding['accent'], '#8b5cf6')
        self.assertEqual(normalize_branding(branding), branding)

    def test_custom_readme_replaces_generated_body_in_every_locale_as_plain_utf8(self):
        branding = normalize_branding({'title': 'Synthetic', 'version': '1', 'credits': 'Hidden automatic credits',
                                      'readme_text': '  Moje instrukcje 日本語\r\n\r\n<b>Literalny tekst</b>\rOstatnia linia  '})
        self.assertEqual(branding['readme_text'], 'Moje instrukcje 日本語\n\n<b>Literalny tekst</b>\nOstatnia linia')
        for locale in ('pl', 'en', 'ja-JP'):
            with self.subTest(locale=locale):
                body = readme({'locale': locale, 'branding': branding})
                self.assertEqual(body, (branding['readme_text'] + '\n').encode('utf-8'))
                self.assertNotIn(b'Hidden automatic credits', body)

    def test_cleared_readme_restores_localized_generation_and_english_fallback(self):
        automatic = normalize_branding({'title': 'Synthetic', 'version': '1'})
        cleared = normalize_branding(dict(automatic, readme_text=' \r\n\t '))
        self.assertEqual(cleared['readme_text'], '')
        for locale in ('en', 'pl-PL', 'de-DE'):
            with self.subTest(locale=locale):
                self.assertEqual(readme({'locale': locale, 'branding': cleared}),
                                 readme({'locale': locale, 'branding': automatic}))

    def test_readme_override_is_bounded_plain_text_without_control_characters(self):
        base = {'title': 'Synthetic', 'version': '1'}
        self.assertEqual(len(normalize_branding(dict(base, readme_text='x' * 20000))['readme_text']), 20000)
        for value in (None, 42, [], 'x' * 20001, 'unsafe\x00text', 'unsafe\x1btext', '\ud800'):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(PatchError):
                normalize_branding(dict(base, readme_text=value))


class PackagedPresentationTests(unittest.TestCase):
    setUp = fixtures.PackageTests.setUp
    package = fixtures.PackageTests.package

    def test_new_colors_reach_manifest_and_strict_reader(self):
        self.branding['colors'] = {'surface': '#172331', 'accent_text': '#f9f9ff'}
        _, extracted, _ = self.package()
        from scriptneko.game_patches.reader import load_release
        manifest = load_release(extracted)
        self.assertEqual(manifest['branding']['colors'], self.branding['colors'])
        old = deepcopy(manifest)
        del old['branding']['colors']
        validate_manifest(old)
        for value in ({'text': '#fff'}, {'text': None}, {'command': '#123456'}):
            bad = deepcopy(manifest)
            bad['branding']['colors'] = value
            with self.assertRaises(PatchError):
                validate_manifest(bad)

    def test_readme_in_zip_is_target_locale_not_bilingual(self):
        from zipfile import ZipFile
        archive, _, _ = self.package()
        with ZipFile(archive) as stored:
            copy = stored.read('README.txt').decode('utf-8')
        self.assertIn('Rozpakuj CAŁĄ paczkę', copy)
        self.assertNotIn('EN:', copy)
        self.assertIn('Podziękowania\n\nEveryone', copy)


if __name__ == '__main__':
    unittest.main()
