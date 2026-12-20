"""Inert recipe contracts and owned native fixtures; no installed game reads."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_luca.archive import HASH_VARIANT, LucaPakCodec
from plugins.vn_luca.plugin import setup
from plugins.vn_luca.script import VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, GameAssetRule, NativePackageContext, PluginContext, profile_from_dict, profile_to_dict
from tools.game_profile_catalogs import run
from test_rewrite_luca_descriptor import fixture
from test_rewrite_luca_script import message
from test_rewrite_luca_cz import fixture as cz_fixture
from test_rewrite_luca_descriptor_view import fixture as view_fixture

ROOT = Path(__file__).resolve().parents[1]
FOLDER = plugin_path(ROOT / 'plugins', 'profile_summer_pockets_rb')
IDENTITY = 'profile_summer_pockets_rb:steam-dialogue-fixed-1-4-2-1'
PREVIEW = 'profile_summer_pockets_rb:cz-script-preview-1-4-2-1'
SAFE_ART = 'profile_summer_pockets_rb:steam-english-safe-art-records-1-4-2-1'


class SummerDialogueProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf-8'))
        self.value = json.loads((FOLDER / 'profiles.json').read_text(encoding='utf-8'))
        self.profiles = {value['profile_id']: profile_from_dict(value) for value in self.value['profiles']}
        self.profile = self.profiles[IDENTITY]
        self.preview = self.profiles[PREVIEW]
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No requests')))

    def providers(self):
        context = PluginContext('vn_luca')
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for adapter in context.formats.values():
            formats.register(adapter)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        return context, assets, formats

    def test_inert_schema_canonical_bundle_and_budgets(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertFalse(self.manifest['enabled_by_default'])
        self.assertEqual(self.manifest['min_sdk'], '2.24.0')
        self.assertEqual(self.manifest['game_profiles'], list(self.profiles))
        self.assertEqual(self.manifest['game_profiles'][:2], [IDENTITY, PREVIEW])
        self.assertEqual(self.profiles[SAFE_ART].version, '1.8.0')
        self.assertEqual(self.manifest['version'], self.profiles[SAFE_ART].version)
        self.assertEqual(self.manifest['game_profiles_file'], 'profiles.json')
        self.assertNotIn('entrypoint', self.manifest)
        self.assertFalse(list(FOLDER.glob('*.py')))
        self.assertCountEqual([p.version for p in self.profiles.values()], [f'1.{n}.0' for n in range(9)])
        for value in self.value['profiles']:
            # The schema permits an omitted codec only on passthrough rules.
            if value['profile_id'] == SAFE_ART:
                for source in value['sources']:
                    for rule in source['rules']:
                        if rule['kind'] == 'passthrough':
                            rule.setdefault('codec', None)
            self.assertEqual(profile_to_dict(self.profiles[value['profile_id']]), value)
        self.assertEqual(read_profile_bundle(FOLDER, self.manifest), tuple(self.profiles.values()))
        schema = json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))
        for value in self.value['profiles']:
            Draft202012Validator(schema).validate(value)
        self.assertLess((FOLDER / 'profiles.json').stat().st_size, 16 * 1024**2)

    def test_fingerprint_explicit_codecs_and_literal_exclusions(self):
        self.assertEqual(self.profile.version, '1.1.0')
        self.assertEqual(len(self.profile.sources), 2)
        source = self.profile.sources[0]
        self.assertEqual(source.name, 'files/SCRIPT.PAK')
        self.assertEqual(source.sha256, '09b4feaac95fd304cc3c618c69909e455e16d4c011f87d382cc4d23812b655e5')
        self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_luca:pak', '1.1.0'))
        self.assertEqual(dict(source.archive.config), {'variant': HASH_VARIANT, 'name_encoding': 'utf-8'})
        self.assertEqual(len(source.rules), 7)
        selected, *passthrough = source.rules
        self.assertEqual((selected.pattern, selected.kind), ('*', 'dialogue'))
        self.assertEqual((selected.codec.codec_id, selected.codec.version), ('vn_luca:script', '1.0.0'))
        self.assertEqual(dict(selected.codec.config), {'variant': VARIANT, 'language': 'en'})
        self.assertEqual(len(selected.excludes), 6)
        self.assertEqual(set(selected.excludes), {rule.pattern for rule in passthrough})
        self.assertTrue(all(rule.kind == 'passthrough' and rule.codec is None for rule in passthrough))
        self.assertTrue(all(not any(token in name for token in '*?[') for name in selected.excludes))
        self.assertIsNone(self.profile.vndb_id)
        movcg = self.profile.sources[1]
        self.assertEqual(movcg.name, 'files/image/MOVCG.PAK')
        self.assertEqual(movcg.sha256, '3903ccb89832420396b9f555e1169f281d230001dde37c3d8cacb3e42c3725d6')
        self.assertEqual((movcg.archive.codec_id, movcg.archive.version), ('vn_luca:pak', '1.1.0'))
        self.assertEqual(dict(movcg.archive.config), dict(source.archive.config))
        self.assertEqual(len(movcg.rules), 1)
        image = movcg.rules[0]
        self.assertEqual((image.pattern, image.kind, image.codec.codec_id, image.codec.version), ('*', 'image', 'vn_luca:cz', '1.0.0'))
        self.assertEqual(dict(image.codec.config), {'variant': 'cz0-summer-rb-v1'})

    def test_catalog_scope_release_and_identity_parity(self):
        catalog = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})
        self.assertEqual(set(catalog), set(self.profiles))
        for identity, profile in self.profiles.items():
            header = catalog[identity]
            self.assertEqual({field: header[field] for field in HEADER_FIELDS}, {field: getattr(profile, field) for field in HEADER_FIELDS})
            self.assertEqual((header['platform'], header['distribution']), ('windows', 'unknown'))
            self.assertNotIn('vndb_id', header)
        for wording in ('421', '97,252', '501', '96,751', 'encoded byte', 'Six', 'speaker', 'graphics', 'runtime'):
            self.assertIn(wording, self.profile.description)
        self.assertEqual(run(ROOT / 'plugins', only=['profile_summer_pockets_rb']),
                         {'plugins': 1, 'profiles': len(self.profiles), 'errors': []})

    def test_discovery_and_data_registration_do_not_load_code_or_enable_package(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch('importlib.util.spec_from_file_location', side_effect=AssertionError('No plugin code imports')):
                manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary), config_getter=lambda: {})
                self.addCleanup(manager.shutdown)
                self.assertFalse(manager.enabled('profile_summer_pockets_rb'))
                context = manager.load('profile_summer_pockets_rb')
                self.assertEqual(set(context.game_profiles), set(self.profiles))
                for identity, profile in self.profiles.items():
                    self.assertEqual(profile_to_dict(context.game_profiles[identity]), profile_to_dict(profile))
                self.assertFalse(context.formats)
                self.assertFalse(context.archive_codecs)
                self.assertFalse(context.image_codecs)
                self.assertIsNone(context.host)
                self.assertIsNone(context.data_dir)
                self.assertFalse(manager.enabled('profile_summer_pockets_rb'))

    def synthetic_profile(self, dialogue_count=421):
        # All names and every payload here are owned synthetic data. Unknown
        # payloads intentionally cannot be parsed as SCRIPT bytecode.
        excluded = tuple(f'owned-unknown-{number}' for number in range(6))
        files = [(f'owned-script-{number:03d}', message()) for number in range(dialogue_count)]
        files += [(name, b'\xff\x00owned opaque\x81' + bytes([number])) for number, name in enumerate(excluded)]
        raw = fixture(files)
        native = self.profile.sources[0]
        rules = (replace(native.rules[0], excludes=excluded),) + tuple(GameAssetRule(name, 'passthrough') for name in excluded)
        source = replace(native, name='owned.pak', sha256=sha256(raw).hexdigest(), rules=rules)
        return replace(self.profile, sources=(source,)), raw, files

    def test_owned_421_plus_six_binding_and_small_host_noop_changed_passthrough(self):
        profile, raw, files = self.synthetic_profile()
        _providers, assets, formats = self.providers()
        context = NativePackageContext('en', 'pl')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inspection = inspect_sources({'owned.pak': BytesIO(raw)}, profile, assets, context=context, import_kinds=['dialogue'])
            public = inspection.public()
            self.assertEqual((public['dialogue'], public['passthrough']), (421, 6))
            # The real-size synthetic index tests all 427 bindings above.
            # A small independent fixture proves full workspace extraction and
            # changed archive copying without quadratic per-member test work.
            profile, raw, files = self.synthetic_profile(3)
            workspace = create_workspace({'owned.pak': BytesIO(raw)}, profile, root / 'workspace', assets, formats,
                                         context=context, import_kinds=['dialogue'], reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 3)
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.pak').read_bytes(), raw)
            selected = workspace.manifest['assets'][0]
            adapter = formats.get('vn_luca:script')
            config = dict(profile.sources[0].rules[0].codec.config)
            document = adapter.parse(files[0][1], config)
            replacement = adapter.render(document, {document.units[0].key: 'Nowe!'}, config)
            edited = export_workspace(workspace.root, root / 'edited', assets, formats,
                                      document_replacements={selected['document_path']: replacement}, reserve_bytes=0)
            codec = LucaPakCodec()
            with (edited.root / 'owned.pak').open('rb') as source:
                index = codec.inspect(source, profile.sources[0].archive.config)
                self.assertEqual(len(index.members), 9)
                for ordinal, (member, (name, original)) in enumerate(zip(index.members, files)):
                    sink = BytesIO()
                    codec.read_member(source, index, member.key, sink, profile.sources[0].archive.config)
                    self.assertEqual(member.name, name)
                    self.assertEqual(sink.getvalue(), replacement if ordinal == 0 else original)

    def test_real_source_fingerprint_denies_foreign_owned_bytes_before_inspection(self):
        _providers, assets, _formats = self.providers()
        raw = fixture([('owned', message())])
        codec = assets.get_archive_codec('vn_luca:pak', '1.1.0')
        with patch.object(codec, 'inspect', side_effect=AssertionError('Foreign fingerprint reached archive inspection')):
            with self.assertRaises(GameAssetError) as caught:
                inspect_sources({self.profile.sources[0].name: BytesIO(raw)}, self.profile, assets,
                                context=NativePackageContext('en', 'pl'), import_kinds=['dialogue'],
                                selected_sources=[self.profile.sources[0].name])
        self.assertEqual(caught.exception.code, 'source_fingerprint')

    def test_preview_has_eleven_fingerprinted_sources_with_pinned_explicit_variants(self):
        self.assertEqual(self.preview.version, '1.0.0')
        self.assertEqual(len(self.preview.sources), 11)
        self.assertIsNone(self.preview.vndb_id)
        kinds, variants, image_sources = [], set(), 0
        for source in self.preview.sources:
            self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
            self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_luca:pak-descriptor-view', '1.0.0'))
            self.assertEqual(dict(source.archive.config), {'variant': 'luca-pak-descriptor-view-v1', 'name_encoding': 'utf-8'})
            self.assertLessEqual(len(source.rules), 256)
            self.assertLessEqual(sum(len(rule.excludes) for rule in source.rules), 256)
            self.assertEqual(source.rules[0].pattern, '*')
            explicit = {rule.pattern for rule in source.rules[1:]}
            self.assertEqual(explicit, set(source.rules[0].excludes))
            self.assertTrue(all(not any(token in name for token in '*?[') for name in explicit))
            for rule in source.rules:
                kinds.append(rule.kind)
                if rule.kind == 'image':
                    self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_luca:cz', '1.0.0'))
                    variants.add(rule.codec.config['variant'])
            image_sources += source.rules[0].kind == 'image'
        self.assertEqual(image_sources, 10)
        self.assertEqual(kinds.count('passthrough'), 9)
        self.assertEqual(variants, {'cz0-summer-rb-v1', 'cz1-v1', 'cz1-indexed8-tag248-v1', 'cz3-v1', 'cz4-v1'})
        for word in ('10,847', '421', '97,252', '501', 'disabled', 'Three', 'six', 'runtime'):
            self.assertIn(word, self.preview.description)

    def test_preview_preflight_and_owned_workspace_refuse_export_before_output(self):
        _providers, assets, formats = self.providers()
        self.assertEqual(profile_capabilities(self.profile, assets, formats), {'read': True, 'write': True, 'reason': None})
        self.assertEqual(profile_capabilities(self.preview, assets, formats), {'read': True, 'write': False, 'reason': 'read_only'})
        image, _rgba = cz_fixture(kind=0, width=2, height=2, header_length=64)
        files = [('owned-script', message()), ('owned-image', image), ('owned-opaque', b'\xffowned opaque\x00')]
        raw = view_fixture(files, descriptors=((3, 1), (11, 8), (1, 2)), flags=7)
        script = self.preview.sources[0]
        image_ref = self.profile.sources[1].rules[0].codec
        rules = (GameAssetRule('owned-script', 'dialogue', script.rules[0].codec),
                 GameAssetRule('owned-image', 'image', image_ref), GameAssetRule('*', 'passthrough'))
        source = replace(script, name='owned-preview.pak', sha256=sha256(raw).hexdigest(), rules=rules)
        profile = replace(self.preview, sources=(source,))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = create_workspace({'owned-preview.pak': BytesIO(raw)}, profile, root / 'workspace', assets, formats,
                                         context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 2)
            self.assertFalse(workspace.manifest['native_export_supported'])
            destination = root / 'refused-export'
            with self.assertRaises(GameAssetError) as caught:
                export_workspace(workspace.root, destination, assets, formats, reserve_bytes=0)
            self.assertEqual(caught.exception.code, 'read_only')
            self.assertFalse(destination.exists())


if __name__ == '__main__':
    unittest.main()
