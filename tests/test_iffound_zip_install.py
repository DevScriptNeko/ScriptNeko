"""Install both staged ZIPs under an isolated writable data root."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import importlib
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from scriptneko.adapters.plugin_packages import PluginPackagesAdapter
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetRule, GamePackage, GameProfile, NativeFile,
                            NativePackageContext, decode_png_rgba, encode_rgba_png)
from tests.iffound_fixtures import owned, member_bytes

STAGE = Path(__file__).resolve().parents[1] / "plugins"
ASSET, RESOURCE = "iffound_Data/resources.assets", "iffound_Data/resources.assets.resS"
PACKAGE = "vn_unity_container:iffound-en-stream-package"
FORMAT = "vn_unity_container:iffound-loca-en"


def zip_package(directory):
    data = BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
        for file in sorted(directory.rglob("*")):
            if file.is_file() and "__pycache__" not in file.parts and file.suffix != ".pyc":
                archive.writestr(file.relative_to(directory).as_posix(), file.read_bytes())
    return data.getvalue()


class Config:
    def __init__(self):
        self.lock = threading.RLock()
        self.value = {"PLUGINS": {}}
    def get_all(self):
        return deepcopy(self.value)
    def update(self, value):
        self.value.update(deepcopy(value))
        return True


class InstalledZipTests(unittest.TestCase):
    def test_isolated_install_provider_registration_and_host(self):
        with tempfile.TemporaryDirectory(prefix="owned-iffound-zip-") as folder:
            root = Path(folder)
            bundled = root / "empty-bundled"
            bundled.mkdir()
            config, formats, assets = Config(), FormatRegistry(), GameAssetRegistry()
            manager = PluginManager(bundled, config_getter=config.get_all, data_root=root / "user" / "data")
            adapter = PluginPackagesAdapter(manager, config, formats=formats, game_assets=assets)
            try:
                for name in ("vn_unity_container", "profile_if_found_en"):
                    preview = adapter.upload(1, BytesIO(zip_package(plugin_path(STAGE, name))))
                    result = adapter.install(1, preview["preview_id"])
                    self.assertEqual(result["plugin_id"], name)
                    self.assertFalse(result["enabled"])
                    self.assertFalse(config.value["PLUGINS"][name]["enabled"])
                self.assertEqual(manager.root, bundled.resolve())
                self.assertTrue((manager.install_root / "vn_unity_container" / "iffound_package.py").is_file())
                for name in config.value["PLUGINS"]:
                    config.value["PLUGINS"][name]["enabled"] = True
                unity = manager.load("vn_unity_container")
                selected = manager.load("profile_if_found_en")
                self.assertIn(PACKAGE, unity.package_codecs)
                self.assertIn(FORMAT, unity.formats)
                self.assertTrue(type(unity.package_codecs[PACKAGE]).__module__.startswith(manager.namespace + "_vn_unity_container"))
                module_prefix = type(unity.package_codecs[PACKAGE]).__module__.rsplit('.', 1)[0]
                opaque = importlib.import_module(module_prefix + '.iffound_stream_native').OPAQUE_OBJECTS
                self.enterContext(patch.dict(opaque, {}, clear=True))
                profile_data = next(iter(selected.game_profiles.values()))
                self.assertIn("incomplete", profile_data.description.lower())
                self.assertIn("existing EN game slot", profile_data.description)
                for path in (manager.install_root / "vn_unity_container").glob("iffound*.py"):
                    self.assertNotIn("plugins.vn_unity_container", path.read_text(encoding="utf8"))
                asset, resource = owned()
                group = GamePackage(ASSET, CodecRef(PACKAGE, "1.0.0", {"variant": "if-found-en-2019-3-stream-pair-v1"}),
                    (NativeFile(ASSET, sha256(asset).hexdigest()), NativeFile(RESOURCE, sha256(resource).hexdigest())),
                    (GameAssetRule("dialogue/*.loca", "dialogue", CodecRef(FORMAT, "1.0.0", {"variant": "unity-2019-3-locadata-en-v1"})),
                     GameAssetRule("class-28/*.texture2d", "image", CodecRef("vn_unity_container:texture2d-raw", "1.0.0",
                         {"variant": "texture2d-raw-player-inline-v1", "unity_version": "2019.3.13f1"}))))
                profile = GameProfile("owned:zip", "1.0.0", "Owned", "Unity", "Owned", (group,))
                work = create_workspace({ASSET: BytesIO(asset), RESOURCE: BytesIO(resource)}, profile,
                                        root / "work", assets, formats, context=NativePackageContext("en", "pl"), reserve_bytes=0)
                doc = next(a for a in work.manifest["assets"] if a["kind"] == "dialogue")
                img = next(a for a in work.manifest["assets"] if a["kind"] == "image")
                original = (work.root / doc["document_path"]).read_bytes()
                parsed = formats.parse(FORMAT, original, {"variant": "unity-2019-3-locadata-en-v1"})
                text = formats.render(parsed, {parsed.units[0].key: "Owned text"}, {"variant": "unity-2019-3-locadata-en-v1"})
                frame = img["frames"][0]
                w, h, pixels = decode_png_rgba((work.root / frame["image_path"]).read_bytes())
                changed = bytearray(pixels); changed[0] ^= 1
                out = export_workspace(work.root, root / "out", assets, formats,
                    document_replacements={doc["document_path"]: text},
                    image_replacements={frame["image_path"]: encode_rgba_png(w, h, bytes(changed))}, reserve_bytes=0)
                new_asset = (out.root / ASSET).read_bytes()
                self.assertEqual(member_bytes(new_asset, 695), text)
                self.assertEqual(member_bytes(new_asset, 696), member_bytes(asset, 696))
                self.assertTrue((out.root / RESOURCE).read_bytes().startswith(resource))
                self.assertGreater(len((out.root / RESOURCE).read_bytes()), len(resource))
            finally:
                adapter.close()
                manager.shutdown()


if __name__ == "__main__":
    unittest.main()
