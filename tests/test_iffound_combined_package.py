"""Synthetic staged package + host tests; no game files involved."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
import unittest

from tests.iffound_fixtures import owned, member_bytes
from tests.iffound_fixtures import string
from tests.test_rewrite_unity_serialized import fixture, texture
from plugins.vn_unity_container.iffound_package import ASSET, RESOURCE, IfFoundPackage, ID, VARIANT, LOCA_KEY, write_chunks
from plugins.vn_unity_container.iffound_loca_format import IfFoundLoca, VARIANT as LOCA
from plugins.vn_unity_container.iffound_loca_policy import parse, render
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as IMAGE
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GamePackage, GameProfile,
                            NativeFile, NativePackageContext, decode_png_rgba, encode_rgba_png)

CFG = {"variant": VARIANT}
CTX = NativePackageContext("en", "pl")


class PackageTests(unittest.TestCase):
    def test_large_native_output_is_written_in_bounded_chunks(self):
        class Bounded(BytesIO):
            def write(self, data):
                self.assert_size(data)
                return super().write(data)
            @staticmethod
            def assert_size(data):
                if len(data) > 65536:
                    raise AssertionError("write exceeded chunk limit")
        data = b"own-data" * (1100000)
        output = Bounded()
        write_chunks(output, data)
        self.assertEqual(output.getvalue(), data)

    def setup(self):
        asset, resource = owned()
        codec = IfFoundPackage()
        registry = GameAssetRegistry()
        registry.register_package_codec(codec)
        sources = {ASSET: BytesIO(asset), RESOURCE: BytesIO(resource)}
        index = registry.inspect_package(ID, sources, CFG, context=CTX, version="1.0.0")
        return asset, resource, codec, registry, sources, index

    def test_batch_and_wrong_source_locale(self):
        _, _, _, registry, sources, index = self.setup()
        self.assertEqual(len(index.members), 2)
        seen = []
        registry.read_package_members(ID, sources, index, tuple(m.key for m in index.members),
                                      lambda m, body: seen.append((m.name, body)), CFG, context=CTX, version="1.0.0")
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0][0], "dialogue/en.loca")
        with self.assertRaises(GameAssetError):
            registry.inspect_package(ID, sources, CFG, context=NativePackageContext("ja", "pl"), version="1.0.0")

    def test_batch_callback_cannot_mutate_source_or_context(self):
        for attack in ("source", "context", "index"):
            _, _, _, registry, sources, index = self.setup()
            context = NativePackageContext("en", "pl")
            def callback(member, body):
                if attack == "source":
                    sources[RESOURCE].seek(0)
                    sources[RESOURCE].write(b"X")
                elif attack == "context":
                    object.__setattr__(context, "target_locale", "fr")
                else:
                    object.__setattr__(index.members[-1].state, "prefix", b"modified")
            with self.subTest(attack=attack), self.assertRaises(GameAssetError):
                registry.read_package_members(ID, sources, index, (LOCA_KEY,), callback, CFG, context=context, version="1.0.0")

    def test_rebuild_rejects_protected_fields_and_aliases(self):
        asset, resource, codec, _, sources, index = self.setup()
        text = index.state.qualified.original_text
        altered = text.replace(b"[wait]", b"[watt]")
        self.assertNotEqual(text, altered)
        for replacement in (altered, bytes((99,)) + text[1:]):
            with self.assertRaises(GameAssetError):
                codec.rebuild(sources, index, {LOCA_KEY: BytesIO(replacement)},
                              {ASSET: BytesIO(), RESOURCE: BytesIO()}, CFG, context=CTX)
        with self.assertRaises(GameAssetError):
            codec.rebuild(sources, index, {}, {ASSET: sources[ASSET], RESOURCE: BytesIO()}, CFG, context=CTX)
        self.assertEqual(sources[ASSET].getvalue(), asset)
        self.assertEqual(sources[RESOURCE].getvalue(), resource)

    def test_rebuild_rejects_changed_edge_whitespace(self):
        text = bytes(range(28)) + string("en") + struct.pack("<i", 1) + string("  Owned text\n")
        asset, _, _ = fixture([(695, 114, text)], version=21, unity_version="2019.3.13f1")
        sources = {ASSET: BytesIO(asset), RESOURCE: BytesIO(b"owned resource")}
        codec = IfFoundPackage()
        index = codec.inspect(sources, CFG, context=CTX)
        tampered = text.replace(b"  Owned text\n", b"\t Owned text\n")
        self.assertNotEqual(tampered, text)
        with self.assertRaises(GameAssetError):
            codec.rebuild(sources, index, {LOCA_KEY: BytesIO(tampered)},
                          {ASSET: BytesIO(), RESOURCE: BytesIO()}, CFG, context=CTX)

    def test_rebuild_rejects_changed_multiline_separators(self):
        text = bytes(range(28)) + string("en") + struct.pack("<i", 1) + string("First\nSecond")
        asset, _, _ = fixture([(695, 114, text)], version=21, unity_version="2019.3.13f1")
        sources = {ASSET: BytesIO(asset), RESOURCE: BytesIO(b"owned resource")}
        codec = IfFoundPackage()
        index = codec.inspect(sources, CFG, context=CTX)
        tampered = text.replace(b"First\nSecond", b"First\rSecond")
        with self.assertRaises(GameAssetError):
            codec.rebuild(sources, index, {LOCA_KEY: BytesIO(tampered)},
                          {ASSET: BytesIO(), RESOURCE: BytesIO()}, CFG, context=CTX)

    def test_alpha8_is_not_exposed_and_cannot_be_replaced(self):
        from tests.iffound_fixtures import loca_fixture as text_fixture
        alpha = texture(native_format=1, streamed=True, resource=RESOURCE,
                        unity_version="2019.3.13f1", pixels=bytes(range(4)))
        asset, _, _ = fixture([(695, 114, text_fixture("en")), (697, 28, alpha)],
                              version=21, unity_version="2019.3.13f1")
        resource = b"GAP" + bytes(range(4)) + b"owned tail"
        sources = {ASSET: BytesIO(asset), RESOURCE: BytesIO(resource)}
        codec = IfFoundPackage()
        index = codec.inspect(sources, CFG, context=CTX)
        self.assertEqual([m.key for m in index.members], [LOCA_KEY])
        hidden_key = index.state.image_index.members[0].key
        with self.assertRaises(GameAssetError):
            codec.rebuild(sources, index, {hidden_key: BytesIO(b"not allowed")},
                          {ASSET: BytesIO(), RESOURCE: BytesIO()}, CFG, context=CTX)

    def test_host_combined_noop_and_edits_preserve_other_locale(self):
        asset, resource, _, registry, sources, _ = self.setup()
        registry.register_image_codec(RawTextureCodec())
        formats = FormatRegistry()
        formats.register(IfFoundLoca())
        package = GamePackage(ASSET, CodecRef(ID, "1.0.0", CFG),
            (NativeFile(ASSET, sha256(asset).hexdigest()), NativeFile(RESOURCE, sha256(resource).hexdigest())),
            (GameAssetRule("dialogue/*.loca", "dialogue", CodecRef("vn_unity_container:iffound-loca-en", "1.0.0", {"variant": LOCA})),
             GameAssetRule("class-28/*.texture2d", "image", CodecRef("vn_unity_container:texture2d-raw", "1.0.0",
                           {"variant": IMAGE, "unity_version": "2019.3.13f1"}))))
        profile = GameProfile("owned:iffound", "1.0.0", "Owned", "Unity", "Owned", (package,))
        with tempfile.TemporaryDirectory(prefix="owned-iffound-") as folder:
            root = Path(folder)
            work = create_workspace(sources, profile, root / "project", registry, formats, context=CTX, reserve_bytes=0)
            same = export_workspace(work.root, root / "same", registry, formats, reserve_bytes=0)
            self.assertEqual((same.root / ASSET).read_bytes(), asset)
            self.assertEqual((same.root / RESOURCE).read_bytes(), resource)
            doc = next(a for a in work.manifest["assets"] if a["kind"] == "dialogue")
            image = next(a for a in work.manifest["assets"] if a["kind"] == "image")
            changed_text = render(parse((work.root / doc["document_path"]).read_bytes()), {0: "Owned edited line"})
            frame = image["frames"][0]
            w, h, pixels = decode_png_rgba((work.root / frame["image_path"]).read_bytes())
            changed = bytearray(pixels)
            changed[0] ^= 1
            with self.assertRaises(GameAssetError) as raised:
                export_workspace(work.root, root / "blocked", registry, formats,
                    document_replacements={doc["document_path"]: changed_text},
                    image_replacements={frame["image_path"]: encode_rgba_png(w, h, bytes(changed))}, reserve_bytes=0)
            self.assertEqual(raised.exception.code, 'stream_write_unsupported')
            self.assertFalse((root / "blocked").exists())
            out = export_workspace(work.root, root / "edited", registry, formats,
                document_replacements={doc["document_path"]: changed_text}, reserve_bytes=0)
            changed_asset = (out.root / ASSET).read_bytes()
            self.assertEqual(member_bytes(changed_asset, 695), changed_text)
            self.assertEqual(member_bytes(changed_asset, 696), member_bytes(asset, 696))
            self.assertEqual((out.root / RESOURCE).read_bytes(), resource)


if __name__ == "__main__":
    unittest.main()
