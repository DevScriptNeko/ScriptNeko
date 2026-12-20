"""GPL-3.0-only. Independent Unity safety probes using generated fixtures only."""
from io import BytesIO
from pathlib import Path
import struct
import tempfile
import unittest

from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.archive import _aliases
from plugins.vn_unity_container.bundle_textures import RangeReader, UnityTextureBundleCodec, VARIANT as BUNDLE_TEXTURES
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT as PLAIN
from plugins.vn_unity_container.csv_literals import CSVColumnLiterals, VARIANT as CSV
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as IMAGE
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec, VARIANT as PACKAGE
from test_rewrite_unity_native_bundle import bundle
from test_rewrite_unity_serialized import fixture, texture
from test_rewrite_unityfs import fixture as bundle_fixture


class UnityIndependentTests(unittest.TestCase):
    def test_long_placeholder_and_markup_bodies_cannot_change_through_delimiter_fallback(self):
        codec = CSVColumnLiterals()
        config = {"variant": CSV, "headers": ["Key", "English"],
                  "column": "English", "key_column": "Key"}
        cases = [("{", "}", 257), ("[", "]", 129), ("<tag ", ">", 257)]
        for opening, closing, size in cases:
            with self.subTest(opening=opening), self.assertRaises(FormatError):
                raw = ("Key,English\nk,Hello " + opening + "a" * size + closing + "\n").encode()
                document = codec.parse(raw, config)
                codec.render(document, {document.units[0].key: "Hello " + opening + "b" * size + closing}, config)

    def test_mip_rows_one_pixel_edit_retains_every_other_native_byte(self):
        # 4x2, 2x1 and 1x1 RGBA32 levels, stored bottom row first per mip.
        mip0, mip1, mip2 = bytes(range(32)), bytes(range(80, 88)), bytes(range(160, 164))
        native = bytearray(texture(width=4, height=2, pixels=mip0 + mip1 + mip2))
        struct.pack_into("<i", native, 44, 3)  # 2018 player layout m_MipCount.
        native.extend(b"\0" * 7)
        raw = bytes(native)
        codec, config = RawTextureCodec(), {"variant": IMAGE, "unity_version": "2018.4.9f1"}
        document = codec.decode(raw, config)
        self.assertEqual([decode_png_rgba(frame.png)[2] for frame in document.frames],
                         [mip0[16:] + mip0[:16], mip1, mip2])
        frame = document.frames[1]
        changed = bytes([mip1[0] ^ 1]) + mip1[1:]
        result = codec.encode(document, {frame.frame_id: encode_rgba_png(2, 1, changed)}, config)
        different = [position for position, (old, new) in enumerate(zip(raw, result)) if old != new]
        self.assertEqual(different, [document.state.layout.pixel_offset + len(mip0)])
        self.assertEqual(len(result), len(raw))
        self.assertEqual(codec.encode(document, {}, config), raw)

    def test_streamed_package_cursor_callbacks_preserve_pixels_asset_and_sidecar(self):
        pixels = bytes(range(256)) * 512
        asset, _, _ = fixture([(1, 28, texture(width=256, height=128, pixels=pixels, streamed=True))])
        resource = b"GAP" + pixels + b"OWNED-TAIL"
        sources = {"owned.assets": BytesIO(asset), "pixels.resS": BytesIO(resource)}
        config = {"variant": PACKAGE, "unity_version": "2018.4.9f1",
                  "asset_file": "owned.assets", "resource_files": ["pixels.resS"]}
        codec, context = SerializedTexturePackageCodec(), NativePackageContext("en", "pl")
        index = codec.inspect(sources, config, context=context)

        class MovingOutput(BytesIO):
            def write(self, raw):
                result = super().write(raw)
                for source in sources.values():
                    source.seek(0)
                return result

        expected, actual = BytesIO(), MovingOutput()
        codec.read_member(sources, index, index.members[0].key, expected, config, context=context)
        codec.read_member(sources, index, index.members[0].key, actual, config, context=context)
        self.assertEqual(actual.getvalue(), expected.getvalue())
        outputs = {name: MovingOutput() for name in sources}
        codec.rebuild(sources, index, {}, outputs, config, context=context)
        self.assertEqual(outputs["owned.assets"].getvalue(), asset)
        self.assertEqual(outputs["pixels.resS"].getvalue(), resource)
        self.assertEqual(sources["owned.assets"].getvalue(), asset)
        self.assertEqual(sources["pixels.resS"].getvalue(), resource)

    def test_separately_opened_file_aliases_refuse_source_replacement_and_package_outputs(self):
        raw, _, _ = fixture([(1, 49, b"owned opaque object")])
        codec = SerializedArchiveCodec()
        config = {"variant": SERIALIZED, "unity_version": "2018.4.9f1"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.assets"
            path.write_bytes(raw)
            with path.open("rb") as source, path.open("rb") as replacement:
                self.assertTrue(_aliases(source, replacement))
                index = codec.inspect(source, config)
                output = BytesIO()
                with self.assertRaises(GameAssetError):
                    codec.rebuild(source, index, {index.members[0].key: replacement}, output, config)
                self.assertEqual(output.getvalue(), b"")
            self.assertEqual(path.read_bytes(), raw)

            asset, _, _ = fixture([(1, 28, texture(streamed=True))])
            sources = {"owned.assets": BytesIO(asset), "pixels.resS": BytesIO(b"GAP" + bytes(range(16)))}
            package = SerializedTexturePackageCodec()
            package_config = {"variant": PACKAGE, "unity_version": "2018.4.9f1",
                              "asset_file": "owned.assets", "resource_files": ["pixels.resS"]}
            context = NativePackageContext("en", "pl")
            index = package.inspect(sources, package_config, context=context)
            output_path = Path(directory) / "empty-output"
            output_path.touch()
            with output_path.open("r+b") as first, output_path.open("r+b") as second:
                with self.assertRaises(GameAssetError):
                    package.rebuild(sources, index, {}, {"owned.assets": first, "pixels.resS": second},
                                    package_config, context=context)
            self.assertEqual(output_path.read_bytes(), b"")

    def test_operation_local_cache_requires_current_encoded_bytes_and_evicts(self):
        raw = bundle_fixture([("owned", bytes(range(256)) * 32)], block_method=2,
                             metadata_method=0, chunk_size=1024)
        source = BytesIO(raw)
        codec, config = PlainUnityFSArchiveCodec(), {"variant": PLAIN}
        index = codec.inspect(source, config)
        reader = RangeReader(source, codec, index)
        first = index.state.blocks[0]
        expected = reader.read(first.virtual, first.expanded)
        self.assertGreater(reader.retained, 0)
        # Force eviction even though the default byte budget fits this entire fixture.
        codec.range_cache_limit = 3 * reader.retained
        source.seek(first.physical + first.stored - 1)
        old = source.read(1)
        source.seek(first.physical + first.stored - 1)
        source.write(bytes([old[0] ^ 1]))
        self.assertEqual(reader.read(first.virtual, first.expanded), expected[:-1] + bytes([expected[-1] ^ 1]))
        for block in index.state.blocks:
            reader.read(block.virtual, block.expanded)
            self.assertLessEqual(len(reader.cache), 4)
            self.assertLessEqual(reader.retained, codec.range_cache_limit)
            self.assertEqual(reader.retained, sum(weight for _, weight in reader.cache.values()))
        self.assertTrue(reader.cache)
        self.assertNotIn(first.physical, [key[0] for key in reader.cache])
        with self.assertRaises(GameAssetError):
            reader.read(-1, 1)
        with self.assertRaises(GameAssetError):
            reader.read(0, 65537)

    def test_nested_nonzero_opaque_hash_allows_exact_noop_and_refuses_edit_before_output(self):
        version = "2022.3.32f1"
        asset, _, _ = fixture([(1, 28, texture(unity_version=version))],
                              version=22, unity_version=version)
        raw = bundle([("CAB-owned", asset)], digest=b"H" * 16)
        codec, config = UnityTextureBundleCodec(), {"variant": BUNDLE_TEXTURES}
        source = BytesIO(raw)
        index = codec.inspect(source, config)
        native = BytesIO()
        codec.read_member(source, index, index.members[0].key, native, config)
        for replacements in ({}, {index.members[0].key: BytesIO(native.getvalue())}):
            output = BytesIO()
            codec.rebuild(source, index, replacements, output, config)
            self.assertEqual(output.getvalue(), raw)
        changed = bytearray(native.getvalue())
        changed[-1] ^= 1
        output = BytesIO()
        with self.assertRaises(GameAssetError) as failure:
            codec.rebuild(source, index, {index.members[0].key: BytesIO(changed)}, output, config)
        self.assertEqual(failure.exception.code, "hash")
        self.assertEqual(output.getvalue(), b"")
        self.assertEqual(source.getvalue(), raw)


if __name__ == "__main__":
    unittest.main()
