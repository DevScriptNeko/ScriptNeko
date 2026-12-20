# SPDX-License-Identifier: GPL-3.0-only
"""Canonical disabled metadata and generated wrong-source refusal only."""
from io import BytesIO
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_zachtronics_text.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, profile_to_dict

ROOT = Path(__file__).resolve().parents[1]
FOLDER = plugin_path(ROOT / 'plugins', 'profile_eliza_dialogues')
SOURCE_SHA = '88bfb2cfff01359f5cdfa9a5b5be734beebef33b7b95d685c40f0991a02164d8'


def current():
    manifest = json.loads((FOLDER / 'plugin.json').read_bytes())
    return manifest, read_profile_bundle(FOLDER, manifest)[0]


def providers():
    context = PluginContext('vn_zachtronics_text')
    setup(context)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for codec in context.archive_codecs.values():
        assets.register_archive_codec(codec)
    for adapter in context.formats.values():
        formats.register(adapter)
    return assets, formats


class ElizaProfile(unittest.TestCase):
    def test_disabled_data_only_canonical_schema_catalog_and_vndb(self):
        manifest, profile = current()
        validate_manifest(manifest)
        self.assertEqual({p.name for p in FOLDER.iterdir()},
            {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertEqual((FOLDER / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        self.assertEqual((manifest['api_version'], manifest['min_sdk']), (2, '2.23.0'))
        self.assertIs(manifest['enabled_by_default'], False)
        self.assertEqual(manifest['capabilities'], ['game_profiles'])
        self.assertNotIn('entrypoint', manifest)
        self.assertNotIn('dependencies', manifest)
        raw = json.loads((FOLDER / 'profiles.json').read_bytes())['profiles'][0]
        self.assertEqual(raw, profile_to_dict(profile))
        Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_bytes())).validate(raw)
        catalog = read_profile_catalog({'path': FOLDER, 'manifest': manifest})[profile.profile_id]
        self.assertEqual({key: catalog[key] for key in HEADER_FIELDS},
            {key: getattr(profile, key) for key in HEADER_FIELDS})
        self.assertEqual((catalog['platform'], catalog['distribution'], catalog['vndb_id']),
            ('windows', 'steam', 'v26262'))
        self.assertEqual(profile.vndb_id, 'v26262')

    def test_exact_script_only_rule_and_real_public_provider_configuration(self):
        _manifest, profile = current()
        assets, formats = providers()
        self.assertEqual(profile_capabilities(profile, assets, formats), {'read': True, 'write': True, 'reason': None})
        self.assertEqual(len(profile.sources), 1)
        source = profile.sources[0]
        self.assertEqual((source.name, source.sha256), ('Content/script.csv', SOURCE_SHA))
        self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_zachtronics_text:loose', '1.0.0'))
        self.assertEqual(dict(source.archive.config), {'member_name': 'script.csv'})
        self.assertEqual(len(source.rules), 1)
        rule = source.rules[0]
        self.assertEqual((rule.pattern, rule.kind, rule.excludes), ('script.csv', 'dialogue', ()))
        self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_zachtronics_text:role-column-literals', '1.0.0'))
        config = dict(rule.codec.config)
        self.assertEqual((config['field_count'], config['role_column'], config['text_column']), (12, 0, 2))
        self.assertEqual(len(config['roles']), 17)
        self.assertEqual(config['neutral_roles'], ('', 'Choice'))

    def test_generated_wrong_edition_refuses_before_decoding_or_workspace_creation(self):
        _manifest, profile = current()
        assets, _formats = providers()
        with self.assertRaises(GameAssetError) as raised:
            inspect_sources({'Content/script.csv': BytesIO(b'Owned wrong edition')}, profile, assets,
                context=NativePackageContext('en', 'pl'))
        self.assertEqual(raised.exception.code, 'source_fingerprint')


if __name__ == '__main__':
    unittest.main()
