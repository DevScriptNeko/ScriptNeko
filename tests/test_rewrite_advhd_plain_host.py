"""GPL-3.0-only. Public host/delta from generated archives; no native resources."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_advhd_plain.plugin import setup
from plugins.vn_advhd_plain.archive import CONFIG
from scriptneko.sdk import (PluginContext, GameProfile, GameSource, GameAssetRule, CodecRef,
    NativePackageContext, decode_png_rgba, encode_rgba_png)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from tests.test_rewrite_advhd_plain import fixture, records

ROOT = Path(__file__).resolve().parents[1]


class WillV2HostTests(unittest.TestCase):
    def test_generated_host_noop_pixel_export_reimport_opaque_and_delta(self):
        context = PluginContext("vn_advhd_plain")
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        png = encode_rgba_png(2, 2, b"\x10\x20\x30\xff" * 4)
        raw = fixture([("owned.MOS", png), ("opaque.pna", b"PNAP opaque bytes"), ("script.ws2", b"opaque script")])
        def profile(digest):
            return GameProfile("owned:advhd-host", "1.0.0", "Owned fixture", "WillV2", "Generated only",
                (GameSource("Graphic.arc", CodecRef("vn_advhd_plain:will-v2", "1.0.0", dict(CONFIG)),
                    (GameAssetRule("owned.MOS", "image", CodecRef("vn_advhd_plain:raster", "1.0.0", {"format": "png"})),), digest),))
        with tempfile.TemporaryDirectory(prefix="owned-advhd-host-") as temporary, patch("socket.create_connection", side_effect=AssertionError("No network")), patch("requests.sessions.Session.request", side_effect=AssertionError("No providers")):
            root = Path(temporary)
            imported = create_workspace({"Graphic.arc": BytesIO(raw)}, profile(sha256(raw).hexdigest()), root / "work", assets, formats,
                context=NativePackageContext("und", "und"), reserve_bytes=0)
            self.assertEqual(len(imported.manifest["assets"]), 1)
            noop = export_workspace(imported.root, root / "noop", assets, formats, reserve_bytes=0)
            self.assertEqual((noop.root / "Graphic.arc").read_bytes(), raw)
            frame = imported.manifest["assets"][0]["frames"][0]
            width, height, actual = decode_png_rgba((imported.root / frame["image_path"]).read_bytes())
            changed = bytes([actual[0] ^ 1]) + actual[1:]
            exported = export_workspace(imported.root, root / "changed", assets, formats,
                image_replacements={frame["image_path"]: encode_rgba_png(width, height, changed)}, reserve_bytes=0)
            built = (exported.root / "Graphic.arc").read_bytes()
            old_records, new_records = records(raw), records(built)
            self.assertEqual(old_records[1:], new_records[1:])
            base = old_records[0][2]
            self.assertEqual(built[base:len(raw)], raw[base:])
            fresh = create_workspace({"Graphic.arc": BytesIO(built)}, profile(sha256(built).hexdigest()), root / "reimport", assets, formats,
                context=NativePackageContext("und", "und"), reserve_bytes=0)
            current = fresh.manifest["assets"][0]["frames"][0]
            self.assertEqual(decode_png_rgba((fresh.root / current["image_path"]).read_bytes())[2], changed)
            delta, applied = BytesIO(), BytesIO()
            encode(BytesIO(raw), BytesIO(built), delta, original_size=len(raw), output_size=len(built))
            decode(BytesIO(raw), BytesIO(delta.getvalue()), applied, original_size=len(raw), output_size=len(built))
            self.assertEqual(applied.getvalue(), built)

    def test_isolated_engine_manifest_registration_and_gpl(self):
        folder = ROOT / "plugins/engines/vn_advhd_plain"
        manifest = json.loads((folder / "plugin.json").read_text("utf-8"))
        validate_manifest(manifest)
        self.assertEqual((manifest["version"], manifest["api_version"], manifest["min_sdk"], manifest["enabled_by_default"]),
                         ("1.1.0", 2, "2.20.0", False))
        self.assertEqual((folder / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
        with tempfile.TemporaryDirectory(prefix="owned-advhd-plugin-") as temporary:
            root = Path(temporary)
            collection = root / "plugins"
            collection.mkdir()
            shutil.copytree(folder, collection / "vn_advhd_plain", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            manager = PluginManager(collection, config_getter=lambda: {}, data_root=root / "isolated-data")
            try:
                self.assertFalse(manager.discovery_errors)
                self.assertEqual(set(manager.records), {"vn_advhd_plain"})
                loaded = manager.load("vn_advhd_plain")
                self.assertEqual(set(loaded.archive_codecs), {"vn_advhd_plain:will-v2", "vn_advhd_plain:will-v2-pnap", "vn_advhd_plain:wings-grouped-pnap"})
                self.assertEqual(set(loaded.image_codecs), {"vn_advhd_plain:raster", "vn_advhd_plain:pnap"})
                self.assertFalse(loaded.game_profiles)
            finally:
                self.assertEqual(manager.shutdown(), [])


if __name__ == "__main__": unittest.main()
