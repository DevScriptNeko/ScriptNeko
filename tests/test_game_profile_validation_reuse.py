"""Profile-wide validation reuses exact immutable source contracts eagerly."""
from dataclasses import FrozenInstanceError
import json
import unittest
from unittest.mock import patch

from scriptneko.game_assets import contracts, packages
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GamePackage,
                            GameProfile, GameSource, NativeFile, profile_from_dict,
                            profile_to_dict)


def source(name, digest=None):
    return GameSource(name, CodecRef('fixture:archive', '1.0.0'),
                      (GameAssetRule('*', 'passthrough'),), digest)


def profile(sources, **values):
    return GameProfile('fixture:game', '1.0.0', 'Synthetic game', 'Engine',
                       'Synthetic edition', sources, **values)


def package(*names):
    return GamePackage(names[0], CodecRef('fixture:package', '1.0.0'),
                       tuple(NativeFile(name) for name in names),
                       (GameAssetRule('*', 'passthrough'),))


class ProfileValidationReuseTests(unittest.TestCase):
    def assert_rejection(self, code, create):
        with self.assertRaises(GameAssetError) as caught:
            create()
        self.assertEqual(caught.exception.code, code)
        return str(caught.exception)

    def test_profile_uses_validated_source_names_without_reconstructing_files(self):
        sources = (source('loose.bin', 'a' * 64), package('main.bin', 'side.bin'))
        with patch.object(packages, 'NativeFile', side_effect=AssertionError('Repeated file construction')):
            value = profile(sources)
        self.assertEqual([row['name'] for row in profile_to_dict(value)['sources']],
                         ['loose.bin', 'main.bin'])
        self.assertEqual(profile_from_dict(profile_to_dict(value)), value)
        with self.assertRaises(FrozenInstanceError):
            sources[0].name = '../changed.bin'

    def test_public_file_projection_still_returns_fresh_independent_files(self):
        value = profile((source('loose.bin', 'b' * 64), package('main.bin', 'side.bin')))
        first, second = packages.profile_files(value), packages.profile_files(value)
        self.assertEqual(first, second)
        self.assertIsNot(first[0], second[0])
        self.assertEqual(first[0], NativeFile('loose.bin', 'b' * 64))
        self.assertIs(first[1], value.sources[1].files[0])

    def test_case_unicode_and_package_collisions_keep_exact_diagnostic(self):
        for sources in ((source('same.bin'), source('SAME.bin')),
                        (source('caf\u00e9.bin'), source('cafe\u0301.bin')),
                        (package('main.bin', 'side.bin'), source('SIDE.bin'))):
            with self.subTest(names=[item.name for item in sources]):
                self.assertEqual(self.assert_rejection('duplicate', lambda: profile(sources)),
                                 'Duplicate or case-colliding game source')

    def test_source_directory_collision_includes_package_and_normalized_names(self):
        for sources in ((source('folder'), source('folder/child.bin')),
                        (source('FOLDER'), source('folder/child.bin')),
                        (package('caf\u00e9', 'other.bin'), source('cafe\u0301/child.bin'))):
            with self.subTest(names=[item.name for item in sources]):
                self.assertEqual(self.assert_rejection('path', lambda: profile(sources)),
                                 "A game source cannot also be another source's directory")

    def test_source_shape_and_physical_count_limits_remain_eager(self):
        for values in ([], (), (object(),)):
            with self.subTest(values=values):
                self.assert_rejection('profile', lambda: profile(values))
        mixed = (source('loose.bin'), package('main.bin', 'side.bin'))
        with patch.object(contracts, 'MAX_GAME_SOURCES', 3):
            self.assertEqual(len(packages.profile_files(profile(mixed))), 3)
        with patch.object(contracts, 'MAX_GAME_SOURCES', 2):
            self.assert_rejection('limit', lambda: profile(mixed))

    def test_individual_source_construction_still_rejects_unsafe_names_and_hashes(self):
        for name in ('../escape.bin', 'CON.txt', '/absolute', 'dir//empty', 'bad\\name', 'x\n.bin'):
            for create in (lambda: source(name), lambda: NativeFile(name)):
                with self.subTest(name=name):
                    self.assert_rejection('member_name', create)
        for digest in ('x' * 64, 'A' * 64, 1, True):
            for create in (lambda: source('safe.bin', digest), lambda: NativeFile('safe.bin', digest)):
                with self.subTest(digest=digest):
                    self.assert_rejection('profile', create)

    def test_metadata_limit_and_fresh_nested_snapshot_remain_unchanged(self):
        value = profile((source('safe.bin'),), description='Unicode \u00e9 \U0001f408\ntext')
        canonical = profile_to_dict(value)
        size = len(json.dumps(canonical, ensure_ascii=False, allow_nan=False,
                              separators=(',', ':')).encode('utf-8'))
        with patch.object(contracts, 'MAX_GAME_PROFILE_BYTES', size):
            self.assertEqual(profile_to_dict(profile_from_dict(canonical)), canonical)
        with patch.object(contracts, 'MAX_GAME_PROFILE_BYTES', size - 1):
            self.assertEqual(self.assert_rejection('limit', lambda: profile_from_dict(canonical)),
                             'Game profile metadata exceeds 16 MiB')
        canonical['sources'][0]['archive']['config']['changed'] = [1, 2]
        self.assertEqual(profile_to_dict(value)['sources'][0]['archive']['config'], {})


if __name__ == '__main__':
    unittest.main()
