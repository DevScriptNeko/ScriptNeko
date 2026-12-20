"""GPL-3.0-only. Static profile metadata; no game resources or private receipts."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_hypack.plugin import setup
from scriptneko.sdk import PluginContext, profile_to_dict
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "profile_symphonic_rain_graphics"


class HyPackProfileTests(unittest.TestCase):
    def test_exact_inert_gpl_catalog_contract_and_finite_source_rules(self):
        folder = plugin_path(ROOT / "plugins", PACKAGE)
        self.assertEqual({p.name for p in folder.iterdir()}, {"plugin.json", "profiles.json", "profile-catalog.json", "README.md", "LICENSE"})
        manifest = json.loads((folder / "plugin.json").read_text("utf-8"))
        validate_manifest(manifest)
        self.assertEqual((manifest["api_version"], manifest["min_sdk"], manifest["enabled_by_default"]), (2, "2.20.0", False))
        self.assertEqual(manifest["capabilities"], ["game_profiles"])
        self.assertNotIn("entrypoint", manifest)
        self.assertNotIn("dependencies", manifest)
        self.assertEqual((folder / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
        profile, = read_profile_bundle(folder, manifest)
        schema = Draft202012Validator(json.loads((ROOT / "schemas/game-profile-v1.schema.json").read_text("utf-8")))
        schema.validate(profile_to_dict(profile))
        self.assertEqual(len(profile.sources), 37)
        self.assertIsNone(profile.vndb_id)
        header = read_profile_catalog({"path": folder, "manifest": manifest})[profile.profile_id]
        self.assertEqual({k: header[k] for k in HEADER_FIELDS}, {k: getattr(profile, k) for k in HEADER_FIELDS})
        self.assertEqual((header["platform"], header["distribution"]), ("windows", "steam"))
        context = PluginContext("vn_hypack")
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        self.assertEqual(profile_capabilities(profile, assets, formats), {"read": True, "write": True, "reason": None})
        for source in profile.sources:
            self.assertEqual(source.archive.codec_id, "vn_hypack:hypack")
            self.assertEqual(source.archive.version, "1.0.0")
            self.assertEqual(dict(source.archive.config), {"variant": "hypack-300-raw-crc16-v1"})
            self.assertRegex(source.sha256, "^[a-f0-9]{64}$")
            self.assertNotEqual(source.name, "EvSE.pak")
            self.assertEqual(len(source.rules), 1)
            rule = source.rules[0]
            self.assertIn(rule.pattern, ("*.png", "*.[pP][nN][gG]"))
            self.assertEqual((rule.kind, rule.codec.codec_id, rule.codec.version), ("image", "vn_hypack:raster", "1.0.0"))
            self.assertEqual(dict(rule.codec.config), {"format": "png"})
        self.assertIn("1460", (folder / "README.md").read_text("utf-8"))

    def test_isolated_engine_and_data_only_profile_registration(self):
        with tempfile.TemporaryDirectory(prefix="owned-hypack-profile-") as temporary:
            root = Path(temporary)
            collection = root / "plugins"
            collection.mkdir()
            for package in ("vn_hypack", PACKAGE):
                shutil.copytree(plugin_path(ROOT / "plugins", package), collection / package, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            manager = PluginManager(collection, config_getter=lambda: {}, data_root=root / "isolated-data")
            try:
                self.assertFalse(manager.discovery_errors)
                self.assertEqual(set(manager.records), {"vn_hypack", PACKAGE})
                self.assertIn("vn_hypack:hypack", manager.load("vn_hypack").archive_codecs)
                self.assertEqual(len(manager.load(PACKAGE).game_profiles), 1)
            finally:
                self.assertEqual(manager.shutdown(), [])


if __name__ == "__main__": unittest.main()
