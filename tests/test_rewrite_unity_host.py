"""GPL-3.0-only. Owned combined host/delta fixture; no game inputs."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.sdk import (GameAssetError, PluginContext, GameProfile, GameSource, GamePackage, NativeFile,
    GameAssetRule, CodecRef, NativePackageContext, encode_rgba_png)
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace, profile_capabilities
from scriptneko.game_patches.delta import encode, decode
from plugins.vn_unity_container.plugin import setup
from plugins.vn_unity_container.texture_package import VARIANT as PACKAGE
from plugins.vn_unity_container.texture import VARIANT as IMAGE
from plugins.vn_unity_container.bundle_textures import VARIANT as BUNDLE
from plugins.vn_unity_container.csv_literals import VARIANT as CSV
from test_rewrite_unity_serialized import fixture, texture
from test_rewrite_unity_native_bundle import bundle


class UnityHostTests(unittest.TestCase):
    def test_combined_package_bundle_csv_host_noop_edits_and_shared_delta(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("No network")))
        self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError("No provider")))
        context = PluginContext("vn_unity_container")
        setup(context)
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for codec in context.package_codecs.values():
            assets.register_package_codec(codec)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        for adapter in context.formats.values():
            formats.register(adapter)
        v1, v2 = "2018.4.9f1", "2022.3.32f1"
        pixels = bytes(range(16))
        # Each source exposes one streamed (read-only) and one inline (writable) image.
        native, _, _ = fixture([(1, 28, texture(pixels=pixels, streamed=True)), (2, 49, b"opaque"),
                                (3, 28, texture(pixels=bytes(16)))])
        nested, _, _ = fixture([(1, 28, texture(pixels=pixels, streamed=True, unity_version=v2)),
                                (3, 28, texture(pixels=bytes(16), unity_version=v2))],
                               version=22, unity_version=v2)
        resource = b"pre"+pixels+b"OPAQUE-TAIL"
        packed = bundle([("CAB-owned", nested), ("pixels.resS", resource)])
        csv = b"Key,English,Other\r\nowned,Hello {name},Opaque\r\n"
        originals = {"native.assets": native, "pixels.resS": resource, "owned.bundle": packed, "owned.csv": csv}
        image_rule = lambda version: (GameAssetRule("*.texture2d", "image",
            CodecRef("vn_unity_container:texture2d-raw", "1.0.0", {"variant": IMAGE, "unity_version": version})),)
        csv_config = {"variant": CSV, "headers": ["Key", "English", "Other"], "key_column": "Key", "column": "English"}

        def profile_for(files):
            return GameProfile("owned:unity", "1.0.0", "Owned Unity", "Unity", "Generated", (
                GamePackage("native.assets", CodecRef("vn_unity_container:serialized-textures", "1.0.0",
                    {"variant": PACKAGE, "unity_version": v1, "asset_file": "native.assets", "resource_files": ["pixels.resS"]}),
                    tuple(NativeFile(name, sha256(files[name]).hexdigest()) for name in ("native.assets", "pixels.resS")), image_rule(v1)),
                GameSource("owned.bundle", CodecRef("vn_unity_container:bundle-raw-textures", "1.0.0", {"variant": BUNDLE}),
                    image_rule(v2), sha256(files["owned.bundle"]).hexdigest()),
                GameSource("owned.csv", CodecRef("vn_unity_container:loose", "1.0.0", {"member_name": "owned.csv"}),
                    (GameAssetRule("owned.csv", "dialogue", CodecRef("vn_unity_container:csv-column", "1.1.0", csv_config)),), sha256(files["owned.csv"]).hexdigest())))

        profile = profile_for(originals)
        self.assertEqual(profile_capabilities(profile, assets, formats), {"read": True, "write": True, "reason": None})
        with tempfile.TemporaryDirectory(prefix="sn-owned-unity-host-") as directory:
            root = Path(directory)
            workspace = create_workspace({name: BytesIO(raw) for name, raw in originals.items()}, profile,
                root/"workspace", assets, formats, context=NativePackageContext("en", "pl"), reserve_bytes=0)
            self.assertEqual(sorted(asset["kind"] for asset in workspace.manifest["assets"]), ["dialogue"] + ["image"] * 4)
            untouched = export_workspace(workspace.root, root/"noop", assets, formats, reserve_bytes=0)
            self.assertEqual({name: (untouched.root/name).read_bytes() for name in originals}, originals)
            document = next(asset for asset in workspace.manifest["assets"] if asset["kind"] == "dialogue")
            parsed = formats.parse("vn_unity_container:csv-column", csv, csv_config)
            changed_csv = formats.render(parsed, {parsed.units[0].key: "Translated {name}"}, csv_config)
            images = [asset for asset in workspace.manifest["assets"] if asset["kind"] == "image"]
            replacement_png = encode_rgba_png(2, 2, b"\x10\x20\x30\xff"*4)
            inline = {}
            streamed = {}
            for image in images:
                path = image["frames"][0]["image_path"]
                target = inline if (workspace.root/path).read_bytes() == encode_rgba_png(2, 2, bytes(16)) else streamed
                target[image["source_name"]] = path
            self.assertEqual(set(inline), {"native.assets", "owned.bundle"})
            self.assertEqual(set(streamed), set(inline))
            edits = {path: replacement_png for path in inline.values()}
            documents = {document["document_path"]: changed_csv}
            for name, path in streamed.items():
                with self.subTest(streamed=name):
                    blocked = root/("blocked-" + name)
                    with self.assertRaises(GameAssetError) as raised:
                        export_workspace(workspace.root, blocked, assets, formats, document_replacements=documents,
                            image_replacements={**edits, path: replacement_png}, reserve_bytes=0)
                    self.assertEqual(raised.exception.code, "stream_write_unsupported")
                    self.assertFalse(blocked.exists())

            edited = export_workspace(workspace.root, root/"edited", assets, formats,
                document_replacements=documents, image_replacements=edits, reserve_bytes=0)
            outputs = {name: (edited.root/name).read_bytes() for name in originals}
            self.assertEqual(outputs["pixels.resS"], resource)
            self.assertEqual(outputs["owned.csv"], changed_csv)
            fresh = create_workspace({name: BytesIO(raw) for name, raw in outputs.items()}, profile_for(outputs),
                root/"fresh", assets, formats, context=NativePackageContext("en", "pl"), reserve_bytes=0)
            for path in inline.values():
                self.assertEqual((fresh.root/path).read_bytes(), replacement_png)
            for path in streamed.values():
                self.assertEqual((fresh.root/path).read_bytes(), (workspace.root/path).read_bytes())
            for name, original in originals.items():
                built = (edited.root/name).read_bytes()
                patch_stream, applied = BytesIO(), BytesIO()
                encode(BytesIO(original), BytesIO(built), patch_stream, original_size=len(original), output_size=len(built))
                decode(BytesIO(original), BytesIO(patch_stream.getvalue()), applied, original_size=len(original), output_size=len(built))
                self.assertEqual(applied.getvalue(), built)
