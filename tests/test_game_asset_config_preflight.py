"""Pinned game variants must resolve before archive I/O, including no-op exports."""
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.formats import FormatError, FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.registry import validate_configuration
from scriptneko.game_assets.workspace import (
    create_workspace, export_workspace, inspect_sources, profile_capabilities, validate_workspace_manifest,
)
from scriptneko.sdk import NativePackageContext, CodecRef, GameAssetError, GameAssetRule, GameProfile, GameSource
from test_game_asset_workspace import ArchiveCodec, ImageCodec, TextCodec, archive, png


class ValidatedArchive(ArchiveCodec):
    def validate_config(self, config):
        if config:
            raise GameAssetError("patch_unavailable", "Archive edition is unavailable")


class ValidatedImage(ImageCodec):
    available = True

    def validate_config(self, config):
        if not self.available or config:
            raise GameAssetError("patch_unavailable", "Image edition is unavailable")


class ValidatedText(TextCodec):
    available = True

    def validate_config(self, config):
        if not self.available or config:
            raise FormatError("patch_unavailable", "Dialogue edition is unavailable", self.format_id)


class ConfigPreflightTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.registry, self.formats = GameAssetRegistry(), FormatRegistry()
        self.images, self.text = ValidatedImage(), ValidatedText()
        self.registry.register_archive_codec(ValidatedArchive())
        self.registry.register_image_codec(self.images)
        self.formats.register(self.text)
        self.profile = GameProfile("fixture:game", "1.0.0", "Game", "Engine", "Edition", (
            GameSource("scene.int", CodecRef("fixture:archive", "1.0.0"), (
                GameAssetRule("*.cst", "dialogue", CodecRef("fixture:text", "1.0.0")),)),
            GameSource("image.int", CodecRef("fixture:archive", "1.0.0"), (
                GameAssetRule("*.hg3", "image", CodecRef("fixture:image", "1.0.0")),)),))
        self.inputs = {"scene.int": archive({"a.cst": b'[{"speaker":"A","text":"Hello"}]'}),
                       "image.int": archive({"a.hg3": png("red")})}

    def streams(self):
        return {name: io.BytesIO(value) for name, value in self.inputs.items()}

    def create(self, **kwargs):
        return create_workspace(self.streams(), self.profile, self.root / "workspace",
                                self.registry, self.formats, context=NativePackageContext("en", "pl"), reserve_bytes=0, **kwargs)

    def test_optional_validator_is_synchronous_returns_none_and_gets_a_fresh_config(self):
        class Adapter:
            def validate_config(self, config):
                config["nested"]["values"].append("local")
        reference = CodecRef("fixture:image", "1.0.0", {"nested": {"values": [1]}})
        validate_configuration(Adapter(), reference.config)
        self.assertEqual(reference.config["nested"]["values"], (1,))
        validate_configuration(object(), {})
        for result in (True, {}, "valid"):
            adapter = type("Bad", (), {"validate_config": lambda self, config: result})()
            with self.subTest(result=result), self.assertRaises(GameAssetError) as error:
                validate_configuration(adapter, {})
            self.assertEqual(error.exception.code, "contract")

    def test_async_and_disguised_async_validator_are_rejected_without_leaks(self):
        async def coroutine(config):
            return None
        def generator(config):
            yield None
        for callback in (coroutine, generator, lambda config: coroutine(config), lambda config: generator(config)):
            with self.subTest(callback=callback), self.assertRaises(GameAssetError) as error:
                validate_configuration(type("Adapter", (), {"validate_config": staticmethod(callback)})(), {})
            self.assertEqual(error.exception.code, "contract")

    def test_catalog_reports_missing_game_variant_without_reading_archives(self):
        self.text.available = False
        self.assertEqual(profile_capabilities(self.profile, self.registry, self.formats),
                         {"read": False, "write": False, "reason": "patch_unavailable"})

    def test_import_rejects_dialogue_variant_before_inspection_or_stage_creation(self):
        self.text.available = False
        with patch.object(self.registry, "inspect", side_effect=AssertionError("archive read")):
            with self.assertRaises(GameAssetError) as error:
                self.create()
        self.assertEqual(error.exception.code, "patch_unavailable")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_native_format_failure_identifies_the_member_without_becoming_an_unavailable_error(self):
        with patch.object(self.text, "parse", side_effect=FormatError(
                "address", "Jump target is not an instruction boundary", "0x36")):
            with self.assertRaises(GameAssetError) as error:
                self.create()
        self.assertEqual(error.exception.code, "address")
        self.assertEqual(error.exception.location, "a.cst")
        self.assertIn("a.cst at 0x36", str(error.exception))
        self.assertFalse((self.root / "workspace").exists())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_inspection_validates_later_image_rules_before_first_stream_access(self):
        self.images.available = False
        with patch("scriptneko.game_assets.workspace._size", side_effect=AssertionError("stream access")):
            with self.assertRaises(GameAssetError) as error:
                inspect_sources(self.streams(), self.profile, self.registry, context=NativePackageContext("en", "pl"))
        self.assertEqual(error.exception.code, "patch_unavailable")

    def test_empty_archive_cannot_hide_a_missing_image_variant(self):
        self.inputs["image.int"] = archive({"unrelated.bin": b"opaque"})
        self.images.available = False
        with self.assertRaises(GameAssetError) as error:
            self.create()
        self.assertEqual(error.exception.code, "patch_unavailable")

    def test_every_rule_config_is_checked_even_with_the_same_base_codec(self):
        source = self.profile.sources[1]
        second = GameAssetRule("*.other", "image", CodecRef("fixture:image", "1.0.0", {"patch": "missing"}))
        self.profile = replace(self.profile, sources=(replace(source, rules=source.rules + (second,)),))
        result = profile_capabilities(self.profile, self.registry, self.formats)
        self.assertEqual(result["reason"], "patch_unavailable")

    def test_selected_sources_do_not_require_unselected_variants(self):
        self.images.available = False
        imported = self.create(selected_sources=iter(("scene.int",)))
        exported = export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                                    reserve_bytes=0)
        self.assertEqual((exported.root / "scene.int").read_bytes(), self.inputs["scene.int"])

    def test_noop_export_checks_missing_variant_before_reading_baseline_or_allocating_output(self):
        imported = self.create()
        for codec in (self.text, self.images):
            codec.available = False
            with self.subTest(codec=type(codec).__name__):
                with patch("scriptneko.game_assets.workspace._file_digest", side_effect=AssertionError("baseline read")):
                    with self.assertRaises(GameAssetError) as error:
                        export_workspace(imported.root, self.root / "export", self.registry, self.formats,
                                         reserve_bytes=0)
                self.assertEqual(error.exception.code, "patch_unavailable")
                self.assertFalse((self.root / "export").exists())
            codec.available = True

    def test_noop_export_validates_rules_with_no_editable_members(self):
        self.inputs["image.int"] = archive({"unrelated.bin": b"opaque"})
        imported = self.create()
        self.assertEqual(imported.manifest['import_kinds'], ['dialogue', 'image'])
        self.assertEqual({asset['kind'] for asset in imported.manifest['assets']}, {'dialogue'})
        self.images.available = False
        with self.assertRaises(GameAssetError) as error:
            export_workspace(imported.root, self.root / "export", self.registry, self.formats, reserve_bytes=0)
        self.assertEqual(error.exception.code, "patch_unavailable")

    def test_full_scope_with_no_dialogue_members_still_preflights_dialogue_codec(self):
        self.inputs['scene.int'] = archive({'unrelated.bin': b'opaque'})
        imported = self.create()
        self.assertEqual({asset['kind'] for asset in imported.manifest['assets']}, {'image'})
        self.text.available = False
        with patch('scriptneko.game_assets.workspace._file_digest', side_effect=AssertionError('baseline read')):
            with self.assertRaises(GameAssetError) as error:
                export_workspace(imported.root, self.root / 'export', self.registry, self.formats, reserve_bytes=0)
        self.assertEqual(error.exception.code, 'patch_unavailable')
        self.assertFalse((self.root / 'export').exists())

    def test_explicit_dialogue_scope_does_not_require_image_codec_at_export(self):
        imported = self.create(import_kinds=['dialogue'])
        self.assertEqual(imported.manifest['import_kinds'], ['dialogue'])
        self.images.available = False
        exported = export_workspace(imported.root, self.root / 'export', self.registry, self.formats, reserve_bytes=0)
        self.assertEqual({source['name'] for source in imported.manifest['sources']}, set(self.inputs))
        for name, raw in self.inputs.items():
            self.assertEqual((exported.root / name).read_bytes(), raw)

    def test_removed_asset_records_do_not_narrow_the_recorded_full_scope(self):
        imported = self.create()
        path = imported.root / 'workspace.json'
        manifest = json.loads(path.read_text())
        manifest['assets'] = [asset for asset in manifest['assets'] if asset['kind'] == 'dialogue']
        path.write_text(json.dumps(manifest), encoding='utf-8')
        self.images.available = False
        with patch('scriptneko.game_assets.workspace._file_digest', side_effect=AssertionError('baseline read')):
            with self.assertRaises(GameAssetError) as error:
                export_workspace(imported.root, self.root / 'export', self.registry, self.formats, reserve_bytes=0)
        self.assertEqual(error.exception.code, 'patch_unavailable')
        self.assertFalse((self.root / 'export').exists())

    def test_historical_manifest_defaults_to_both_without_rewriting_its_data(self):
        self.inputs['image.int'] = archive({'unrelated.bin': b'opaque'})
        imported = self.create()
        path = imported.root / 'workspace.json'
        manifest = json.loads(path.read_text())
        del manifest['import_kinds']
        before = json.dumps(manifest).encode()
        path.write_bytes(before)
        validated, _ = validate_workspace_manifest(manifest)
        self.assertNotIn('import_kinds', validated)
        self.images.available = False
        with patch('scriptneko.game_assets.workspace._file_digest', side_effect=AssertionError('baseline read')):
            with self.assertRaises(GameAssetError) as error:
                export_workspace(imported.root, self.root / 'export', self.registry, self.formats, reserve_bytes=0)
        self.assertEqual(error.exception.code, 'patch_unavailable')
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.root / 'export').exists())

    def test_forged_or_noncanonical_manifest_scope_is_rejected(self):
        imported = self.create()
        for value in (None, [], True, 'image', ('dialogue',), ['image', 'dialogue'],
                      ['dialogue', 'dialogue'], ['other'], [1]):
            with self.subTest(value=value), self.assertRaises(GameAssetError) as error:
                validate_workspace_manifest(imported.manifest | {'import_kinds': value})
            self.assertEqual(error.exception.code, 'import_kinds')
        for value in (['dialogue'], ['image']):
            with self.subTest(value=value), self.assertRaises(GameAssetError) as error:
                validate_workspace_manifest(imported.manifest | {'import_kinds': value})
            self.assertEqual(error.exception.code, 'workspace')

    def test_archive_configuration_is_checked_before_reading_streams(self):
        source = self.profile.sources[0]
        self.profile = replace(self.profile, sources=(replace(source, archive=replace(source.archive, config={"edition": 2})),))
        self.inputs = {source.name: self.inputs[source.name]}
        with patch("scriptneko.game_assets.workspace._size", side_effect=AssertionError("stream access")):
            with self.assertRaises(GameAssetError) as error:
                inspect_sources(self.streams(), self.profile, self.registry, context=NativePackageContext("en", "pl"))
        self.assertEqual(error.exception.code, "patch_unavailable")

    def test_plugin_preflight_registration_requires_sdk_210_for_each_adapter_kind(self):
        from plugin_manager import PluginManager
        from scriptneko.sdk import PluginError
        folder = self.root / "plugins" / "fixture"
        folder.mkdir(parents=True)
        variants = (("ValidatedText", "formats", "format", "fixture:text"),
                    ("ValidatedArchive", "archive_codecs", "archive_codec", "fixture:archive"),
                    ("ValidatedImage", "image_codecs", "image_codec", "fixture:image"))
        for adapter, capability, registration, identity in variants:
            for minimum in ("2.9.0", "2.10.0"):
                with self.subTest(adapter=adapter, min_sdk=minimum):
                    manifest = {"id": "fixture", "name": "Fixture", "version": "1.0.0", "api_version": 2,
                                "min_sdk": minimum, "capabilities": [capability], capability: [identity]}
                    (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
                    (folder / "plugin.py").write_text(
                        f"from test_game_asset_config_preflight import {adapter}\n"
                        f"def setup(context):\n    context.register_{registration}({adapter}())\n", encoding="utf-8")
                    manager = PluginManager(folder.parent)
                    self.addCleanup(manager.shutdown)
                    if minimum == "2.9.0":
                        with self.assertRaises(PluginError):
                            manager.load("fixture")
                    else:
                        self.assertIn(identity, getattr(manager.load("fixture"), capability))


if __name__ == "__main__":
    unittest.main()
