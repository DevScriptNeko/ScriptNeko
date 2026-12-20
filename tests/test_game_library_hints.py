"""Picker hints use synthetic names and metadata, never installed payload bytes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scriptneko.adapters.game_library_hints import recipe_hints
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import GameLibraryPathError


class LibraryRecipeHintsTests(TestCase):
    def profiles(self, *names):
        return (SimpleNamespace(files=tuple(SimpleNamespace(name=name) for name in names)),)

    def hints(self, roots, profiles, **kwargs):
        with patch('scriptneko.adapters.game_library_hints.profile_files', side_effect=lambda profile: profile.files):
            return recipe_hints(tuple(SimpleNamespace(root=Path(root)) for root in roots),
                                profiles, authorize=kwargs.pop('authorize', lambda: None), **kwargs)

    def test_nested_complete_source_set_is_only_a_candidate_without_payload_read(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'nested/game').mkdir(parents=True)
            for name in ('scene.int', 'image.int'):
                (root / 'nested/game' / name).write_bytes(b'wrong digest is deliberately not checked')
            (root / 'inert.exe').write_bytes(b'not executed')
            with patch('scriptneko.game_library.paths.open_readonly', side_effect=AssertionError('Payload read')):
                self.assertEqual(self.hints([root], self.profiles('scene.int', 'image.int')), ('candidate',))

    def test_separate_roots_or_missing_sources_are_not_combined_into_a_recipe(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for directory, name in [('one', 'scene.int'), ('two', 'image.int')]:
                (root / directory).mkdir()
                (root / directory / name).write_bytes(b'inert')
            self.assertEqual(self.hints([root], self.profiles('scene.int', 'image.int')), ('none',))

    def test_limited_unsafe_or_changed_inventory_is_unchecked(self):
        for error in (GameLibraryPathError('linked_path'), GameLibraryPathError('file_count_limit'), OSError('private path')):
            with patch('scriptneko.adapters.game_library_hints.list_relative_files', side_effect=error):
                self.assertEqual(self.hints(['/synthetic'], self.profiles('scene.int')), ('unchecked',))

    def test_deadline_or_global_visit_budget_does_not_report_no_match(self):
        ticks = iter((0, 6, 7, 8))
        with patch('scriptneko.adapters.game_library_hints.list_relative_files', side_effect=AssertionError('Past deadline')):
            self.assertEqual(self.hints(['/first', '/second'], self.profiles('scene.int'), clock=lambda: next(ticks)), ('unchecked', 'unchecked'))
        with patch('scriptneko.adapters.game_library_hints.MAX_HINT_VISITS', 1), patch('scriptneko.adapters.game_library_hints.list_relative_files', return_value=('other.int',)):
            self.assertEqual(self.hints(['/first'], self.profiles('scene.int')), ('unchecked',))

    def test_truncated_profile_or_source_catalog_never_claims_no_recipe(self):
        profiles = self.profiles('scene.int') + self.profiles('image.int')
        with patch('scriptneko.adapters.game_library_hints.MAX_HINT_PROFILES', 1), patch('scriptneko.adapters.game_library_hints.list_relative_files', return_value=('other.int',)):
            self.assertEqual(self.hints(['/first'], profiles), ('unchecked',))
        with patch('scriptneko.adapters.game_library_hints.MAX_HINT_SOURCES', 1):
            self.assertEqual(self.hints(['/first'], self.profiles('scene.int', 'image.int')), ('unchecked',))

    def test_no_active_profiles_requires_no_installed_directory_access(self):
        with patch('scriptneko.adapters.game_library_hints.list_relative_files', side_effect=AssertionError('Unnecessary inventory')):
            self.assertEqual(self.hints(['/first'], ()), ('none',))

    def test_bundled_lookup_path_is_only_a_hint_even_inside_a_nested_installation(self):
        names = ('game/data/scene.pck', 'cover.jpg')
        with patch('scriptneko.adapters.game_library_hints.list_relative_files', return_value=names):
            self.assertEqual(self.hints(['/gog'], (), anchors=['Data/Scene.pck']), ('bundled',))
            self.assertEqual(self.hints(['/epic'], (), anchors=['Other/Scene.pck']), ('none',))
            self.assertEqual(self.hints(['/steam'], self.profiles('cover.jpg'), anchors=['scene.pck']), ('candidate',))

    def test_current_authority_loss_propagates_instead_of_returning_metadata(self):
        def denied():
            raise GameAssetError('forbidden', 'Revoked')
        with self.assertRaises(GameAssetError) as error:
            self.hints(['/first'], (), authorize=denied)
        self.assertEqual(error.exception.code, 'forbidden')

    def test_8192_source_recipe_can_match_nested_metadata_without_hashing(self):
        names = tuple('images/%04d.g00' % index for index in range(8192))
        with patch('scriptneko.adapters.game_library_hints.list_relative_files', return_value=tuple('game/' + name for name in names)):
            self.assertEqual(self.hints(['/first'], self.profiles(*names)), ('candidate',))
