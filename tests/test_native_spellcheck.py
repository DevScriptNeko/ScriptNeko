"""Focused dictionary selection, worker ownership and Windows spelling checks."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scriptneko.desktop.preferences import Preferences
from scriptneko.desktop.spellcheck import (Dictionary, check_text, installed_dictionaries,
                                          resolve_language, valid_language)
from scriptneko.settings import DeviceSettings


class DictionarySelectionTests(unittest.TestCase):
    def test_exact_dictionary_is_case_insensitive_and_never_changes_explicit_dialect(self):
        dictionaries = (Dictionary('en-US', 'English'), Dictionary('pl-PL', 'Polish'))
        self.assertEqual(resolve_language('EN-us', dictionaries), 'en-US')
        self.assertIsNone(resolve_language('en-GB', dictionaries))
        self.assertIsNone(resolve_language('pt', dictionaries))

    def test_neutral_language_uses_windows_default_or_a_single_installed_variant(self):
        dictionaries = (Dictionary('en-GB', 'British'), Dictionary('en-US', 'American'))
        with patch('scriptneko.desktop.spellcheck._specific_locale', return_value='en-US'):
            self.assertEqual(resolve_language('en', dictionaries), 'en-US')
        with patch('scriptneko.desktop.spellcheck._specific_locale', return_value='en-US'):
            self.assertEqual(resolve_language('en', dictionaries[:1]), 'en-GB')

    def test_ambiguous_neutral_language_requires_a_choice_if_default_is_not_installed(self):
        dictionaries = (Dictionary('pt-PT', 'Portugal'), Dictionary('pt-BR', 'Brazil'))
        with patch('scriptneko.desktop.spellcheck._specific_locale', return_value='pt-AO'):
            self.assertIsNone(resolve_language('pt', dictionaries))

    def test_old_device_preferences_cannot_override_account_spelling_settings(self):
        for value in ['', 'pl-PL', 'en', 'zh-Hant-TW']:
            DeviceSettings.parse({'spellcheck_language': value, 'spellcheck': True})
        for value in [None, 1, 'pl_PL', 'pl;launch', 'pl\0-PL', 'en-' + 'a' * 70]:
            with self.assertRaises(ValueError):
                DeviceSettings.parse({'spellcheck_language': value})
        with tempfile.TemporaryDirectory() as directory:
            identity = dict(server_id='fixture', project_id='project-a', actor_id=1)
            preferences = Preferences(identity, root=Path(directory))
            preferences.save(dict(spellcheck=True, spellcheck_language='pl-PL'))
            self.assertNotIn('spellcheck_language', preferences.load({}))
            self.assertNotIn('spellcheck', preferences.load({}))
            other = Preferences(identity | {'project_id': 'project-b'}, root=Path(directory))
            self.assertEqual(other.load({'spellcheck_language': ''})['spellcheck_language'], '')

    def test_invalid_text_never_reaches_com(self):
        self.assertEqual(check_text('  ', 'pl-PL'), ())
        self.assertFalse(valid_language('pl\0-PL'))
        with self.assertRaises(ValueError):
            check_text('hidden\0suffix', 'pl-PL')


class SpellingWorkerTests(unittest.TestCase):
    def setUp(self):
        from scriptneko.desktop.renderer import NativeOverlay
        self.overlay = NativeOverlay.__new__(NativeOverlay)
        self.overlay.translation = Mock(get=Mock(return_value='a draft'))
        self.overlay.spellcheck_var = Mock(get=Mock(return_value=True))
        self.overlay.spellcheck_generation = 1
        self.overlay.spellcheck_running = False
        self.overlay.spellcheck_pending = False
        self.overlay.spellcheck_after_id = None
        self.overlay.spelling_settings = dict(enabled=True, language='', revision='0'*64, dictionaries_generation=0)
        self.overlay.dictionaries = (Dictionary('pl-PL', 'Polish'),)
        self.overlay.dictionaries_pending = False
        self.overlay.controller = SimpleNamespace(entry=dict(target_locale='pl'), closed=False,
                                                 dispatch=Mock())
        self.overlay.root = Mock(after=Mock(return_value='pending-timer'))
        self.overlay._apply_spellcheck_result = Mock()

    def test_project_target_is_default_and_an_explicit_missing_language_does_not_fallback(self):
        self.assertEqual(self.overlay._effective_dictionary(), 'pl-PL')
        self.overlay.spelling_settings['language'] = 'en-GB'
        self.assertIsNone(self.overlay._effective_dictionary())
        with patch('scriptneko.desktop.renderer.threading.Thread') as thread:
            self.overlay._run_spellcheck()
            thread.assert_not_called()

    def test_checks_are_single_flight_and_latest_text_is_coalesced(self):
        with patch('scriptneko.desktop.renderer.threading.Thread') as thread:
            self.overlay._run_spellcheck()
            self.assertTrue(self.overlay.spellcheck_running)
            self.overlay._run_spellcheck()
            self.assertTrue(self.overlay.spellcheck_pending)
            thread.assert_called_once()
        self.overlay.spellcheck_generation = 2
        self.overlay._spellcheck_finished(1, 'a draft', 'pl-PL', True, ((0, 1),))
        self.overlay._apply_spellcheck_result.assert_not_called()
        self.overlay.root.after.assert_called_once_with(0, self.overlay._run_spellcheck)

    def test_dictionary_switch_and_close_discard_worker_results(self):
        self.overlay.spelling_settings['language'] = 'en-GB'
        self.overlay._spellcheck_finished(1, 'a draft', 'pl-PL', True, ((0, 1),))
        self.overlay._apply_spellcheck_result.assert_not_called()
        self.overlay.controller.closed = True
        self.overlay._spellcheck_finished(1, 'a draft', 'pl-PL', True, ((0, 1),))
        self.overlay.root.after.assert_not_called()

    def test_project_target_change_discards_a_result_from_the_previous_project_language(self):
        self.overlay.controller.entry['target_locale'] = 'en'
        self.overlay._spellcheck_finished(1, 'a draft', 'pl-PL', True, ((0, 1),))
        self.overlay._apply_spellcheck_result.assert_not_called()

    def test_outdated_dictionary_enumeration_cannot_replace_a_newer_snapshot(self):
        self.overlay.dictionary_generation = 2
        self.overlay._dictionaries_loaded(1, True, (Dictionary('en-US', 'English'),))
        self.assertEqual(self.overlay.dictionaries, (Dictionary('pl-PL', 'Polish'),))
        self.overlay._apply_spellcheck_result.assert_not_called()

    def test_an_existing_debounce_is_not_delayed_by_worker_completion(self):
        self.overlay.spellcheck_pending = True
        self.overlay.spellcheck_after_id = 'newer-debounce'
        self.overlay._spellcheck_finished(1, 'a draft', 'pl-PL', True, ((0, 1),))
        self.overlay._apply_spellcheck_result.assert_called_once()
        self.overlay.root.after.assert_not_called()

    def test_refresh_after_close_cannot_access_widgets(self):
        self.overlay.dictionary_generation = 1
        self.overlay.controller.closed = True
        self.overlay._dictionaries_loaded(1, True, self.overlay.dictionaries)
        self.overlay._apply_spellcheck_result.assert_not_called()

    def test_catalog_change_during_enumeration_refreshes_the_newest_catalog(self):
        self.overlay.dictionary_generation = 1
        self.overlay.dictionaries_loading = True
        self.overlay._schedule_spellcheck = Mock()
        self.overlay._refresh_dictionaries()
        self.assertTrue(self.overlay.dictionaries_pending)
        with patch.object(self.overlay, '_refresh_dictionaries') as refresh:
            self.overlay._dictionaries_loaded(1, True, self.overlay.dictionaries)
        refresh.assert_called_once_with()
        self.assertFalse(self.overlay.dictionaries_pending)

    def test_account_change_switches_checker_without_persisting_device_settings(self):
        self.overlay._schedule_spellcheck = Mock()
        self.overlay._refresh_dictionaries = Mock()
        self.overlay.apply_spelling_settings(dict(enabled=False, language='en-US', revision='1'*64, dictionaries_generation=1))
        self.overlay.spellcheck_var.set.assert_called_once_with(False)
        self.overlay.translation.tag_remove.assert_called_once_with('spell_error', '1.0', 'end')
        self.overlay._refresh_dictionaries.assert_called_once_with()
        self.overlay._schedule_spellcheck.assert_called_once_with()
        self.overlay.apply_spelling_settings(dict(enabled=False, language='en-US', revision='1'*64, dictionaries_generation=1))
        self.overlay._schedule_spellcheck.assert_called_once_with()

    def test_download_only_launches_fixed_windows_settings_uri(self):
        from scriptneko.desktop.spellcheck import open_dictionary_download
        with patch('scriptneko.desktop.spellcheck.os.name', 'nt'), \
                patch('scriptneko.desktop.spellcheck.os.startfile', create=True) as launch:
            open_dictionary_download()
        launch.assert_called_once_with('ms-settings:regionlanguage')


@unittest.skipUnless(sys.platform == 'win32', 'Windows spelling service')
class WindowsSpellingTests(unittest.TestCase):
    def test_installed_dictionary_checks_real_text_and_utf16_offsets(self):
        dictionaries = installed_dictionaries()
        self.assertEqual(len({item.language.casefold() for item in dictionaries}), len(dictionaries))
        if not (language := resolve_language('pl', dictionaries)):
            self.skipTest('Polish spelling dictionary is not installed on this Windows machine')
        text = '😀 To jest prawdziwa próba ortografii zzzzxyz.'
        ranges = check_text(text, language)
        misspelled = 'zzzzxyz'
        offset = len(text[:text.index(misspelled)].encode('utf-16-le')) // 2
        self.assertIn((offset, len(misspelled)), ranges)
        self.assertEqual(check_text('To jest prawdziwa próba ortografii.', language), ())


if __name__ == '__main__':
    unittest.main()
