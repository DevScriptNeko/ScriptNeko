"""Offline SDK contract tests; never read installed games or live projects."""
import io
import copy
import json
from pathlib import Path
import tempfile
import threading
import struct
import unittest

from PIL import Image
from jsonschema import Draft202012Validator
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.game_assets import GameAssetRegistry, configuration
from scriptneko.sdk import (ArchiveIndex, ArchiveMember, CodecRef, GameAssetError,
                            GameAssetRule, GameProfile, GameSource, ImageDocument,
                            ImageFrame, PluginContext, PluginError, profile_from_dict,
                            profile_to_dict)


def png(width=2, height=2, color="red"):
    output = io.BytesIO()
    Image.new("RGBA", (width, height), color).save(output, format="PNG")
    return output.getvalue()


def profile():
    return GameProfile("fixture:game", "1.0.0", "Fixture", "Engine", "Edition", (
        GameSource("scene.int", CodecRef("fixture:int", "1.0.0", {"nested": {"list": [1, "a"]}}), (
            GameAssetRule("*.cst", "dialogue", CodecRef("fixture:cst", "1.0.0")),
            GameAssetRule("**/*", "passthrough"))),))


class Archive:
    api_version = 1
    codec_id = "fixture:int"
    version = "1.0.0"
    can_write = True

    def inspect(self, source, config):
        source.seek(0, 2)
        size = source.tell()
        return ArchiveIndex(self.codec_id, (ArchiveMember("0", "file.cst", size),))

    def read_member(self, source, index, member_key, output, config):
        source.seek(0)
        output.write(source.read())

    def rebuild(self, source, index, replacements, output, config):
        value = replacements.get("0", source)
        value.seek(0)
        output.write(value.read())


class Images:
    api_version = 1
    codec_id = "fixture:img"
    version = "1.0.0"
    can_write = True

    def decode(self, raw, config):
        return ImageDocument(self.codec_id, raw, (ImageFrame("0", png(), 2, 2),))

    def encode(self, document, replacements, config):
        if not replacements:
            return document.raw
        return b"encoded" + replacements["0"]


class GameAssetSDKTests(unittest.TestCase):
    def setUp(self):
        self.registry = GameAssetRegistry()
        self.registry.register_archive_codec(Archive())
        self.registry.register_image_codec(Images())
        self.registry.register_game_profile(profile())

    def test_profile_snapshot_roundtrip_and_nested_configuration_is_immutable(self):
        value = profile()
        canonical = profile_to_dict(value)
        self.assertEqual(profile_from_dict(canonical), value)
        canonical["sources"][0]["archive"]["config"]["nested"]["list"].append("changed")
        self.assertEqual(configuration(value.sources[0].archive.config), {"nested": {"list": [1, "a"]}})
        with self.assertRaises(TypeError):
            value.sources[0].archive.config["new"] = 1
        with self.assertRaises(TypeError):
            value.sources[0].archive.config["nested"]["list"][0] = 2

    def test_rule_exclusions_immutable_canonical_optional_and_json_roundtrip(self):
        codec = CodecRef('fixture:cst', '1.0.0')
        exclusions = ('movie/*.wmv', 'localized/test?.cst', 'cache/[ab]/*.cst')
        rule = GameAssetRule('*', 'dialogue', codec, exclusions)
        original = profile()
        value = GameProfile(original.profile_id, original.version, original.name, original.engine,
                            original.edition, (GameSource('scene.int', original.sources[0].archive,
                            (rule, GameAssetRule('*/*', 'passthrough'))),))
        canonical = profile_to_dict(value)
        self.assertEqual(canonical['sources'][0]['rules'][0]['excludes'], list(exclusions))
        self.assertNotIn('excludes', canonical['sources'][0]['rules'][1])
        restored = profile_from_dict(canonical)
        self.assertEqual(restored, value)
        self.assertIs(type(restored.sources[0].rules[0].excludes), tuple)
        canonical['sources'][0]['rules'][0]['excludes'].append('new.cst')
        self.assertEqual(value.sources[0].rules[0].excludes, exclusions)
        empty = profile_to_dict(original)
        empty['sources'][0]['rules'][0]['excludes'] = []
        self.assertNotIn('excludes', profile_to_dict(profile_from_dict(empty))['sources'][0]['rules'][0])

    def test_rule_exclusions_validation_schema_portable_patterns_and_byte_budget(self):
        codec = CodecRef('fixture:cst', '1.0.0')
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/game-profile-v1.schema.json').read_text('utf-8'))
        validator = Draft202012Validator(schema)
        valid = profile_to_dict(profile())
        valid['sources'][0]['rules'][0]['excludes'] = ['movie/*.wmv', 'cache/[ab]/*.cst', 'a?.cst']
        validator.validate(valid)
        self.assertEqual(profile_from_dict(valid).sources[0].rules[0].excludes, tuple(valid['sources'][0]['rules'][0]['excludes']))
        for exclusions in (None, 'file.cst', {}, [1], [True], ['../escape'], ['a\\b'], ['/absolute'],
                           ['a:b'], ['a\0b'], ['a\nb'], ['a' * 1025], ['same', 'same'],
                           [f'{i}.cst' for i in range(257)]):
            invalid = profile_to_dict(profile())
            invalid['sources'][0]['rules'][0]['excludes'] = exclusions
            with self.subTest(exclusions=exclusions):
                self.assertFalse(validator.is_valid(invalid))
                with self.assertRaises(GameAssetError):profile_from_dict(invalid)
        # The public path byte/segment budget is deliberately stricter than
        # JSON Schema's Unicode character count; it must still be diagnostic.
        for exclusion in ('\ud800', '\u00e9' * 513, 'CON.txt', 'folder/./bad', 'file. '):
            with self.subTest(exclusion=ascii(exclusion)):
                with self.assertRaises(GameAssetError):GameAssetRule('*', 'dialogue', codec, (exclusion,))
        for exclusions in ([], ['file.cst'], 'file.cst', None, ([],)):
            with self.subTest(exclusions=exclusions):
                with self.assertRaises(GameAssetError):GameAssetRule('*', 'dialogue', codec, exclusions)

    def test_rule_exclusion_budget_is_per_rule_and_per_native_container(self):
        from scriptneko.sdk import GamePackage, NativeFile
        codec = CodecRef('fixture:cst', '1.0.0')
        archive = profile().sources[0].archive
        maximum = tuple(f'ignored/{i}.cst' for i in range(256))
        GameSource('scene.int', archive, (GameAssetRule('*', 'dialogue', codec, maximum),))
        rules = (GameAssetRule('*.cst', 'dialogue', codec, maximum[:128]),
                 GameAssetRule('*.txt', 'dialogue', codec, maximum[128:] + ('extra.txt',)))
        for create in (lambda: GameSource('scene.int', archive, rules),
                       lambda: GamePackage('scene.int', archive, (NativeFile('scene.int'), NativeFile('data.int')), rules)):
            with self.assertRaises(GameAssetError) as caught:create()
            self.assertEqual(caught.exception.code, 'limit')

    def test_literal_passthrough_must_be_excluded_from_all_matching_editable_rules(self):
        codec = CodecRef('fixture:cst', '1.0.0')
        archive = profile().sources[0].archive
        for rules in (
            (GameAssetRule('*.cst', 'dialogue', codec), GameAssetRule('intro.cst', 'passthrough')),
            (GameAssetRule('intro.cst', 'passthrough'), GameAssetRule('*.cst', 'dialogue', codec)),
            (GameAssetRule('*', 'dialogue', codec, ('other.cst',)), GameAssetRule('intro.cst', 'passthrough')),
            (GameAssetRule('*', 'dialogue', codec, ('intro.cst',)), GameAssetRule('*.cst', 'image', CodecRef('fixture:img', '1.0.0')),
             GameAssetRule('intro.cst', 'passthrough')),
        ):
            with self.subTest(rules=rules):
                with self.assertRaises(GameAssetError) as caught:GameSource('scene.int', archive, rules)
                self.assertEqual(caught.exception.code, 'unreachable_rule')
                self.assertEqual(caught.exception.location, 'intro.cst')
        for exclusions in (('intro.cst',), ('intro.*',), ('*.cst',)):
            rules = (GameAssetRule('*.cst', 'dialogue', codec, exclusions), GameAssetRule('intro.cst', 'passthrough'))
            GameSource('scene.int', archive, rules)
        # No ordered override is introduced. Existing wildcard passthrough
        # fallback and non-overlapping literal declarations stay valid.
        GameSource('scene.int', archive, (GameAssetRule('*.cst', 'dialogue', codec),
            GameAssetRule('*.bin', 'passthrough'), GameAssetRule('movie.wmv', 'passthrough')))

    def test_public_profile_json_schema_matches_canonical_shape_and_author_inputs(self):
        schema_path = Path(__file__).resolve().parents[1] / 'schemas/game-profile-v1.schema.json'
        schema = json.loads(schema_path.read_text(encoding='utf-8'))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        canonical = profile_to_dict(profile())
        validator.validate(canonical)
        minimal = copy.deepcopy(canonical)
        minimal.pop('description')
        minimal['sources'][0].pop('sha256')
        minimal['sources'][0]['archive'].pop('config')
        minimal['sources'][0]['rules'][1].pop('codec')
        validator.validate(minimal)
        validator.validate(profile_to_dict(profile_from_dict(minimal)))
        pinned = copy.deepcopy(canonical)
        pinned['sources'][0]['sha256'] = 'a' * 64
        validator.validate(pinned)
        self.assertEqual(profile_from_dict(pinned).sources[0].sha256, 'a' * 64)
        numeric = copy.deepcopy(canonical)
        numeric['sources'][0]['archive']['config'] = {'scale': 1e30}
        validator.validate(numeric)
        profile_from_dict(numeric)
        mutations = (
            lambda p: p.update(folder='legacy'),
            lambda p: p.update(profile_id='unscoped'),
            lambda p: p.update(version='latest'),
            lambda p: p.update(sources=[]),
            lambda p: p.update(name='  '),
            lambda p: p['sources'][0].update(sha256='A' * 64),
            lambda p: p['sources'][0].update(name='../scene.int'),
            lambda p: p['sources'][0].update(name='scene?.int'),
            lambda p: p['sources'][0]['archive'].update(config=[]),
            lambda p: p['sources'][0]['rules'][0].update(codec=None),
            lambda p: p['sources'][0]['rules'][0].pop('codec'),
            lambda p: p['sources'][0]['rules'][1].update(codec=p['sources'][0]['archive']),
            lambda p: p['sources'][0]['rules'][0].update(kind='script'),
        )
        for mutate in mutations:
            value = copy.deepcopy(canonical)
            mutate(value)
            with self.subTest(value=value):
                self.assertFalse(validator.is_valid(value))
                with self.assertRaises(GameAssetError):
                    profile_from_dict(value)

    def test_profile_unknown_properties_and_unsafe_paths_are_rejected(self):
        for mutation in (lambda p: p.update(folder="old"),
                         lambda p: p["sources"][0].update(name="../scene.int"),
                         lambda p: p["sources"][0]["archive"].update(version="latest"),
                         lambda p: p["sources"][0]["rules"][0].update(config={}),
                         lambda p: p["sources"][0]["rules"][0].update(codec=None)):
            value = profile_to_dict(profile())
            mutation(value)
            with self.subTest(value=value), self.assertRaises(GameAssetError):
                profile_from_dict(value)

    def test_source_budget_is_shared_with_portable_profile_schema(self):
        from scriptneko.sdk import MAX_GAME_SOURCES
        value = profile_to_dict(profile())
        source = value['sources'][0]
        value['sources'] = [dict(source, name=f'data/{index:04d}/scene.int') for index in range(MAX_GAME_SOURCES)]
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))
        validator = Draft202012Validator(schema)
        validator.validate(value)
        self.assertEqual(len(profile_from_dict(value).sources), MAX_GAME_SOURCES)
        value['sources'].append(dict(source, name='extra.int'))
        self.assertFalse(validator.is_valid(value))
        with self.assertRaises(GameAssetError):
            profile_from_dict(value)

    def test_profile_metadata_budget_does_not_multiply_codec_config_allowances(self):
        reference = CodecRef('fixture:int', '1.0.0', {str(i): 'x' * 63000 for i in range(4)})
        sources = tuple(GameSource(f'{i}.bin', reference, (GameAssetRule('*', 'passthrough'),)) for i in range(70))
        with self.assertRaises(GameAssetError) as caught:
            GameProfile('fixture:budget', '1.0.0', 'Budget', 'Engine', 'Edition', sources)
        self.assertEqual(caught.exception.code, 'limit')

    def test_configuration_rejects_non_json_and_excessive_nesting(self):
        nested = {}
        for _ in range(18):
            nested = {"nested": nested}
        for value in ({"x": float("nan")}, {"x": b"bytes"}, nested, {"x": 1 << 54}):
            with self.subTest(value=value), self.assertRaises(GameAssetError):
                CodecRef("fixture:int", "1.0.0", value)

    def test_profile_rejects_source_file_directory_collisions_before_intake(self):
        for names in (("scene.int", "scene.int/other.int"),
                      ("scene.int", "scene.int-helper", "scene.int/other.int"),
                      ("É.INT", "e\u0301.int/other.int"),
                      ("DATA/Scene.int", "data/scene.INT/other.int")):
            value = profile_to_dict(profile())
            value['sources'] = [dict(value['sources'][0], name=name) for name in names]
            with self.subTest(names=names), self.assertRaises(GameAssetError) as error:
                profile_from_dict(value)
            self.assertEqual(error.exception.code, 'path')
        value = profile_to_dict(profile())
        value['sources'] = [dict(value['sources'][0], name=name) for name in ('scene.int', 'scene.int-helper/other.int')]
        self.assertEqual(len(profile_from_dict(value).sources), 2)

    def test_registry_rejects_duplicate_and_version_mismatches(self):
        with self.assertRaises(GameAssetError):
            self.registry.register_archive_codec(Archive())
        with self.assertRaises(GameAssetError):
            self.registry.get_archive_codec("fixture:int", "2.0.0")
        with self.assertRaises(GameAssetError):
            self.registry.get_profile("fixture:game", "2.0.0")
        self.assertEqual(self.registry.list_profiles(), (profile(),))

    def test_parallel_decode_is_explicit_boolean_metadata_and_pixel_budget_is_aggregate(self):
        self.assertFalse(self.registry.can_decode_parallel('fixture:img', '1.0.0'))
        self.registry.get_image_codec('fixture:img').parallel_decode = True
        self.assertTrue(self.registry.can_decode_parallel('fixture:img', '1.0.0'))
        for invalid in ('true', 1, None):
            image = Images()
            image.parallel_decode = invalid
            with self.subTest(invalid=invalid), self.assertRaises(GameAssetError):
                GameAssetRegistry().register_image_codec(image)
        # Header-only envelopes exercise allocation admission without making a
        # 576 MiB bitmap. Full PNG validity remains an image decoder concern.
        header = png()[:16] + struct.pack('>II', 4000, 4000) + png()[24:]
        frames = tuple(ImageFrame(str(i), header, 4000, 4000) for i in range(9))
        ImageDocument('fixture:img', b'native', frames[:8])
        with self.assertRaisesRegex(GameAssetError, '128 million pixels'):
            ImageDocument('fixture:img', b'native', frames)

    def test_context_requires_namespace_and_synchronous_callbacks(self):
        context = PluginContext("fixture")
        context.register_archive_codec(Archive())
        with self.assertRaises(ValueError):
            context.register_archive_codec(Archive())
        with self.assertRaises(ValueError):
            PluginContext("other").register_archive_codec(Archive())
        class AsyncArchive(Archive):
            async def inspect(self, source, config):
                return None
        with self.assertRaises(GameAssetError):
            PluginContext("fixture").register_archive_codec(AsyncArchive())

    def test_members_reject_traversal_devices_and_case_collisions(self):
        for name in ("../evil", "/absolute", "C:/evil", "foo\\evil", "a//b", "CON.txt", "file."):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                ArchiveMember("0", name, 1)
        with self.assertRaises(GameAssetError):
            ArchiveIndex("fixture:int", (ArchiveMember("0", "File", 1), ArchiveMember("1", "file", 1)))
        with self.assertRaises(GameAssetError):
            ArchiveIndex("fixture:int", (ArchiveMember("0", "file", 1), ArchiveMember("0", "other", 1)))

    def test_streamed_member_and_rebuild_use_original_or_changed_bytes(self):
        source = io.BytesIO(b"original")
        index = self.registry.inspect("fixture:int", source)
        output = io.BytesIO()
        self.registry.read_member("fixture:int", source, index, "0", output)
        self.assertEqual(output.getvalue(), b"original")
        for replacements, expected in (({}, b"original"), ({"0": io.BytesIO(b"changed")}, b"changed")):
            output = io.BytesIO()
            self.registry.rebuild("fixture:int", source, index, replacements, output)
            self.assertEqual(output.getvalue(), expected)
        with self.assertRaises(GameAssetError):
            self.registry.rebuild("fixture:int", source, index, {"unknown": io.BytesIO(b"x")}, io.BytesIO())

    def test_source_cannot_write_expose_path_or_request_unbounded_large_read(self):
        class HugeSource(io.BytesIO):
            def seek(self, offset, whence=0):
                if whence == 2:
                    return super().seek(1800000000 + offset)
                return super().seek(offset, whence)
        class Probe(Archive):
            def inspect(self, source, config):
                self.assertions = (source.writable(), hasattr(source, "write"), hasattr(source, "fileno"), source.size)
                source.read()
        codec = Probe()
        registry = GameAssetRegistry()
        registry.register_archive_codec(codec)
        with self.assertRaisesRegex(GameAssetError, "chunks"):
            registry.inspect(codec.codec_id, HugeSource(b"small"))
        self.assertEqual(codec.assertions, (False, False, False, 1800000000))

    def test_partial_or_oversized_member_and_nonempty_output_are_rejected(self):
        class Bad(Archive):
            def read_member(self, source, index, member_key, output, config):
                output.write(self.bytes)
        for raw in (b"", b"too long"):
            codec = Bad()
            codec.bytes = raw
            registry = GameAssetRegistry()
            registry.register_archive_codec(codec)
            source = io.BytesIO(b"one")
            with self.assertRaises(GameAssetError):
                registry.read_member(codec.codec_id, source, registry.inspect(codec.codec_id, source), "0", io.BytesIO())
        source = io.BytesIO(b"one")
        index = self.registry.inspect("fixture:int", source)
        with self.assertRaises(GameAssetError):
            self.registry.read_member("fixture:int", source, index, "0", io.BytesIO(b"existing"))

    def test_image_encode_rejects_unknown_frame_bad_png_or_changed_dimensions(self):
        document = self.registry.decode("fixture:img", b"native")
        self.assertEqual(self.registry.encode(document, {}), b"native")
        self.assertTrue(self.registry.encode(document, {"0": png(color="blue")}).startswith(b"encoded"))
        for replacements in ({"x": png()}, {"0": b"bad"}, {"0": png(3, 2)}):
            with self.subTest(keys=list(replacements)), self.assertRaises(GameAssetError):
                self.registry.encode(document, replacements)

    def test_empty_image_export_still_checks_codec_snapshot_and_exact_bytes(self):
        document = self.registry.decode("fixture:img", b"native")
        codec = self.registry.get_image_codec("fixture:img")
        calls = []
        def validate_snapshot(document, replacements, config):
            calls.append((replacements, config))
            if config != {"retained": True}:
                raise GameAssetError("config", "Snapshot configuration changed")
            return document.raw
        codec.encode = validate_snapshot
        self.assertIs(self.registry.encode(document, {}, {"retained": True}), document.raw)
        with self.assertRaises(GameAssetError) as raised:
            self.registry.encode(document, {}, {})
        self.assertEqual(raised.exception.code, "config")
        self.assertEqual(calls, [({}, {"retained": True}), ({}, {})])
        codec.encode = lambda document, replacements, config: b"different native bytes"
        with self.assertRaises(GameAssetError) as raised:
            self.registry.encode(document, {})
        self.assertEqual(raised.exception.code, "contract")

    def test_read_only_codecs_cannot_claim_export(self):
        archive = Archive()
        archive.can_write = False
        image = Images()
        image.can_write = False
        registry = GameAssetRegistry()
        registry.register_archive_codec(archive)
        registry.register_image_codec(image)
        source = io.BytesIO(b"one")
        with self.assertRaises(GameAssetError):
            registry.rebuild(archive.codec_id, source, registry.inspect(archive.codec_id, source), {}, io.BytesIO())
        with self.assertRaises(GameAssetError):
            registry.encode(registry.decode(image.codec_id, b"raw"), {"0": png()})

    def test_public_author_harness_exercises_archive_fixtures_without_core_imports(self):
        from scriptneko.sdk.testing import exercise
        context = PluginContext("fixture")
        context.register_archive_codec(Archive())
        results = exercise(context, archives=(("fixture:int", b"original", {}, {"0": b"changed"}),))
        self.assertEqual(results, [b"changed"])

    def test_public_author_format_harness_catches_dropped_units_and_unchosen_text_changes(self):
        from test_game_asset_workspace import TextCodec
        from scriptneko.sdk.testing import exercise
        raw = b'[{"speaker":"Setsuna","text":"Hello"},{"speaker":"Rinne","text":"Keep"}]'
        adapter = TextCodec()
        context = PluginContext('fixture')
        context.register_format(adapter)
        original = adapter.render
        for broken in (
                lambda document, translations, config: original(document, {'0': 'Translated', '1': 'Destroyed'}, config),
                lambda document, translations, config: b'[{"speaker":"Setsuna","text":"Translated"}]',
                lambda document, translations, config: document.raw):
            adapter.render = broken
            with self.subTest(broken=broken), self.assertRaises(AssertionError):
                exercise(context, formats=(('fixture:text', raw, {}, {'0': 'Translated'}),))

    def test_public_author_harness_accepts_only_explicit_empty_extraction_and_retains_other_text(self):
        from test_game_asset_workspace import TextCodec
        from scriptneko.sdk import Document, Unit
        from scriptneko.sdk.testing import exercise
        class SparseCodec(TextCodec):
            format_id = 'fixture:sparse'
            def parse(self, raw, config):
                rows = json.loads(raw)
                units = []
                for index, row in enumerate(rows):
                    if row['text']:
                        units.append(Unit(str(index), row['text'], speaker=row['speaker'], order=len(units)))
                return Document(self.format_id, raw, tuple(units), rows)
            def render(self, document, translations, config):
                return document.raw if not translations else super().render(document, translations, config)
        raw = b'[{"speaker":"Setsuna","text":"Hello"},{"speaker":"Rinne","text":"Keep"}]'
        context = PluginContext('fixture')
        sparse = SparseCodec()
        context.register_format(sparse)
        output, = exercise(context, formats=(('fixture:sparse', raw, {}, {'0': ''}),))
        self.assertEqual(json.loads(output), [{'speaker': 'Setsuna', 'text': ''}, {'speaker': 'Rinne', 'text': 'Keep'}])
        self.assertEqual([(unit.key, unit.source) for unit in sparse.parse(output, {}).units], [('1', 'Keep')])
        original = sparse.render
        sparse.render = lambda doc, translations, config: (doc.raw if not translations else
            original(doc, {'0': '', '1': ''}, config))
        with self.assertRaisesRegex(AssertionError, 'explicit empty'):
            exercise(context, formats=(('fixture:sparse', raw, {}, {'0': ''}),))
        dense = TextCodec()
        dense.render = lambda doc, translations, config: (doc.raw if not translations else TextCodec.render(dense, doc, translations, config))
        context.register_format(dense)
        output, = exercise(context, formats=(('fixture:text', raw, {}, {'0': ''}),))
        self.assertEqual(dense.parse(output, {}).units[0].source, '')

    def test_public_author_harness_detects_native_image_encoder_discarding_changes(self):
        from scriptneko.sdk.testing import exercise
        context = PluginContext("fixture")
        image = Images()
        image.encode = lambda document, replacements, config: document.raw
        context.register_image_codec(image)
        with self.assertRaisesRegex(AssertionError, "pixels"):
            exercise(context, images=(("fixture:img", b"native", {}, {"0": png(color="blue")}),))


_PLUGIN = '''from scriptneko.sdk import ArchiveIndex, ArchiveMember, CodecRef, GameAssetRule, GameProfile, GameSource
class Archive:
    api_version=1
    codec_id='fixture:int'
    version='1.0.0'
    can_write=True
    def inspect(self,source,config):
        source.seek(0,2)
        return ArchiveIndex(self.codec_id,(ArchiveMember('0','one.cst',source.tell()),))
    def read_member(self,source,index,key,output,config):
        source.seek(0)
        output.write(source.read())
    def rebuild(self,source,index,replacements,output,config):
        stream=replacements.get('0',source)
        stream.seek(0)
        output.write(stream.read())
def setup(context):
    context.register_archive_codec(Archive())
    context.register_game_profile(GameProfile('fixture:game','1.0.0','Game','Engine','Edition',(
        GameSource('scene.int',CodecRef('fixture:int','1.0.0'),(GameAssetRule('*.cst','dialogue',CodecRef('fixture:cst','1.0.0')),)),)))
'''


class GameAssetPluginTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        folder = self.root / "fixture"
        folder.mkdir()
        self.manifest = {"id": "fixture", "name": "Fixture", "version": "1.0.0", "api_version": 2,
                         "min_sdk": "2.9.0", "enabled_by_default": True,
                         "capabilities": ["archive_codecs", "game_profiles"],
                         "archive_codecs": ["fixture:int"], "game_profiles": ["fixture:game"]}
        (folder / "plugin.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        (folder / "plugin.py").write_text(_PLUGIN, encoding="utf-8")
        self.config = {}
        self.manager = PluginManager(self.root, lambda: self.config)
        self.addCleanup(self.manager.shutdown)
        self.registry = GameAssetRegistry()
        self.manager.register_game_assets(self.registry)

    def test_manifest_requires_sdk_capability_namespace_and_unique_ids(self):
        validate_manifest(self.manifest)
        for changed in ({"min_sdk": "2.8.0"}, {"archive_codecs": ["other:int"]},
                        {"capabilities": ["game_profiles"]}, {"archive_codecs": ["fixture:int"] * 2}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                validate_manifest(self.manifest | changed)
        with self.assertRaises(ValueError):
            validate_manifest({'id': 'game_assets', 'name': 'Reserved', 'version': '1.0.0', 'api_version': 2, 'capabilities': []})

    def test_rule_exclusion_registration_requires_sdk_214(self):
        folder = self.root / "fixture"
        original_rule = "GameAssetRule('*.cst','dialogue',CodecRef('fixture:cst','1.0.0'))"
        self.assertIn(original_rule, _PLUGIN)
        (folder / "plugin.py").write_text(
            _PLUGIN.replace(original_rule, original_rule[:-1] + ",excludes=('stale/*',))"),
            encoding="utf-8",
        )
        for minimum in ("2.13.0", "2.14.0"):
            with self.subTest(min_sdk=minimum):
                (folder / "plugin.json").write_text(
                    json.dumps(self.manifest | {"min_sdk": minimum}), encoding="utf-8"
                )
                manager = PluginManager(self.root)
                self.addCleanup(manager.shutdown)
                if minimum == "2.13.0":
                    with self.assertRaises(PluginError):
                        manager.load("fixture")
                    self.assertIsNone(manager.records["fixture"]["context"])
                else:
                    registered = manager.load("fixture").game_profiles["fixture:game"]
                    self.assertEqual(registered.sources[0].rules[0].excludes, ("stale/*",))

    def test_native_format_pin_uses_adapter_version_independently_of_plugin_package(self):
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets.workspace import profile_capabilities
        folder = self.root / 'fixture'
        manifest = self.manifest | {'version': '2.0.0', 'capabilities': ['formats'], 'formats': ['fixture:cst']}
        manifest.pop('archive_codecs')
        manifest.pop('game_profiles')
        (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (folder / 'plugin.py').write_text('''from scriptneko.sdk import Document
class Adapter:
    api_version=1
    format_id='fixture:cst'
    version='1.0.0'
    def parse(self,raw,config):
        return Document(self.format_id,raw,(),None)
    def render(self,document,translations,config):
        return document.raw
def setup(context):
    context.register_format(Adapter())
''', encoding='utf-8')
        manager = PluginManager(self.root)
        self.addCleanup(manager.shutdown)
        formats = FormatRegistry()
        manager.register_formats(formats)
        assets = GameAssetRegistry()
        assets.register_archive_codec(Archive())
        self.assertTrue(profile_capabilities(profile(), assets, formats)['read'])
        manager.load('fixture').formats['fixture:cst'].version = '3.0.0'
        self.assertFalse(profile_capabilities(profile(), assets, formats)['read'])

    def test_discovery_lazy_operations_and_disable_apply_to_existing_proxies(self):
        self.assertIsNone(self.manager.records["fixture"]["context"])
        source = io.BytesIO(b"one")
        index = self.registry.inspect("fixture:int", source, version="1.0.0")
        self.assertEqual(index.members[0].size, 3)
        self.assertEqual(self.registry.get_profile("fixture:game").name, "Game")
        self.config["PLUGINS"] = {"fixture": {"enabled": False}}
        self.assertEqual(self.registry.list_profiles(), ())
        for operation in (lambda: self.registry.inspect("fixture:int", source),
                          lambda: self.registry.get_profile("fixture:game"),
                          lambda: self.registry.rebuild("fixture:int", source, index, {}, io.BytesIO())):
            with self.assertRaises(GameAssetError):
                operation()

    def test_parallel_decode_metadata_is_delegated_and_respects_plugin_enablement(self):
        from scriptneko.game_assets.plugins import PluginCodec
        context = self.manager.load('fixture')
        context.image_codecs['fixture:img'] = Images()
        self.registry.register_lazy_codec(PluginCodec(self.manager, 'fixture', 'fixture:img', 'image'), 'image')
        self.assertFalse(self.registry.can_decode_parallel('fixture:img'))
        context.image_codecs['fixture:img'].parallel_decode = True
        self.assertTrue(self.registry.can_decode_parallel('fixture:img'))
        self.config['PLUGINS'] = {'fixture': {'enabled': False}}
        with self.assertRaises(GameAssetError):
            self.registry.can_decode_parallel('fixture:img')

    def test_undeclared_registration_rolls_back_without_available_profiles(self):
        self.manager.records["fixture"]["manifest"]["archive_codecs"] = []
        with self.assertRaises(PluginError):
            self.manager.load("fixture")
        self.assertIsNone(self.manager.records["fixture"]["context"])
        self.assertEqual(self.registry.list_profiles(), ())

    def test_shutdown_defers_cleanup_and_streams_cooperatively_cancel(self):
        context = self.manager.load("fixture")
        entered, release = threading.Event(), threading.Event()
        events = []
        context.on_shutdown(lambda: events.append("cleanup"))
        codec = context.archive_codecs["fixture:int"]
        def inspect(source, config):
            entered.set()
            release.wait(3)
            source.read(1)
        codec.inspect = inspect
        errors = []
        def run():
            try:
                self.registry.inspect("fixture:int", io.BytesIO(b"one"))
            except GameAssetError as error:
                errors.append(error.code)
        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(entered.wait(3))
        self.manager.shutdown("fixture")
        self.assertEqual(events, [])
        release.set()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(events, ["cleanup"])
        self.assertEqual(errors, ["plugin_unavailable"])


if __name__ == "__main__":
    unittest.main()
