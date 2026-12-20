# SPDX-License-Identifier: GPL-3.0-only
"""Installed exact-edition profiles and pure provider preflight; no game resources."""
from fnmatch import fnmatchcase
from hashlib import sha256
import importlib
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from scriptneko.sdk import PluginContext, NativePackageContext, GameAssetError, profile_to_dict
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.catalog import read_profile_catalog, HEADER_FIELDS
from scriptneko.game_assets.workspace import profile_capabilities, inspect_sources
from scriptneko.formats import FormatRegistry

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = json.loads(r"""{
  "profile_ciconia_phase1_localization": {
    "recipe": "four-source-native-v1",
    "version": "1.0.0",
    "sources": {
      "arc.nsa": {
        "archive": "vn_ponscripter:nsa-stored-ordinal",
        "rules_sha256": "8fae4e40aa5fe37e5c91889ab9c08011a2ee29a8522cb7030a9eced21145cda8",
        "sha256": "cdca8c8ca011853d9553d454e0a85e00e93f0616b32372e707a41ac014a597f2"
      },
      "arc1.nsa": {
        "archive": "vn_ponscripter:nsa-stored-ordinal",
        "rules_sha256": "b9488318a12fce8b2258b3be7c68a50cc711c8049ddbb1078833f29e8c45c7a6",
        "sha256": "6e4934cd3a58d0c01fe9b671cf81602f373534e1c20744efa7988c494f007d83"
      },
      "arc2.nsa": {
        "archive": "vn_ponscripter:nsa-stored-ordinal",
        "rules_sha256": "c1a14e7cbc19b74edbb4e4a7049033725cc13a74f53f4a79002fb308e7bfeb78",
        "sha256": "cf045333c59ed47634c8a279cf08d02f04fc95e21aa28f5cf62aa84e7495d3fc"
      },
      "pscript.dat": {
        "archive": "vn_ponscripter:loose",
        "rules_sha256": "a78619294d22d8a3720f5811d4ed84d73e0ff6f48974f98604ac9be50be4db7f",
        "sha256": "87a3dbdd5644aacf995c27d494181a8334980f726b6ce3e8ad6b3ee62971b0d6"
      }
    },
    "vndb_id": "v24770"
  },
  "profile_steins_gate_darling_localization": {
    "recipe": "sc3-png-sha-650b5fd31afb",
    "version": "1.1.0",
    "sources": {
      "USRDIR/bg.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "b1630f85c480ffd27b025c5edb738e894e4dc1b2f8e92d9a389a6346c79dc97b",
        "sha256": "3a3acdf43edadd54fa4f7c23cba56a45b53a674b336b06801021867360763025"
      },
      "USRDIR/chara.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "c89c4bc2b96e72169f49ac246b386be217d2fb68dca07df312b36bfb04b2079d",
        "sha256": "48bdf81d97d40293fb0c51075354a4e3197c91132db9a8a808363b5d0d1eaba9"
      },
      "USRDIR/manual.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "b1630f85c480ffd27b025c5edb738e894e4dc1b2f8e92d9a389a6346c79dc97b",
        "sha256": "4a4b3df814248b45de61678224d30278f3df240765481ae7a9a0b060a1c48533"
      },
      "USRDIR/mask.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "c89c4bc2b96e72169f49ac246b386be217d2fb68dca07df312b36bfb04b2079d",
        "sha256": "4cbe5882a5ec9db4d09eb62df9da5048eed1e43c273bfa95ece0b651c11e572a"
      },
      "USRDIR/script.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "eb61bb752389f9a14301820f9f24c3d5481d212218df61c50d7c98a72254e541",
        "sha256": "650b5fd31afbb00a84555ded7d2a2052faf3549b1e31a13561f7176e2013b281"
      },
      "USRDIR/system.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "c2a48e82db5dd3197478baa9c9979770c0c05e7078122d590fa5b94a86e4975a",
        "sha256": "e6258d70d2cb91ba0fb810de474c02f0c799177107df3ca255bfd0cf272eb51f"
      }
    },
    "vndb_id": "v6618"
  },
  "profile_steins_gate_linear_localization": {
    "recipe": "sc3-png-sha-6f373b951519",
    "version": "1.1.0",
    "sources": {
      "USRDIR/bg.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "b1630f85c480ffd27b025c5edb738e894e4dc1b2f8e92d9a389a6346c79dc97b",
        "sha256": "4ab27e2d874a7807145f0ce23fd83a4631cbccf335cfc0e27ff52346da343e47"
      },
      "USRDIR/chara.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "c89c4bc2b96e72169f49ac246b386be217d2fb68dca07df312b36bfb04b2079d",
        "sha256": "ad0022b0ccebfb0e0dd1e1be6d40e5fce970bf684602cd84a01ce9b11c73bb7b"
      },
      "USRDIR/manual.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "b1630f85c480ffd27b025c5edb738e894e4dc1b2f8e92d9a389a6346c79dc97b",
        "sha256": "d4f44902d35b45b5cf85349029351ade0be8f1039d7290cda4633b6f81adc844"
      },
      "USRDIR/mask.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "c89c4bc2b96e72169f49ac246b386be217d2fb68dca07df312b36bfb04b2079d",
        "sha256": "4cbe5882a5ec9db4d09eb62df9da5048eed1e43c273bfa95ece0b651c11e572a"
      },
      "USRDIR/script.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "f603dad60198daf259bd39bf5b4c4adf93e0d143eeceb62dc268bd5d569d5e54",
        "sha256": "6f373b95151909944e1c02133139543eb08b235a6c377add5e054d2182424435"
      },
      "USRDIR/system.mpk": {
        "archive": "vn_mages_container:mpk",
        "rules_sha256": "cde2c8279a9e91e3277c529b55f3ad507a579c354f11a2e7f80fd5a46a37d709",
        "sha256": "3679c5aca1689cbdd8c33f55c0f548e847a74389df4e3fe55c3a97e19baddb22"
      }
    },
    "vndb_id": "v11660"
  }
}""")
PROVIDERS = ('vn_mages_container', 'vn_mages_sc3', 'vn_ponscripter', 'vn_unity_container')


def contexts():
    assets, formats, result = GameAssetRegistry(), FormatRegistry(), {}
    for name in PROVIDERS:
        module = importlib.import_module('plugins.' + name + '.plugin')
        context = PluginContext(name)
        module.setup(context)
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for codec in context.package_codecs.values():
            assets.register_package_codec(codec)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        for adapter in context.formats.values():
            formats.register(adapter)
        result[name] = context
    return assets, formats, result


def profiles():
    result = {}
    for name in EXPECTED:
        folder = plugin_path(ROOT / 'plugins', name)
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        bundle = read_profile_bundle(folder, manifest)
        # These fingerprints pin specific historical recipes, even as the
        # bundle acquires additional revisions for the same installation.
        expected = EXPECTED[name]
        identity = name + ':' + expected['recipe']
        profile, = (item for item in bundle
                    if item.profile_id == identity and item.version == expected['version'])
        result[name] = (folder, manifest, profile)
    return result


class CombinedProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets, cls.formats, cls.contexts = contexts()
        cls.profiles = profiles()

    def test_public_SDK_exports_and_declared_provider_contexts(self):
        import scriptneko.sdk as sdk
        from scriptneko.game_assets import bc3
        self.assertGreaterEqual(tuple(map(int, sdk.SDK_VERSION.split('.'))), (2, 22, 0))
        self.assertEqual((sdk.API_VERSION, sdk.GAME_ASSET_API_VERSION, sdk.PACKAGE_CODEC_API_VERSION), (2, 1, 2))
        for name in ('decode_bc3_rgba', 'encode_bc3_palette_indices'):
            self.assertIn(name, sdk.__all__)
            self.assertIs(getattr(sdk, name), getattr(bc3, name))
        for name, context in self.contexts.items():
            manifest = json.loads((plugin_path(ROOT / 'plugins', name) / 'plugin.json').read_text())
            validate_manifest(manifest)
            self.assertFalse(manifest['enabled_by_default'])
            for field in ('archive_codecs', 'package_codecs', 'image_codecs', 'formats'):
                self.assertEqual(set(manifest.get(field, [])), set(getattr(context, field)))

    def test_inert_schema_catalog_exact_source_and_rule_fingerprints(self):
        for name, (folder, manifest, profile) in self.profiles.items():
            with self.subTest(profile=name):
                self.assertEqual({p.name for p in folder.iterdir()}, {'LICENSE','README.md','plugin.json','profiles.json','profile-catalog.json'})
                self.assertFalse(manifest['enabled_by_default'])
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertNotIn('entrypoint', manifest)
                self.assertNotIn('dependencies', manifest)
                self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
                self.assertEqual(profile.vndb_id, EXPECTED[name]['vndb_id'])
                self.assertEqual(profile_capabilities(profile, self.assets, self.formats), {'read':True,'write':True,'reason':None})
                catalog = read_profile_catalog({'path':folder, 'manifest':manifest})[profile.profile_id]
                self.assertEqual(catalog['platform'], 'unknown')
                self.assertEqual(catalog['distribution'], 'unknown')
                self.assertEqual({key:catalog[key] for key in HEADER_FIELDS}, {key:getattr(profile,key) for key in HEADER_FIELDS})
                data = profile_to_dict(profile)
                # Canonical snapshots explicitly include codec=None on passthrough;
                # the data descriptor can omit that optional field. Compare identical semantics.
                def rules(source):
                    return [{key:value for key,value in rule.items() if not (key == 'codec' and value is None and rule['kind'] == 'passthrough')}
                            for rule in source['rules']]
                observed = {source['name']:{'sha256':source['sha256'],'archive':source['archive']['codec_id'],
                    'rules_sha256':sha256(json.dumps(rules(source),sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()} for source in data['sources']}
                self.assertEqual(observed, EXPECTED[name]['sources'])

    def test_MAGES_DDS_literal_scope_and_SC3_policies_are_distinct(self):
        for name, expected_count in [('profile_steins_gate_linear_localization',40),('profile_steins_gate_darling_localization',31)]:
            folder, manifest, profile = self.profiles[name]
            self.assertEqual(manifest['min_sdk'], '2.22.0')
            self.assertEqual(len(profile.sources), 6)
            system = next(source for source in profile.sources if source.name == 'USRDIR/system.mpk')
            self.assertEqual(len(system.rules), expected_count)
            self.assertEqual(len({rule.pattern for rule in system.rules}), expected_count)
            for rule in system.rules:
                self.assertEqual(rule.kind, 'image')
                self.assertTrue(rule.pattern.endswith('.DDS'))
                self.assertFalse(any(char in rule.pattern for char in '*?['))
                self.assertEqual(rule.codec.codec_id, 'vn_mages_container:dds-bc3-palette')
                self.assertEqual(dict(rule.codec.config), {'variant':'dds-legacy-dxt5-2d-single-mip-palette-indices-v1'})
            self.assertFalse(any(fnmatchcase('WAVTABLE.DAT', rule.pattern) for rule in system.rules))
            script = next(source for source in profile.sources if source.name == 'USRDIR/script.mpk')
            for rule in script.rules:
                self.assertEqual(rule.codec.codec_id, 'vn_mages_sc3:sc3')
                self.assertEqual(rule.codec.config['duplicate_policy'], 'last-code-v1')
                self.assertEqual(rule.codec.config['pua_policy'], 'opaque-native-code-v1')
            notice = (folder / 'README.md').read_text()
            self.assertIn('MIT License (MIT)', notice)
            self.assertIn('Committee of Zero', notice)
            self.assertIn('Nonrepresentable', notice)

    def test_Ciconia_zero_images_passthrough_and_fixed_English_branch(self):
        _folder, _manifest, profile = self.profiles['profile_ciconia_phase1_localization']
        self.assertEqual(len(profile.sources), 4)
        opaque = [(source,rule) for source in profile.sources for rule in source.rules if rule.kind == 'passthrough']
        self.assertEqual(len(opaque), 9)
        for source, rule in opaque:
            selected = [other for other in source.rules if other.kind == 'image' and fnmatchcase(rule.pattern,other.pattern)
                        and not any(fnmatchcase(rule.pattern,pattern) for pattern in other.excludes)]
            self.assertEqual(selected, [])
        script = next(source for source in profile.sources if source.name == 'pscript.dat')
        self.assertEqual(len(script.rules), 1)
        self.assertEqual(script.rules[0].codec.codec_id, 'vn_ponscripter:ciconia-wh-en-xor84')
        self.assertEqual(dict(script.rules[0].codec.config), {'variant':'ciconia-wh-en-xor84-literal-hash-v1'})
        self.assertIn('English', profile.description)

    def test_foreign_source_hash_is_refused_before_any_container_inspection(self):
        for name, (_folder, _manifest, profile) in self.profiles.items():
            source = profile.sources[0]
            with self.subTest(profile=name), patch.object(self.assets,'inspect',side_effect=AssertionError('No foreign container parse')):
                with self.assertRaises(GameAssetError) as caught:
                    inspect_sources({source.name:BytesIO(b'Owned foreign resource edition')},profile,self.assets,
                        context=NativePackageContext('en','pl'),selected_sources=[source.name],import_kinds=['image'])
                self.assertEqual(caught.exception.code,'source_fingerprint')
