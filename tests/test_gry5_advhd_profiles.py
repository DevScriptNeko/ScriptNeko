"""GPL-3.0-only. Static recipes and generated WillV2 fixtures; no game reads."""
from fnmatch import fnmatchcase
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_advhd_plain.plugin import setup
from scriptneko.sdk import (PluginContext, GameProfile, GameSource, NativePackageContext,
    profile_to_dict, decode_png_rgba, encode_rgba_png)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, profile_capabilities
from scriptneko.game_patches.delta import encode, decode

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {"profile_imhhw_graphics": (8, "326480"), "profile_a_sky_full_of_stars_graphics": (9, "745960")}


def current(package):
    folder = plugin_path(ROOT / "plugins", package)
    manifest = json.loads((folder / "plugin.json").read_text("utf-8"))
    profile, = read_profile_bundle(folder, manifest)
    return folder, manifest, profile


def owned_native():
    entries = [("owned.png", encode_rgba_png(2, 2, b"\x10\x20\x30\xff" * 4)), ("opaque.pna", b"OWNED OPAQUE BYTES")]
    directory, body = bytearray(), bytearray()
    for name, data in entries:
        directory.extend(struct.pack("<II", len(data), len(body)) + name.encode("utf-16le") + b"\0\0")
        body.extend(data)
    return struct.pack("<II", len(entries), len(directory)) + bytes(directory + body), 8 + len(directory)


class AdvHDProfileTests(unittest.TestCase):
    def test_inert_gpl_canonical_profiles_catalogs_exact_plain_png_refs(self):
        schema = Draft202012Validator(json.loads((ROOT / "schemas/game-profile-v1.schema.json").read_text("utf-8")))
        context = PluginContext("vn_advhd_plain")
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        for package, (sources, appid) in PACKAGES.items():
            folder, manifest, profile = current(package)
            self.assertEqual({p.name for p in folder.iterdir()}, {"plugin.json", "profiles.json", "profile-catalog.json", "README.md", "LICENSE"})
            validate_manifest(manifest)
            self.assertEqual((manifest["api_version"], manifest["min_sdk"], manifest["enabled_by_default"]), (2, "2.20.0", False))
            self.assertEqual(manifest["capabilities"], ["game_profiles"])
            self.assertNotIn("entrypoint", manifest)
            self.assertNotIn("dependencies", manifest)
            self.assertEqual((folder / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
            schema.validate(profile_to_dict(profile))
            self.assertEqual(len(profile.sources), sources)
            self.assertIsNone(profile.vndb_id)
            self.assertIn(appid, profile.edition)
            header = read_profile_catalog({"path": folder, "manifest": manifest})[profile.profile_id]
            self.assertEqual({k: header[k] for k in HEADER_FIELDS}, {k: getattr(profile, k) for k in HEADER_FIELDS})
            self.assertEqual((header["platform"], header["distribution"]), ("windows", "steam"))
            self.assertEqual(profile_capabilities(profile, assets, formats), {"read": True, "write": True, "reason": None})
            for source in profile.sources:
                self.assertRegex(source.sha256, "^[a-f0-9]{64}$")
                self.assertEqual(source.archive.version, "1.0.0")
                if source.archive.codec_id == "vn_advhd_plain:will-v2-pnap":
                    self.assertEqual(dict(source.archive.config), {"variant": "will-v2-pnap-utf16le-v1"})
                else:
                    self.assertEqual(source.archive.codec_id, "vn_advhd_plain:will-v2")
                    self.assertEqual(dict(source.archive.config), {"variant": "will-v2-raw-utf16le-v1"})
                for rule in source.rules:
                    self.assertNotEqual(rule.pattern, "*")
                    self.assertEqual((rule.kind, rule.codec.version), ("image", "1.0.0"))
                    if rule.codec.codec_id == "vn_advhd_plain:pnap":
                        self.assertEqual(dict(rule.codec.config), {"variant": "pnap-rgba8-premultiplied-layers-v1"})
                    else:
                        self.assertEqual(rule.codec.codec_id, "vn_advhd_plain:raster")
                        self.assertEqual(dict(rule.codec.config), {"format": "png"})
            mos = ("AGE_10_001S.MOS", "AGE_10_002S.MOS")
            if package == "profile_imhhw_graphics":
                source = next(s for s in profile.sources if s.name == "CHIP2.arc")
                self.assertTrue(all(any(fnmatchcase(name, r.pattern) for r in source.rules) for name in mos))
            else:
                sources = {s.name for s in profile.sources for r in s.rules if fnmatchcase("opaque.MOS", r.pattern)}
                self.assertEqual(sources, {"Chip3A.arc", "Chip4.arc"})

    def test_isolated_engine_and_both_data_packages_register(self):
        with tempfile.TemporaryDirectory(prefix="owned-advhd-profile-") as temporary:
            root = Path(temporary)
            collection = root / "plugins"
            collection.mkdir()
            for package in ("vn_advhd_plain", *PACKAGES):
                shutil.copytree(plugin_path(ROOT / "plugins", package), collection / package, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            manager = PluginManager(collection, config_getter=lambda: {}, data_root=root / "isolated-data")
            try:
                self.assertFalse(manager.discovery_errors)
                self.assertEqual(set(manager.records), {"vn_advhd_plain", *PACKAGES})
                self.assertIn("vn_advhd_plain:will-v2", manager.load("vn_advhd_plain").archive_codecs)
                for package in PACKAGES: self.assertEqual(len(manager.load(package).game_profiles), 1)
            finally:
                self.assertEqual(manager.shutdown(), [])

    def test_owned_profile_contracts_host_noop_edit_opaque_reimport_delta(self):
        context = PluginContext("vn_advhd_plain")
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        raw, base = owned_native()
        for package in PACKAGES:
            _folder, _manifest, actual = current(package)
            source = next(s for s in actual.sources if s.name in ("CHIP4.arc", "SysGraphic.arc"))
            def profile(pin):
                return GameProfile("owned:advhd-profile-contract", "1.0.0", "Owned profile fixture", actual.engine, "Generated bytes only",
                    (GameSource(source.name, source.archive, tuple(r for r in source.rules if fnmatchcase("owned.png", r.pattern)), pin),))
            with tempfile.TemporaryDirectory(prefix="owned-advhd-contract-") as temporary, patch("socket.create_connection", side_effect=AssertionError("No network")), patch("requests.sessions.Session.request", side_effect=AssertionError("No providers")):
                root = Path(temporary)
                workspace = create_workspace({source.name: BytesIO(raw)}, profile(sha256(raw).hexdigest()), root / "work", assets, formats,
                    context=NativePackageContext("und", "und"), reserve_bytes=0)
                self.assertEqual(len(workspace.manifest["assets"]), 1)
                noop = export_workspace(workspace.root, root / "noop", assets, formats, reserve_bytes=0)
                self.assertEqual((noop.root / source.name).read_bytes(), raw)
                frame = workspace.manifest["assets"][0]["frames"][0]
                width, height, pixels = decode_png_rgba((workspace.root / frame["image_path"]).read_bytes())
                changed = bytes([pixels[0] ^ 1]) + pixels[1:]
                exported = export_workspace(workspace.root, root / "edited", assets, formats,
                    image_replacements={frame["image_path"]: encode_rgba_png(width, height, changed)}, reserve_bytes=0)
                built = (exported.root / source.name).read_bytes()
                self.assertEqual(built[base:len(raw)], raw[base:])
                fresh = create_workspace({source.name: BytesIO(built)}, profile(sha256(built).hexdigest()), root / "fresh", assets, formats,
                    context=NativePackageContext("und", "und"), reserve_bytes=0)
                current_frame = fresh.manifest["assets"][0]["frames"][0]
                self.assertEqual(decode_png_rgba((fresh.root / current_frame["image_path"]).read_bytes())[2], changed)
                delta, applied = BytesIO(), BytesIO()
                encode(BytesIO(raw), BytesIO(built), delta, original_size=len(raw), output_size=len(built))
                decode(BytesIO(raw), BytesIO(delta.getvalue()), applied, original_size=len(raw), output_size=len(built))
                self.assertEqual(applied.getvalue(), built)


if __name__ == "__main__": unittest.main()
