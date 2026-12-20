# SPDX-License-Identifier: GPL-3.0-only
"""Exact data-profile admission and two explicit BMP exceptions; no game reads."""
from fnmatch import fnmatchcase
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_ponscripter.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = plugin_path(ROOT / 'plugins', 'profile_umineko_answers_localization')


class AnswerArcsProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((PACKAGE / 'plugin.json').read_text(encoding='utf-8'))
        profiles = {p.profile_id: p for p in read_profile_bundle(PACKAGE, self.manifest)}
        self.assertEqual(set(profiles), set(self.manifest['game_profiles']))
        self.profile = profiles['profile_umineko_answers_localization:windows-en-dialogue-graphics-v1']
        context = PluginContext('vn_ponscripter')
        setup(context)
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        for value in context.archive_codecs.values():
            self.assets.register_archive_codec(value)
        for value in context.image_codecs.values():
            self.assets.register_image_codec(value)
        for value in context.formats.values():
            self.formats.register(value)

    def test_inert_gpl_profile_pins_current_registered_codecs_and_catalog(self):
        validate_manifest(self.manifest)
        self.assertEqual({p.name for p in PACKAGE.iterdir()},
                         {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertEqual((PACKAGE / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        self.assertIs(self.manifest['enabled_by_default'], False)
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertNotIn('entrypoint', self.manifest)
        self.assertEqual([s.name for s in self.profile.sources], ['0.utf', 'arc.nsa', 'arc1.nsa', 'arc2.nsa', 'arc3.nsa'])
        self.assertEqual(profile_capabilities(self.profile, self.assets, self.formats),
                         {'read': True, 'write': True, 'reason': None})
        catalog = read_profile_catalog({'path': PACKAGE, 'manifest': self.manifest})[self.profile.profile_id]
        self.assertEqual({k: catalog[k] for k in HEADER_FIELDS}, {k: getattr(self.profile, k) for k in HEADER_FIELDS})
        self.assertEqual((catalog['platform'], catalog['distribution']), ('windows', 'steam'))
        for source in self.profile.sources:
            self.assertRegex(source.sha256, r'^[a-f0-9]{64}$')
            self.assertEqual(source.archive.version, '1.0.0')
        self.assertEqual(dict(self.profile.sources[0].rules[0].codec.config), {
            'variant': 'umineko-wh-en-literal-hash-v1', 'encoding': 'utf-8', 'source_language': 'en'})

    def test_only_two_exact_members_select_counted_tail_variant(self):
        source = self.profile.sources[1]

        def rule_for(name):
            return next(r for r in source.rules if fnmatchcase(name, r.pattern))

        exceptions = {'bmp/ber_sys/hinto_mode/back.bmp', 'bmp/ber_sys/input_mode/cha_btn_back.bmp'}
        selected = [r for r in source.rules if r.codec and r.codec.codec_id == 'vn_ponscripter:bmp-counted-tail2']
        self.assertEqual({r.pattern for r in selected}, exceptions)
        for name in exceptions:
            rule = rule_for(name)
            self.assertEqual(rule.kind, 'image')
            self.assertEqual(dict(rule.codec.config), {'variant': 'bmp-birgb24-counted-tail2-v1'})
        ordinary = rule_for('bmp/owned-unlisted.bmp')
        self.assertEqual((ordinary.codec.codec_id, dict(ordinary.codec.config)), ('vn_ponscripter:raster', {'format': 'bmp'}))
        self.assertEqual(rule_for('owned-unselected.bin').kind, 'passthrough')
        last = self.profile.sources[-1]
        for name in ('en/bmp/ber_sys/p_mode/p/_ds_store', 'en/bmp/ber_sys/p_mode/shou/p_txt/_ds_store'):
            self.assertEqual(next(r for r in last.rules if fnmatchcase(name, r.pattern)).kind, 'passthrough')

    def test_foreign_edition_rejected_before_decoding_or_publishing(self):
        streams = {s.name: BytesIO(b'Owned foreign edition, not a game fixture') for s in self.profile.sources}
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-wh-profile-') as temporary:
            target = Path(temporary) / 'workspace'
            with self.assertRaises(GameAssetError) as caught:
                create_workspace(streams, self.profile, target, self.assets, self.formats,
                                 context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            self.assertEqual(caught.exception.code, 'source_fingerprint')
            self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
