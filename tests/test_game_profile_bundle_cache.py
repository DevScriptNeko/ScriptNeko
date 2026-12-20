"""Repeated discovery must stay fast without trusting stale local package data."""
from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.game_assets import profile_bundle as bundles
from scriptneko.sdk import profile_to_dict
import test_game_profile_bundle as fixture


class ProfileBundleCacheTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / 'profiles.json'
        self.manifest = {'id': 'fixture_profiles', 'game_profiles_file': 'profiles.json',
                         'game_profiles': ['fixture_profiles:game'], 'min_sdk': '2.21.0'}
        self.value = {'schema_version': 1, 'profiles': [fixture.canonical()]}
        self.write()

    def write(self):
        self.path.write_text(json.dumps(self.value), encoding='utf-8')

    def read(self, **changes):
        return bundles.read_profile_bundle(self.root, self.manifest | changes)

    def test_discovery_pin_checks_current_bytes_and_manifest_and_never_activates(self):
        from hashlib import sha256
        from scriptneko.game_assets.discovery_pins import PINS
        header = json.dumps(self.manifest, sort_keys=True, separators=(',', ':')).encode()
        raw = self.path.read_bytes()
        pin = sha256(header + b'\0' + raw).hexdigest()
        with patch.dict(PINS, {self.manifest['id']: pin}), patch.object(
                bundles, '_parse_profiles', wraps=bundles._parse_profiles) as parse:
            self.assertIsNone(bundles.validate_bundled_discovery(self.root, self.manifest))
            parse.assert_not_called()
            self.assertTrue(self.read())
            self.assertEqual(parse.call_count, 1)
            with self.assertRaises(bundles.ProfileBundleError):
                bundles.validate_bundled_discovery(self.root, self.manifest | {'game_profiles': []})
            self.path.write_bytes(b'!' * len(raw))
            with self.assertRaises(bundles.ProfileBundleError):
                bundles.validate_bundled_discovery(self.root, self.manifest)
            self.path.unlink()
            with self.assertRaises(bundles.ProfileBundleError):
                bundles.validate_bundled_discovery(self.root, self.manifest)

    def test_unchanged_content_reuses_validation_but_opens_file_on_every_read(self):
        with patch.object(bundles, 'profile_from_dict', wraps=bundles.profile_from_dict) as parse:
            # Use distinct valid content so unrelated module order cannot warm it.
            self.value['profiles'][0]['description'] = 'Repeated discovery cache regression'
            self.write()
            first = self.read()
            second = self.read()
            self.assertEqual(first, second)
            self.assertEqual(parse.call_count, 1)
            self.path.unlink()
            with self.assertRaises(bundles.ProfileBundleError):
                self.read()

    def test_same_size_and_timestamp_replacement_is_revalidated(self):
        before = self.read()
        stat = self.path.stat()
        self.value['profiles'][0]['name'] = before[0].name.replace('Generated', 'Different')
        self.write()
        self.assertEqual(self.path.stat().st_size, stat.st_size)
        os.utime(self.path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.read()[0].name, 'Different game')
        self.path.write_bytes(b'!' * stat.st_size)
        os.utime(self.path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with self.assertRaises(bundles.ProfileBundleError):
            self.read()

    def test_warm_content_does_not_bypass_manifest_ownership_or_file_limits(self):
        self.read()
        for change in ({'id': 'foreign'}, {'game_profiles': ['fixture_profiles:other']},
                       {'game_profiles_file': '../profiles.json'}):
            with self.subTest(change=change), self.assertRaises(bundles.ProfileBundleError):
                self.read(**change)
        with patch.object(bundles, 'MAX_PROFILE_BUNDLE_BYTES', self.path.stat().st_size - 1):
            with self.assertRaises(bundles.ProfileBundleError) as error:
                self.read()
            self.assertEqual(error.exception.code, 'profile_bundle_limit')

    def test_cached_profiles_and_nested_configuration_cannot_be_mutated(self):
        profile = self.read()[0]
        with self.assertRaises(FrozenInstanceError):
            profile.name = 'Changed'
        with self.assertRaises(TypeError):
            profile.sources[0].archive.config['member_name'] = 'Changed'
        portable = profile_to_dict(profile)
        portable['sources'][0]['archive']['config']['member_name'] = 'Changed'
        self.assertEqual(profile_to_dict(self.read()[0]), self.value['profiles'][0])

    def test_warm_data_still_obeys_current_profile_count_limit(self):
        self.read()
        with patch.object(bundles, 'MAX_BUNDLE_PROFILES', 0):
            with self.assertRaises(bundles.ProfileBundleError):
                self.read()


if __name__ == '__main__':
    unittest.main()
