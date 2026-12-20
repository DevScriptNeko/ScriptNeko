"""GPL-3.0-only. Generated serialized objects/textures/CSV, no game files."""
from dataclasses import replace
from io import BytesIO
from collections.abc import Mapping
import struct
import tempfile
import unittest

from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as TEXTURE, FORMATS
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec, VARIANT as PACKAGE
from plugins.vn_unity_container.csv_literals import CSVColumnLiterals, VARIANT as CSV


def text(value):
    raw = value.encode("utf-8")
    return struct.pack("<I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def texture(*, native_format=4, width=2, height=2, pixels=None, streamed=False, resource="pixels.resS", offset=3,
            unity_version="2018.4.9f1", group=""):
    if pixels is None:
        pixels = bytes(range(width * height * FORMATS[native_format]))
    major, minor = map(int, unity_version.split(".")[:2])
    header = text("Owned texture") + struct.pack("<iB", -1, 0)
    if (major, minor) >= (2020, 2):
        header += b"\0"
    header += b"\0" * (-len(header) % 4)
    header += struct.pack("<3i", width, height, len(pixels))
    if major >= 2020:
        header += struct.pack("<i", 0)
    header += struct.pack("<2i", native_format, 1) + b"\0"
    if major >= 2020:
        header += b"\0"
    if (major, minor) >= (2019, 3):
        header += b"\0"
    if (major, minor) >= (2022, 2):
        header += b"\0" * (-len(header) % 4) + text(group)
    header += b"\0" + b"\0" * (-(len(header)+1) % 4)
    header += struct.pack("<3i", 0, 1, 2)  # streaming priority, images,2D
    header += b"\0" * 32
    if (major, minor) >= (2020, 2):
        header += struct.pack("<i", 0)
    header += struct.pack("<i", 0 if streamed else len(pixels))
    return header + (struct.pack("<QI" if major >= 2020 else "<II", offset, len(pixels)) + text(resource) if streamed else pixels)


def fixture(objects, *, version=17, unity_version="2018.4.9f1"):
    types = sorted({cls for _identity, cls, _raw in objects})
    header_size = 48 if version == 22 else 20
    meta = bytearray(unity_version.encode() + b"\0" + struct.pack("<iB", 5, 0) + struct.pack("<i", len(types)))
    for cls in types:
        meta.extend(struct.pack("<iBh", cls, 0, -1))
        if cls == 114:
            meta.extend(b"s" * 16)
        meta.extend(b"h" * 16)
    meta.extend(struct.pack("<i", len(objects)))
    payload, records = bytearray(), []
    for identity, cls, raw in objects:
        meta.extend(b"\0" * (-(len(meta)+header_size) % 4))
        meta.extend(struct.pack("<q", identity))
        field = header_size + len(meta)
        meta.extend(struct.pack("<Q" if version == 22 else "<I", len(payload)))
        meta.extend(struct.pack("<Ii", len(raw), types.index(cls)))
        records.append((identity, cls, field, len(raw)))
        payload.extend(raw)
        payload.extend(b"\0" * (-len(payload) % 8))
    meta.extend(struct.pack("<ii", 0, 0))
    if version >= 20:
        meta.extend(struct.pack("<i", 0))
    meta.extend(b"\0")
    data_offset = (header_size + len(meta) + 15) // 16 * 16
    size = data_offset + len(payload) + 7
    if version == 22:
        header = struct.pack(">4I", 0, 0, version, 0) + b"\0" * 4 + struct.pack(">IQQQ", len(meta), size, data_offset, 0)
    else:
        header = struct.pack(">4I", len(meta), size, version, data_offset) + b"\0" * 4
    raw = header + meta + b"\0" * (data_offset-header_size-len(meta)) + payload + b"OWNTAIL"
    return bytes(raw), records, data_offset


class SerializedTests(unittest.TestCase):
    def test_versions_noop_growing_empty_and_opaque_payload_preservation(self):
        for version in (17, 21, 22):
            with self.subTest(version=version):
                raw, records, start = fixture([(7, 49, text("own") + b"raw"), (-1, 1, b"unselected-owned")], version=version)
                codec = SerializedArchiveCodec()
                config = {"variant": SERIALIZED, "unity_version": "2018.4.9f1"}
                index = codec.inspect(BytesIO(raw), config)
                output = BytesIO()
                codec.rebuild(BytesIO(raw), index, {}, output, config)
                self.assertEqual(output.getvalue(), raw)
                for changed in (b"", b"x", b"long" * 200):
                    output = BytesIO()
                    codec.rebuild(BytesIO(raw), index, {index.members[0].key: BytesIO(changed)}, output, config)
                    built = output.getvalue()
                    rebuilt = codec.inspect(BytesIO(built), config)
                    native = BytesIO()
                    codec.read_member(BytesIO(built), rebuilt, rebuilt.members[0].key, native, config)
                    self.assertEqual(native.getvalue(), changed)
                    self.assertEqual(built[start:start+len(raw)-start], raw[start:])
                    for identity, cls, field, old_size in records[1:]:
                        self.assertEqual(built[field:field+12], raw[field:field+12])

    def test_header_type_bounds_overlap_and_all_snapshot_fields(self):
        raw, records, start = fixture([(1, 49, b"first"), (2, 28, b"second")])
        codec, config = SerializedArchiveCodec(), {"variant": SERIALIZED, "unity_version": "2018.4.9f1"}
        index = codec.inspect(BytesIO(raw), config)
        for position, value in ((12, len(raw)+1), (4, len(raw)-1)):
            changed = bytearray(raw)
            struct.pack_into(">I", changed, position, value)
            with self.assertRaises(GameAssetError):
                codec.inspect(BytesIO(changed), config)
        changed = bytearray(raw)
        struct.pack_into("<I", changed, records[1][2], 0)
        with self.assertRaises(GameAssetError):
            codec.inspect(BytesIO(changed), config)
        forged = replace(index, members=(replace(index.members[0], state=replace(index.members[0].state, relative_offset=1)), index.members[1]))
        with self.assertRaises(GameAssetError):
            codec.read_member(BytesIO(raw), forged, index.members[0].key, BytesIO(), config)


class TextureTests(unittest.TestCase):
    def test_explicit_2022_mipmap_group_layout_and_stream_projection(self):
        for version in ("2020.3.30f1", "2022.1.20f1", "2022.3.32f1"):
            config = {"variant": TEXTURE, "unity_version": version}
            raw = texture(unity_version=version)
            codec = RawTextureCodec()
            doc = codec.decode(raw, config)
            self.assertEqual(codec.encode(doc, {}, config), raw)
            self.assertEqual(len(doc.frames), 1)
        with self.assertRaises(GameAssetError):
            RawTextureCodec().decode(texture(unity_version="2022.3.32f1", group="unknown"),
                                     {"variant": TEXTURE, "unity_version": "2022.3.32f1"})

    def test_native_channels_orientation_noop_equal_and_one_pixel(self):
        codec, config = RawTextureCodec(), {"variant": TEXTURE, "unity_version": "2018.4.9f1"}
        for native_format in FORMATS:
            with self.subTest(native_format=native_format):
                raw = texture(native_format=native_format)
                doc = codec.decode(raw, config)
                self.assertEqual(codec.encode(doc, {}, config), raw)
                self.assertEqual(codec.encode(doc, {f.frame_id: f.png for f in doc.frames}, config), raw)
                frame = doc.frames[0]
                w, h, pixels = decode_png_rgba(frame.png)
                changed = bytearray(pixels)
                changed[3 if native_format == 1 else 0] ^= 1
                built = codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, bytes(changed))}, config)
                check = codec.decode(built, config)
                self.assertEqual(decode_png_rgba(check.frames[0].png)[2], bytes(changed))
                self.assertEqual(built[:doc.state.layout.pixel_offset], raw[:doc.state.layout.pixel_offset])
                self.assertEqual(len(built), len(raw))

    def test_snapshot_unknown_frame_geometry_streams_and_compressed_format_refused(self):
        codec, config = RawTextureCodec(), {"variant": TEXTURE, "unity_version": "2018.4.9f1"}
        doc = codec.decode(texture(), config)
        with self.assertRaises(GameAssetError):
            codec.encode(replace(doc, state=replace(doc.state, unity_version="other")), {}, config)
        with self.assertRaises(GameAssetError):
            codec.encode(doc, {"unknown": doc.frames[0].png}, config)
        with self.assertRaises(GameAssetError):
            codec.decode(texture(streamed=True), config)
        with self.assertRaises(GameAssetError):
            codec.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(1, 1, b"\0"*4)}, config)


class TexturePackageTests(unittest.TestCase):
    def setup_package(self):
        pixels = bytes(range(16))
        raw, _records, _start = fixture([(9, 28, texture(streamed=True, pixels=pixels)), (10, 49, b"opaque-text")])
        resource = b"GAP" + pixels + b"OWN"
        config = {"variant": PACKAGE, "unity_version": "2018.4.9f1", "asset_file": "owned.assets", "resource_files": ["pixels.resS"]}
        sources = {"owned.assets": BytesIO(raw), "pixels.resS": BytesIO(resource)}
        codec, context = SerializedTexturePackageCodec(), NativePackageContext("en", "pl")
        return codec, context, config, sources, raw, resource

    def test_replacement_mapping_cannot_redirect_a_checked_output_to_source(self):
        codec, context, config, sources, raw, resource = self.setup_package()
        index = codec.inspect(sources, config, context=context)
        outputs = {name: BytesIO() for name in sources}
        actual_resource_output = outputs["pixels.resS"]
        class Changing(Mapping):
            def __iter__(self): return iter(())
            def __len__(self): return 0
            def __getitem__(self, key): raise KeyError(key)
            def items(self):
                outputs["pixels.resS"] = sources["pixels.resS"]
                return iter(())
        codec.rebuild(sources, index, Changing(), outputs, config, context=context)
        self.assertEqual(sources["owned.assets"].getvalue(), raw)
        self.assertEqual(sources["pixels.resS"].getvalue(), resource)
        self.assertEqual(actual_resource_output.getvalue(), resource)

    def test_output_callback_cannot_swap_source_output_or_resource_configuration(self):
        codec, context, config, sources, raw, resource = self.setup_package()
        index = codec.inspect(sources, config, context=context)
        original_resource = sources["pixels.resS"]
        outputs = {"pixels.resS": BytesIO()}
        expected_output = outputs["pixels.resS"]
        class Callback(BytesIO):
            def write(self, value):
                sources["pixels.resS"] = BytesIO(b"other")
                outputs["pixels.resS"] = original_resource
                config["resource_files"].clear()
                return super().write(value)
        outputs["owned.assets"] = Callback()
        codec.rebuild(sources, index, {}, outputs, config, context=context)
        self.assertEqual(original_resource.getvalue(), resource)
        self.assertEqual(expected_output.getvalue(), resource)
        self.assertEqual(outputs["owned.assets"].getvalue(), raw)

    def test_inherited_file_descriptor_output_alias_is_refused_before_write(self):
        codec, context, config, sources, raw, resource = self.setup_package()
        with tempfile.TemporaryFile("w+b") as source:
            source.write(raw)
            source.seek(0)
            sources["owned.assets"] = source
            index = codec.inspect(sources, config, context=context)
            class Inherited:
                def fileno(self): return source.fileno()
                def seek(self, *args): return source.seek(*args)
                def tell(self): return source.tell()
                def write(self, value): return source.write(value)
            with self.assertRaises(GameAssetError):
                codec.rebuild(sources, index, {}, {"owned.assets": Inherited(), "pixels.resS": BytesIO()}, config, context=context)
            source.seek(0)
            self.assertEqual(source.read(), raw)
            self.assertEqual(sources["pixels.resS"].getvalue(), resource)

    def test_external_texture_native_inline_edit_preserves_sidecar_and_all_original_body(self):
        pixels = bytes(range(16))
        raw, records, start = fixture([(9, 28, texture(streamed=True, pixels=pixels)), (10, 49, b"opaque-text")])
        resource = b"GAP" + pixels + b"OPAQUE-RESOURCE-TAIL"
        config = {"variant": PACKAGE, "unity_version": "2018.4.9f1", "asset_file": "owned.assets", "resource_files": ["pixels.resS"]}
        codec, context = SerializedTexturePackageCodec(), NativePackageContext("en", "pl")
        sources = {"owned.assets": BytesIO(raw), "pixels.resS": BytesIO(resource)}
        index = codec.inspect(sources, config, context=context)
        self.assertEqual(len(index.members), 1)
        native = BytesIO()
        codec.read_member(sources, index, index.members[0].key, native, config, context=context)
        image_codec = RawTextureCodec()
        image_config = {"variant": TEXTURE, "unity_version": "2018.4.9f1"}
        document = image_codec.decode(native.getvalue(), image_config)
        outputs = {name: BytesIO() for name in sources}
        codec.rebuild(sources, index, {}, outputs, config, context=context)
        self.assertEqual(outputs["owned.assets"].getvalue(), raw)
        self.assertEqual(outputs["pixels.resS"].getvalue(), resource)
        frame = document.frames[0]
        w, h, rgba = decode_png_rgba(frame.png)
        changed = bytearray(rgba)
        changed[0] ^= 1
        edited = image_codec.encode(document, {frame.frame_id: encode_rgba_png(w, h, bytes(changed))}, image_config)
        outputs = {name: BytesIO() for name in sources}
        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(sources, index, {index.members[0].key: BytesIO(edited)}, outputs, config, context=context)
        self.assertEqual(raised.exception.code, 'stream_write_unsupported')
        self.assertTrue(all(out.getvalue() == b'' for out in outputs.values()))



class CSVTests(unittest.TestCase):
    def setUp(self):
        self.codec = CSVColumnLiterals()
        self.config = {"variant": CSV, "headers": ["Key", "English", "Japanese"], "column": "English", "key_column": "Key"}

    def test_quoted_multiline_utf8_equal_empty_and_other_language_syntax_preserved(self):
        raw = b'\xef\xbb\xbfKey,English,Japanese\r\none,"Hello, ""friend""",opaque-foreign\r\ntwo,Second,opaque-other\r\n'
        doc = self.codec.parse(raw, self.config)
        self.assertEqual(self.codec.render(doc, {}, self.config), raw)
        changed = self.codec.render(doc, {doc.units[0].key: "żółw, \"owned\""}, self.config)
        self.assertEqual(changed, raw.replace(b'"Hello, ""friend"""', '"żółw, ""owned"""'.encode()))
        empty = self.codec.render(doc, {doc.units[0].key: ""}, self.config)
        self.assertIn(b'one,"",opaque-foreign', empty)
        self.assertEqual(self.codec.parse(empty, self.config).units[0].key, doc.units[1].key)

    def test_all_control_tokens_preserved_and_unknown_markup_rejected(self):
        raw = b'Key,English,Japanese\na,"Owned {0}<b>text</b>\\n%d",opaque\n'
        doc = self.codec.parse(raw, self.config)
        good = "Changed {0}<b>words</b>\\n%d"
        self.codec.render(doc, {doc.units[0].key: good}, self.config)
        for bad in ("Changed", good.replace("{0}", "{1}"), good+"[jump]", good+"<", good.replace("\\n", "\\t")):
            with self.subTest(bad=bad), self.assertRaises(FormatError):
                self.codec.render(doc, {doc.units[0].key: bad}, self.config)

    def test_duplicate_header_bad_shape_encoding_unclosed_quote_and_snapshot_refused(self):
        for raw in (b'Key,English,English\na,x,y\n', b'Key,English,Japanese\na,x\n', b'Key,English,Japanese\na,"unclosed,y', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                self.codec.parse(raw, self.config)
        doc = self.codec.parse(b'Key,English,Japanese\na,Own,opaque\n', self.config)
        with self.assertRaises(FormatError):
            self.codec.render(replace(doc, state=replace(doc.state, spans=())), {}, self.config)

    def test_custom_mapping_get_cannot_emit_unvalidated_tokens(self):
        raw = b'Key,English,Japanese\na,Hello {name},opaque\n'
        doc = self.codec.parse(raw, self.config)
        key = doc.units[0].key
        class Changing(Mapping):
            def __iter__(self): return iter([key])
            def __len__(self): return 1
            def __getitem__(self, item): return "Hello <jump>"
            def items(self): return iter([(key, "Hello {name}")])
        self.assertEqual(self.codec.render(doc, Changing(), self.config), raw)

    def test_translation_callback_cannot_change_the_selected_column_or_header(self):
        raw = b'Key,English,Japanese\na,Hello,opaque\n'
        doc = self.codec.parse(raw, self.config)
        key = doc.units[0].key
        config = self.config
        class Changing(Mapping):
            def __iter__(self): return iter([key])
            def __len__(self): return 1
            def __getitem__(self, item): return "Changed"
            def items(self):
                config["column"] = "Japanese"
                config["headers"].append("extra")
                return iter([(key, "Changed")])
        self.assertEqual(self.codec.render(doc, Changing(), self.config), raw.replace(b"Hello", b"Changed"))


if __name__ == "__main__":
    unittest.main()
