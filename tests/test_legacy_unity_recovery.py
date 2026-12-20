# SPDX-License-Identifier: GPL-3.0-only
"""Standalone synthetic tests. No game files or Steam installation are required."""

from pathlib import Path
import json
import struct
import unittest
from dataclasses import replace
from plugins.vn_gnosia_tables import plugin as gn
from plugins.vn_paranormasight_stream import plugin as para
from scriptneko.sdk import FormatError, GameAssetError, PluginContext, profile_from_dict
from plugin_manifest import validate_manifest


def string(value):
    block = value.encode("utf8")
    return struct.pack("<I", len(block)) + block + bytes(-len(block) % 4)


def sample(en="Hello {0}\\nAgain", ja="ja", zh="zh", key="first", script=99):
    head = struct.pack("<iqIiq", 0, 0, 1, 1, script) + string("ExampleText")
    return (
        head
        + struct.pack("<I", 1)
        + string(key)
        + struct.pack("<II", 2, 3)
        + string(ja)
        + string(en)
        + string(zh)
        + struct.pack("<I", 3)
        + string("keep")
        + string("")
        + string("keep-zh")
    )


class EnglishTest(unittest.TestCase):
    def setUp(self):
        self.ad = gn.English()
        self.cfg = {"variant": gn.SCHEMA}
        self.doc = self.ad.parse(sample(), self.cfg)
        self.key = self.doc.units[0].key

    def test_exact_middle_column_and_no_actor_inference(self):
        self.assertEqual(len(self.doc.units), 1)
        self.assertIsNone(self.doc.units[0].speaker)
        self.assertEqual(self.ad.render(self.doc, {}, self.cfg), sample())
        target = "Witaj {0}\\nPonownie \u017c\u00f3\u0142w"
        updated = self.ad.render(self.doc, {self.key: target}, self.cfg)
        self.assertEqual(updated, sample(en=target))
        self.assertEqual(self.ad.parse(updated, self.cfg).units[0].source, target)
        gn.Package().validate_text_replacement(None, sample(), updated)

    def test_reject_foreign_language_structural_and_identifier_changes(self):
        for other in (
            sample(ja="other"),
            sample(zh="other"),
            sample(key="other"),
            sample(script=579),
            sample() + b"\0",
            sample()[:-1],
            sample().replace(b"keep-zh", b"damaged"),
        ):
            with self.subTest(other=len(other)), self.assertRaises(GameAssetError):
                gn.Package().validate_text_replacement(None, sample(), other)

    def test_format_guards(self):
        for val in (
            "",
            " ",
            "prefix {1}\\n",
            "broken {0}",
            "incorrect\\n{0}",
            "{0}\\n\0",
            "{0}\\n" + ("a" * 4096),
            "{0}\\n\ud800",
        ):
            with self.assertRaises(FormatError):
                self.ad.render(self.doc, {self.key: val}, self.cfg)
        with self.assertRaises(FormatError):
            self.ad.render(self.doc, {"unrelated": "new"}, self.cfg)
        with self.assertRaises(FormatError):
            self.ad.render(replace(self.doc, units=()), {}, self.cfg)

    def test_reject_bad_extent_and_alignment(self):
        for value in (
            sample(script=999),
            sample()[:-3],
            sample() + b"X",
            sample().replace(b"ja\0\0", b"ja\xff\0"),
            sample().replace(b"\x02\0\0\0ja", b"\xff\xff\xff\xffja"),
        ):
            with self.assertRaises(FormatError):
                self.ad.parse(value, self.cfg)


class PackageTests(unittest.TestCase):
    def test_profile_discovery_and_isolation(self):
        for app, folder, provider, module, fmt in [
            ("1608290", "english-tables", "vn_gnosia_tables", gn, "I"),
            ("2106840", "streamed-graphics", "vn_paranormasight_stream", para, "Q"),
        ]:
            root = Path(__file__).resolve().parents[1] / "plugins"
            game = next((root / "games").glob(f"steam-{app}-*")) / folder
            manifest = json.loads((game / "plugin.json").read_bytes())
            descriptor = json.loads(
                (root / "engines" / provider / "plugin.json").read_bytes()
            )
            for m in (manifest, descriptor):
                validate_manifest(m)
                self.assertFalse(m["enabled_by_default"])
            entries = json.loads((game / "profiles.json").read_bytes())["profiles"]
            if app == "1608290":
                namespace = "profile_gnosia_tables"
                variants = [
                    ("windows-20264817-en", "1.0.0", ("en",), "textures-and-text"),
                    ("windows-20264817-en-fixed-speakers", "1.1.0", ("en",), "textures-and-text"),
                    ("windows-20264817-en-local-art", "1.2.0", ("en",), "player"),
                ]
            else:
                namespace = "profile_paranormasight_stream"
                variants = [("windows-20284335", "1.0.0", None, "textures")]
                for suffix, version, codec in [
                    ("", "1.1.0", "textures"),
                    ("-all", "1.2.0", "honjo-outer-unity2021-textures"),
                ]:
                    for locale in ("en", "ja", "zh-Hans", "zh-Hant"):
                        variants.append((f"honjo-{locale.lower()}{suffix}", version, (locale,), codec))
            profiles = [profile_from_dict(row) for row in entries]
            self.assertEqual(manifest["id"], namespace)
            self.assertEqual(manifest["game_profiles"], [profile.profile_id for profile in profiles])
            self.assertEqual(
                [(p.profile_id, p.version, p.source_locales) for p in profiles],
                [(f"{namespace}:{key}", version, languages) for key, version, languages, _ in variants],
            )
            old = json.loads((game.parent / "graphics" / "profiles.json").read_bytes())[
                "profiles"
            ][0]
            original = old["sources"][0]
            self.assertEqual(entries[0]["sources"][0]["name"], original["name"])
            ctx = PluginContext(provider)
            module.setup(ctx)
            for entry, (_, _, _, codec) in zip(entries, variants, strict=True):
                with self.subTest(profile=entry["profile_id"]):
                    self.assertNotEqual(entry["profile_id"], old["profile_id"])
                    # Honjo profiles put the dialogue package before sharedassets0.
                    shared = [s for s in entry["sources"] if s["name"] == original["name"]]
                    self.assertEqual([s["files"] for s in shared], [original["files"]])
                    spec = shared[0]["package"]
                    self.assertEqual(spec["codec_id"], f"{provider}:{codec}")
                    package = ctx.package_codecs[spec["codec_id"]]
                    if codec != "honjo-outer-unity2021-textures":
                        self.assertEqual(fmt, package.offset_format)
                    package.validate_config(spec["config"])
                    for change in (
                        {"unity_version": "2020.1.1f1"},
                        {"asset_file": "other.assets"},
                        {"resource_files": []},
                        {"resource_aliases": {}},
                    ):
                        with self.assertRaises(GameAssetError):
                            package.validate_config(dict(spec["config"], **change))
