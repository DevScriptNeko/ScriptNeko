"""Frozen metadata admission and owned RPYC/raster integration; no game reads."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from jsonschema import Draft202012Validator

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.resource_katawa_ui.plugin import setup as setup_katawa_ui
from plugins.vn_renpy_container.data_vm import encode_index
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, encode_rgba_png, profile_from_dict, profile_to_dict
from tools.game_profile_catalogs import run
from test_rewrite_rpyc import fixture, say, text

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ('profile_ddlc_localization', 'profile_katawa_shoujo_localization')
RPC2 = 'rpyc-6.99.12.4.2187-unlocked-literals-v1'
LEGACY = 'rpyc-6.16.5.525-unlocked-literals-v1'
RPA_CONFIG = {'variant': 'rpa-3.0-python2-single-segment-v1'}

# Independently compared with frozen projection/binding and image qualification
# components. Only admission metadata is hashed: names, SHA, codec/config/rules.
# Descriptions, catalogs and private artifacts are not part of this oracle.
FROZEN_DIALOGUE = {
    'rpyc-and-graphics-build-2691100': 'a6b2808fe4fd0e2691ffc8c4076657ea5b1d89cb7fb0ef25d7def61c08fcea65',
    'english-loose-and-graphics-build-22296932': '32ce31deaa33c1170cff6502a631e046e691aca4d468771f942f5a069d9dada4',
    'rpyc-loose-es-build-22296932': '5e844086e5901268abbcb80ff836b9e0e487e1423ee2286cc4ef56e55b5582d1',
    'rpyc-loose-fr-build-22296932': '9f791babcc52fc2a20119042fb64e9eacf38416d773014ae1679796ddd7af69a',
    'rpyc-loose-jp-build-22296932': 'd7f99e98628d4693513cd618f02689967e6a0762d4c5ad741dff642816b66e8d',
    'rpyc-packed-1-build-22296932': '371cefdf932411f555916106030b2c3ea9405d98e338042d0b012bbfe74d63ee',
    'rpyc-packed-2-build-22296932': 'c22b1aa120573b9b06b89969681bcfcc01c0bbe2728d4b0f409a49c039a4049b',
    'rpyc-packed-3-build-22296932': 'de8935075ab069fb0c32a5c15110bb93dd9c202d8d97baffe3ae3508963a9ace',
    'rpyc-packed-4-build-22296932': '7c02d8b008293086d9bf1fef252af3d11b5fdfc674a5d5834316b4db6a549c2a',
    'rpyc-packed-5-build-22296932': '10ed1b133cf9eaf5dd42bb6ae13386e669848676bda8ebf7c4f72db258274db8',
    'rpyc-packed-7-build-22296932': '6fff6266f3eec65ae3316443220b63db54b8b52e95551099516cf5ab8422bf90',
    'rpyc-packed-8-build-22296932': '30adb1b8000820330e5fc213aef38ca982855b8c16dbc67a4ed31f5a052f9031',
}
FROZEN_IMAGES = {
    PACKAGES[0]: 'a36121d85b4af4b64c8ea21e19ea593cb3f008e02fb80b2134c081ec58f982ea',
    PACKAGES[1]: '61138f84d62b5ac75a8ad5b4bab3801753e136c3efd2dc1b42307c347f0ea16c',
}
# These successors share the original English scripts. They are not three
# additional, disjoint source languages in the frozen 1.0 admission set.
ENGLISH_SUCCESSORS = {
    'english-authored-characters-and-graphics-build-22296932': '1.1.0',
    'english-authored-characters-native-raster-build-22296932': '1.2.0',
    'en-roles-native-raster-ui-build-22296932': '1.3.0',
}


def projection(profile, kind):
    result = []
    for source in profile_to_dict(profile)['sources']:
        rules = [rule for rule in source['rules'] if rule['kind'] == kind]
        if rules:
            result.append({**source, 'rules': rules})
    return sorted(result, key=lambda source: source['name'])


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()


def owned_archive(files):
    body, entries = bytearray(), []
    for name, payload in files:
        entries.append((name, 34 + len(body), len(payload)))
        body += payload
    index_at = 34 + len(body)
    return (f'RPA-3.0 {index_at:016x} 00000000\n'.encode('ascii') + body
            + zlib.compress(encode_index(entries, 0, protocol=2)))


class RenpyLocalizationProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifests, self.bundles, self.profiles = {}, {}, {}
        for package in PACKAGES:
            folder = plugin_path(ROOT / 'plugins', package)
            self.manifests[package] = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
            self.bundles[package] = json.loads((folder / 'profiles.json').read_text(encoding='utf-8'))
            self.profiles[package] = tuple(profile_from_dict(value) for value in self.bundles[package]['profiles'])
        self.originals = {
            package: tuple(p for p in profiles if p.profile_id.split(':', 1)[1] not in ENGLISH_SUCCESSORS)
            for package, profiles in self.profiles.items()
        }
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No requests')))

    def providers(self):
        context = PluginContext('vn_renpy_container')
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        for adapter in context.formats.values():
            formats.register(adapter)
        ui = PluginContext('resource_katawa_ui')
        setup_katawa_ui(ui)
        for adapter in ui.formats.values():
            formats.register(adapter)
        return assets, formats

    def test_inert_schema_canonical_bundles_with_no_code_or_assets(self):
        validator = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8')))
        self.assertEqual([len(self.originals[package]) for package in PACKAGES], [1, 11])
        self.assertEqual([len(self.profiles[package]) for package in PACKAGES], [1, 11 + len(ENGLISH_SUCCESSORS)])
        for package in PACKAGES:
            with self.subTest(package=package):
                folder, manifest = plugin_path(ROOT / 'plugins', package), self.manifests[package]
                validate_manifest(manifest)
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertEqual(manifest['min_sdk'], '2.20.0')
                self.assertIs(manifest['enabled_by_default'], False)
                self.assertEqual(manifest['game_profiles_file'], 'profiles.json')
                self.assertNotIn('entrypoint', manifest)
                self.assertEqual({path.name for path in folder.iterdir()},
                                 {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
                self.assertTrue(all(path.is_file() and not path.is_symlink() for path in folder.iterdir()))
                self.assertEqual(manifest['game_profiles'], [profile.profile_id for profile in self.profiles[package]])
                self.assertEqual(read_profile_bundle(folder, manifest), self.profiles[package])
                for profile, value in zip(self.profiles[package], self.bundles[package]['profiles']):
                    validator.validate(value)
                    self.assertEqual(profile_to_dict(profile), value)

    def test_all_admission_projections_match_independently_frozen_components(self):
        actual = set()
        for package, profiles in self.originals.items():
            for profile in profiles:
                suffix = profile.profile_id.split(':', 1)[1]
                actual.add(suffix)
                with self.subTest(selection=suffix):
                    self.assertEqual(fingerprint(projection(profile, 'dialogue')), FROZEN_DIALOGUE[suffix])
                    self.assertEqual(fingerprint(projection(profile, 'image')), FROZEN_IMAGES[package])
                    self.assertEqual(len(profile.sources), len({source.name for source in profile.sources}))
        self.assertEqual(actual, set(FROZEN_DIALOGUE))

    def test_english_successors_reuse_original_scripts_and_pin_their_own_codecs(self):
        assets, formats = self.providers()
        recipes = {p.profile_id.split(':', 1)[1]: p for p in self.profiles[PACKAGES[1]]}
        original = recipes['english-loose-and-graphics-build-22296932']
        scripts = projection(original, 'dialogue')
        for suffix, version in ENGLISH_SUCCESSORS.items():
            with self.subTest(selection=suffix):
                profile = recipes[suffix]
                self.assertEqual(profile.version, version)
                self.assertEqual(profile_capabilities(profile, assets, formats), {'read': True, 'write': True, 'reason': None})
                dialogue = projection(profile, 'dialogue')
                ui = [s for s in dialogue if s['name'] == 'game/ui-strings.rpyc']
                self.assertEqual(len(ui), int(version == '1.3.0'))
                if ui:
                    self.assertEqual(ui[0]['rules'][0]['codec']['codec_id'], 'resource_katawa_ui:english-ui-table')
                named = [s for s in dialogue if s not in ui]
                self.assertEqual(len(named), len(scripts))
                for source, base in zip(named, scripts):
                    self.assertEqual({**source, 'rules': []}, {**base, 'rules': []})
                    rule, = source['rules']
                    self.assertEqual(rule['pattern'], base['rules'][0]['pattern'])
                    self.assertEqual(rule['codec']['codec_id'], 'vn_renpy_container:rpyc-character-names')
                    self.assertEqual(rule['codec']['config']['variant'], LEGACY)
                images = projection(profile, 'image')
                if version == '1.1.0':
                    self.assertEqual(fingerprint(images), FROZEN_IMAGES[PACKAGES[1]])
                else:
                    self.assertEqual({s['name'] for s in images}, {'game/data.rpa', 'game/lang-pl.rpa', 'game/presplash.png'})
                    self.assertCountEqual([r['codec']['codec_id'] for s in images for r in s['rules']],
                                          ['vn_renpy_container:raster'] * 3 + ['vn_renpy_container:katawa-native-jpeg'] * 2)

    def test_pinned_explicit_codecs_and_closed_source_locale_selections(self):
        registry, formats = self.providers()
        dialogue_source_sets = []
        for package, profiles in self.originals.items():
            for profile in profiles:
                suffix = profile.profile_id.split(':', 1)[1]
                with self.subTest(selection=suffix):
                    self.assertEqual(profile_capabilities(profile, registry, formats), {'read': True, 'write': True, 'reason': None})
                    expected_variant = RPC2 if package == PACKAGES[0] else LEGACY
                    dialogue_sources = [source for source in profile.sources if any(rule.kind == 'dialogue' for rule in source.rules)]
                    image_sources = [source for source in profile.sources if any(rule.kind == 'image' for rule in source.rules)]
                    loose = suffix.startswith(('english-', 'rpyc-loose-'))
                    self.assertEqual(len(dialogue_sources), 22 if loose else 1)
                    self.assertEqual(sum(rule.kind == 'dialogue' for source in dialogue_sources for rule in source.rules),
                                     25 if package == PACKAGES[0] else 22)
                    self.assertEqual(len(image_sources), 1 if package == PACKAGES[0] else 2)
                    overlap = set(source.name for source in dialogue_sources) & set(source.name for source in image_sources)
                    self.assertEqual(len(overlap), int(suffix == 'rpyc-packed-3-build-22296932'))
                    if package == PACKAGES[1]:
                        dialogue_source_sets.append({source.name for source in dialogue_sources})
                    for source in profile.sources:
                        self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
                        self.assertEqual(source.archive.version, '1.0.0')
                        if source.archive.codec_id == 'vn_renpy_container:loose':
                            self.assertEqual(dict(source.archive.config), {'member_name': source.name})
                            stem = Path(source.name).stem
                            locale = next((code for code in ('ES', 'FR', 'JP') if stem.endswith('_' + code)), None)
                            expected = suffix.split('-')[2].upper() if suffix.startswith('rpyc-loose-') else None
                            self.assertEqual(locale, expected)
                        else:
                            self.assertEqual(source.archive.codec_id, 'vn_renpy_container:rpa3-py2')
                            self.assertEqual(dict(source.archive.config), RPA_CONFIG)
                        for rule in source.rules:
                            if rule.kind == 'dialogue':
                                if rule.pattern == 'poemwords.txt':
                                    self.assertEqual(package, PACKAGES[0])
                                    self.assertEqual((rule.codec.codec_id, rule.codec.version),
                                                     ('vn_renpy_container:ddlc-poemwords', '1.0.0'))
                                    self.assertEqual(dict(rule.codec.config), {'variant': 'ddlc-poemwords-utf8-v1'})
                                elif rule.codec.codec_id == 'vn_renpy_container:ddlc-plain-notes':
                                    self.assertEqual(package, PACKAGES[0])
                                    self.assertEqual(rule.codec.version, '1.0.0')
                                    self.assertEqual(dict(rule.codec.config), {'variant': 'ddlc-plain-notes-utf8-v1'})
                                else:
                                    self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_renpy_container:rpyc', '1.0.0'))
                                    self.assertEqual(dict(rule.codec.config), {'variant': expected_variant})
                                self.assertNotIn('*', rule.pattern)
                                self.assertNotIn('?', rule.pattern)
                                self.assertEqual(rule.excludes, ())
                            elif rule.kind == 'image':
                                self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_renpy_container:raster', '1.0.0'))
                                self.assertIn(dict(rule.codec.config), ({'format': 'png'}, {'format': 'jpeg'}))
                            else:
                                self.assertEqual((rule.kind, rule.codec), ('passthrough', None))
        for ordinal, names in enumerate(dialogue_source_sets):
            for others in dialogue_source_sets[ordinal + 1:]:
                self.assertFalse(names & others, 'Different source locales share dialogue admission')

    def test_catalog_release_parity_and_data_only_discovery(self):
        self.assertEqual(run(ROOT / 'plugins', only=list(PACKAGES)),
                         {'plugins': 2, 'profiles': len(FROZEN_DIALOGUE) + len(ENGLISH_SUCCESSORS), 'errors': []})
        with tempfile.TemporaryDirectory() as temporary, patch('importlib.util.spec_from_file_location', side_effect=AssertionError('No plugin imports')):
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary), config_getter=lambda: {})
            self.addCleanup(manager.shutdown)
            for package in PACKAGES:
                folder, manifest = plugin_path(ROOT / 'plugins', package), self.manifests[package]
                catalog = read_profile_catalog({'path': folder, 'manifest': manifest})
                self.assertEqual(set(catalog), set(manifest['game_profiles']))
                self.assertFalse(manager.enabled(package))
                context = manager.load(package)
                self.assertEqual(set(context.game_profiles), set(manifest['game_profiles']))
                self.assertFalse(context.formats or context.archive_codecs or context.image_codecs)
                self.assertIsNone(context.host)
                self.assertIsNone(context.data_dir)
                self.assertFalse(manager.enabled(package))
                for profile in self.profiles[package]:
                    header = catalog[profile.profile_id]
                    self.assertEqual({key: header[key] for key in HEADER_FIELDS}, {key: getattr(profile, key) for key in HEADER_FIELDS})
                    self.assertEqual((header['platform'], header['distribution']), ('windows', 'unknown'))
                    self.assertEqual(profile_to_dict(context.game_profiles[profile.profile_id]), profile_to_dict(profile))

    def owned_profile(self, template, *, merged=False):
        text_source = next(source for source in template.sources if any(rule.kind == 'dialogue' for rule in source.rules))
        image_source = next(source for source in template.sources if any(rule.kind == 'image' for rule in source.rules)
                            and (not merged or source.name == text_source.name))
        text_rule = next(rule for rule in text_source.rules if rule.kind == 'dialogue')
        image_rule = next(rule for rule in image_source.rules if rule.kind == 'image' and rule.codec.config['format'] == 'png')
        raw_text = fixture([say(text('Owned first')), say(text('Owned later'))], variant=text_rule.codec.config['variant'])
        raw_png = encode_rgba_png(2, 2, b'\0\0\0\xff' * 4)
        dialogue_name, image_name = 'owned-script.rpyc', 'owned-image.png'
        text_rule, image_rule = replace(text_rule, pattern=dialogue_name), replace(image_rule, pattern=image_name)
        files, sources = {}, []

        def add(source, name, members, rules):
            raw = owned_archive(members)
            files[name] = (raw, members)
            sources.append(replace(source, name=name, sha256=sha256(raw).hexdigest(), rules=tuple(rules)))

        if merged:
            add(text_source, 'owned-merged.rpa', [(dialogue_name, raw_text), (image_name, raw_png), ('owned.bin', b'Owned opaque')],
                [text_rule, image_rule])
        else:
            if text_source.archive.codec_id == 'vn_renpy_container:loose':
                files[dialogue_name] = (raw_text, [(dialogue_name, raw_text)])
                sources.append(replace(text_source, name=dialogue_name, sha256=sha256(raw_text).hexdigest(),
                                       archive=replace(text_source.archive, config={'member_name': dialogue_name}), rules=(text_rule,)))
            else:
                passthrough = [rule for rule in text_source.rules if rule.kind == 'passthrough']
                add(text_source, 'owned-script.rpa', [(dialogue_name, raw_text), ('owned-script.bin', b'Owned script opaque')],
                    [text_rule, *passthrough])
            passthrough = [rule for rule in image_source.rules if rule.kind == 'passthrough']
            add(image_source, 'owned-image.rpa', [(image_name, raw_png), ('owned.bin', b'Owned opaque')], [image_rule, *passthrough])
        # Source SHA/names/patterns are deliberately replaced for these owned
        # fixtures. Codec identities, versions and explicit dialects stay public.
        return replace(template, sources=tuple(sources)), files, raw_text, text_rule, raw_png

    def test_owned_both_dialects_and_polish_shared_archive_import_noop_edit_passthrough(self):
        cases = [(self.profiles[PACKAGES[0]][0], False), (self.profiles[PACKAGES[1]][0], False),
                 (next(profile for profile in self.profiles[PACKAGES[1]] if ':rpyc-packed-3-' in profile.profile_id), True)]
        for template, merged in cases:
            with self.subTest(selection=template.profile_id):
                profile, files, raw_text, text_rule, raw_png = self.owned_profile(template, merged=merged)
                assets, formats = self.providers()
                original_hashes = {name: sha256(raw).hexdigest() for name, (raw, _members) in files.items()}
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    workspace = create_workspace({name: BytesIO(raw) for name, (raw, _members) in files.items()}, profile,
                                                 root / 'workspace', assets, formats, context=NativePackageContext('en', 'pl'),
                                                 import_kinds=['dialogue', 'image'], reserve_bytes=0)
                    self.assertEqual(sorted(item['kind'] for item in workspace.manifest['assets']), ['dialogue', 'image'])
                    noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
                    for name, (raw, _members) in files.items():
                        self.assertEqual((noop.root / name).read_bytes(), raw)
                    document = formats.parse(text_rule.codec.codec_id, raw_text, text_rule.codec.config)
                    self.assertEqual([unit.source for unit in document.units], ['Owned first', 'Owned later'])
                    replacement = formats.render(document, {document.units[0].key: 'Owned longer replacement 日本語'}, text_rule.codec.config)
                    changed_png = encode_rgba_png(2, 2, b'\xff\0\0\xff' + b'\0\0\0\xff' * 3)
                    dialogue = next(item for item in workspace.manifest['assets'] if item['kind'] == 'dialogue')
                    image = next(item for item in workspace.manifest['assets'] if item['kind'] == 'image')
                    edited = export_workspace(workspace.root, root / 'edited', assets, formats,
                                              document_replacements={dialogue['document_path']: replacement},
                                              image_replacements={image['frames'][0]['image_path']: changed_png}, reserve_bytes=0)
                    observed = {}
                    for source in profile.sources:
                        codec = assets.get_archive_codec(source.archive.codec_id, source.archive.version)
                        with (edited.root / source.name).open('rb') as stream:
                            index = codec.inspect(stream, source.archive.config)
                            self.assertEqual([member.name for member in index.members], [name for name, _raw in files[source.name][1]])
                            for member, (name, original) in zip(index.members, files[source.name][1]):
                                sink = BytesIO()
                                codec.read_member(stream, index, member.key, sink, source.archive.config)
                                expected = replacement if name.endswith('.rpyc') else changed_png if original == raw_png else original
                                self.assertEqual(sink.getvalue(), expected)
                                observed[name] = sink.getvalue()
                    changed_document = formats.parse(text_rule.codec.codec_id, observed['owned-script.rpyc'], text_rule.codec.config)
                    self.assertEqual(changed_document.units[1], document.units[1])
                    self.assertEqual(changed_document.units[0].source, 'Owned longer replacement 日本語')
                    self.assertEqual(original_hashes, {name: sha256(raw).hexdigest() for name, (raw, _members) in files.items()})

    def test_every_original_fingerprint_refuses_owned_foreign_data_before_readers(self):
        assets, formats = self.providers()
        for profiles in self.profiles.values():
            for profile in profiles:
                source = next(source for source in profile.sources if any(rule.kind == 'dialogue' for rule in source.rules))
                codec = assets.get_archive_codec(source.archive.codec_id, source.archive.version)
                with self.subTest(selection=profile.profile_id), \
                        patch.object(codec, 'inspect', side_effect=AssertionError('Foreign bytes reached archive reader')), \
                        patch.object(formats.get('vn_renpy_container:rpyc'), 'parse', side_effect=AssertionError('Foreign bytes reached parser')):
                    with self.assertRaises(GameAssetError) as caught:
                        inspect_sources({source.name: BytesIO(b'Owned foreign input')}, profile, assets,
                                        context=NativePackageContext('en', 'pl'), import_kinds=['dialogue', 'image'],
                                        selected_sources=[source.name])
                    self.assertEqual(caught.exception.code, 'source_fingerprint')


if __name__ == '__main__':
    unittest.main()
