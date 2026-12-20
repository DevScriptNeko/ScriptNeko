"""Capability preflight deduplicates only within one invocation."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugin_manager import PluginManager
from scriptneko.formats import FormatError, FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.sdk import (
    CodecRef,
    GameAssetError,
    GameAssetRule,
    GamePackage,
    GameProfile,
    GameSource,
    NativeFile,
)
from test_game_asset_workspace import ArchiveCodec, ImageCodec, TextCodec
from test_game_asset_packages import Package


class CountingArchive(ArchiveCodec):
    def __init__(self):
        self.calls = []

    def validate_config(self, config):
        self.calls.append(config)
        if config.get("invalid"):
            raise GameAssetError("archive_variant", "Archive variant unavailable")


class CountingPackage(Package):
    def __init__(self):
        self.calls = []

    validate_config = CountingArchive.validate_config


class CountingImage(ImageCodec):
    def __init__(self):
        self.calls = []

    def validate_config(self, config):
        self.calls.append(config)
        if config.get("invalid"):
            raise GameAssetError("image_variant", "Image variant unavailable")


class CountingText(TextCodec):
    def __init__(self):
        self.calls = []

    def validate_config(self, config):
        self.calls.append(config)
        if config.get("invalid"):
            raise FormatError(
                "text_variant", "Text variant unavailable", self.format_id
            )


def profile(*sources):
    return GameProfile("fixture:game", "1.0.0", "Game", "Engine", "Edition", sources)


def source(name, *, archive_config=None, text_config=None):
    return GameSource(
        name,
        CodecRef("fixture:archive", "1.0.0", archive_config or {}),
        (
            GameAssetRule(
                "*.cst",
                "dialogue",
                CodecRef("fixture:text", "1.0.0", text_config or {}),
            ),
            GameAssetRule(
                "*.png", "image", CodecRef("fixture:image", "1.0.0", {"format": "png"})
            ),
            GameAssetRule(
                "*.webp",
                "image",
                CodecRef("fixture:image", "1.0.0", {"format": "webp"}),
            ),
        ),
    )


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        self.archive, self.image, self.text = (
            CountingArchive(),
            CountingImage(),
            CountingText(),
        )
        self.assets.register_archive_codec(self.archive)
        self.assets.register_image_codec(self.image)
        self.formats.register(self.text)

    def check(self, value, **kwargs):
        return profile_capabilities(value, self.assets, self.formats, **kwargs)

    def test_equal_nested_configs_validate_once_and_metadata_resolves_once(self):
        value = profile(
            source("a.bin", text_config={"nested": {"a": [1, True], "b": "x"}}),
            source("b.bin", text_config={"nested": {"b": "x", "a": [1, True]}}),
        )
        with (
            patch.object(
                self.assets, "get_archive_codec", wraps=self.assets.get_archive_codec
            ) as archives,
            patch.object(
                self.assets, "get_image_codec", wraps=self.assets.get_image_codec
            ) as images,
            patch.object(self.formats, "get", wraps=self.formats.get) as formats,
        ):
            self.assertEqual(
                self.check(value), {"read": True, "write": True, "reason": None}
            )
        archives.assert_called_once_with("fixture:archive", "1.0.0")
        images.assert_called_once_with("fixture:image", "1.0.0")
        formats.assert_called_once_with("fixture:text")
        self.assertEqual(self.archive.calls, [{}])
        self.assertEqual(self.text.calls, [{"nested": {"a": [1, True], "b": "x"}}])
        self.assertEqual(self.image.calls, [{"format": "png"}, {"format": "webp"}])
        self.assertTrue(self.check(value)["read"])
        self.assertEqual(len(self.archive.calls), 2, "a later call must validate again")
        self.assertEqual(len(self.text.calls), 2)
        self.assertEqual(len(self.image.calls), 4)

    def test_distinct_later_bad_config_is_never_hidden_for_any_kind(self):
        first = source("a.bin")
        for kind, expected in (
            ("archive", "archive_variant"),
            ("image", "image_variant"),
            ("dialogue", "text_variant"),
        ):
            later = source("b.bin")
            if kind == "archive":
                later = replace(
                    later, archive=replace(later.archive, config={"invalid": True})
                )
            else:
                later = replace(
                    later,
                    rules=later.rules
                    + (
                        GameAssetRule(
                            "*.bad",
                            kind,
                            CodecRef(
                                "fixture:image" if kind == "image" else "fixture:text",
                                "1.0.0",
                                {"invalid": True},
                            ),
                        ),
                    ),
                )
            with self.subTest(kind=kind):
                self.assertEqual(
                    self.check(profile(first, later)),
                    {"read": False, "write": False, "reason": expected},
                )

    def test_json_scalar_types_and_native_member_names_remain_distinct(self):
        sources = tuple(
            GameSource(
                f"{index}.bin",
                CodecRef("fixture:archive", "1.0.0", {"member_name": f"{index}.png"}),
                (
                    GameAssetRule(
                        "*.png",
                        "image",
                        CodecRef("fixture:image", "1.0.0", {"value": value}),
                    ),
                ),
            )
            for index, value in enumerate((True, 1, "1"))
        )
        self.assertTrue(self.check(profile(*sources))["read"])
        self.assertEqual(
            [item["member_name"] for item in self.archive.calls],
            ["0.png", "1.png", "2.png"],
        )
        self.assertEqual(
            [type(item["value"]) for item in self.image.calls], [bool, int, str]
        )

    def test_readonly_never_short_circuits_a_later_bad_configuration(self):
        self.archive.can_write = False
        first = source("a.bin")
        self.assertEqual(
            self.check(profile(first)),
            {"read": True, "write": False, "reason": "read_only"},
        )
        later = source("b.bin", text_config={"invalid": True})
        self.assertEqual(
            self.check(profile(first, later)),
            {"read": False, "write": False, "reason": "text_variant"},
        )

    def test_same_identity_is_separate_for_archive_package_image_and_dialogue(self):
        shared = "fixture:shared"
        self.archive.codec_id = self.image.codec_id = self.text.format_id = shared
        package = CountingPackage()
        package.codec_id, package.can_write = shared, False
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        self.assets.register_archive_codec(self.archive)
        self.assets.register_package_codec(package)
        self.assets.register_image_codec(self.image)
        self.formats.register(self.text)
        ref = CodecRef(shared, "1.0.0")
        rules = (
            GameAssetRule("*.png", "image", ref),
            GameAssetRule("*.cst", "dialogue", ref),
        )
        value = profile(
            GameSource("a.bin", ref, rules),
            GamePackage(
                "index.bin",
                ref,
                (NativeFile("index.bin"), NativeFile("payload.bin")),
                rules,
            ),
        )
        self.assertEqual(
            self.check(value), {"read": True, "write": False, "reason": "read_only"}
        )
        for adapter in (self.archive, package, self.image, self.text):
            self.assertEqual(adapter.calls, [{}])
        package.calls.clear()
        self.assertEqual(
            self.check(value, selected_sources=("a.bin",)),
            {"read": True, "write": True, "reason": None},
        )
        self.assertEqual(package.calls, [])
        with self.assertRaises(GameAssetError) as caught:
            self.check(value, selected_sources=("index.bin",))
        self.assertEqual(caught.exception.code, "package_incomplete")

    def test_later_different_version_is_not_satisfied_by_a_previous_pin(self):
        first = source("a.bin")
        for kind in ("archive", "image", "dialogue"):
            later = source("b.bin")
            if kind == "archive":
                later = replace(later, archive=replace(later.archive, version="2.0.0"))
            else:
                index = 0 if kind == "dialogue" else 1
                rules = list(later.rules)
                rules[index] = replace(
                    rules[index], codec=replace(rules[index].codec, version="2.0.0")
                )
                later = replace(later, rules=tuple(rules))
            with self.subTest(kind=kind):
                self.assertEqual(
                    self.check(profile(first, later)),
                    {"read": False, "write": False, "reason": "version"},
                )

    def test_managed_disable_and_reloaded_adapters_are_visible_on_the_next_call(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "fixture"
            folder.mkdir()
            manifest = {
                "id": "fixture",
                "name": "Fixture",
                "version": "1.0.0",
                "api_version": 2,
                "min_sdk": "2.10.0",
                "enabled_by_default": True,
                "capabilities": ["formats", "archive_codecs", "image_codecs"],
                "formats": ["fixture:text"],
                "archive_codecs": ["fixture:archive"],
                "image_codecs": ["fixture:image"],
            }
            (folder / "plugin.json").write_text(json.dumps(manifest), encoding="utf8")
            (folder / "plugin.py").write_text(
                "from test_game_asset_capabilities import CountingArchive, CountingImage, CountingText\n"
                "def setup(context):\n"
                "    context.register_archive_codec(CountingArchive())\n"
                "    context.register_image_codec(CountingImage())\n"
                "    context.register_format(CountingText())\n",
                encoding="utf8",
            )
            config = {}
            manager = PluginManager(directory, config_getter=lambda: config)
            try:
                self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
                manager.register_game_assets(self.assets)
                manager.register_formats(self.formats)
                value = profile(source("a.bin"), source("b.bin"))
                self.assertTrue(self.check(value)["read"])
                config["PLUGINS"] = {"fixture": {"enabled": False}}
                self.assertEqual(
                    self.check(value),
                    {"read": False, "write": False, "reason": "plugin_unavailable"},
                )
                config["PLUGINS"]["fixture"]["enabled"] = True
                context = manager.load("fixture")
                replacement = CountingImage()
                replacement.version = "2.0.0"
                context.image_codecs[replacement.codec_id] = replacement
                self.assertEqual(
                    self.check(value),
                    {"read": False, "write": False, "reason": "version"},
                )
                replacement.version = "1.0.0"
                self.assertTrue(self.check(value)["read"])
            finally:
                manager.shutdown()


if __name__ == "__main__":
    unittest.main()
