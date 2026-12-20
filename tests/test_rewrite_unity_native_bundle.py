"""GPL-3.0-only. Generated native Unity structures, no installed games."""
from hashlib import sha256
from io import BytesIO
import lzma
import struct
import unittest
from dataclasses import replace
from collections.abc import Mapping

from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT as PLAIN
from plugins.vn_unity_container.bundle_textures import UnityTextureBundleCodec, VARIANT as TEXTURES
from plugins.vn_unity_container.inline_textures import InlineSerializedTextureCodec, VARIANT as INLINE
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as IMAGE
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from plugins.vn_unity_container.archive import UnityFSArchiveCodec, VARIANT as ORIGINAL
from plugins.vn_unity_container.lz4_block import literals
from test_rewrite_unity_serialized import fixture, texture


def bundle(files, *, method=1, version=8, engine="2022.3.32f1", digest=bytes(16)):
    data, records = bytearray(b"OWNED-GAP"), []
    for ordinal, (name, raw) in enumerate(files):
        records.append((len(data), len(raw), 4 if ordinal == 0 else 0, name))
        data += raw + b"OWNED-INTER-NODE-GAP"
    def compress(raw):
        if method == 0:
            return bytes(raw)
        if method == 1:
            framed = lzma.compress(bytes(raw), format=lzma.FORMAT_ALONE, preset=3)
            return framed[:5]+framed[13:]
        return literals(bytes(raw))
    encoded = compress(data)
    metadata = digest+struct.pack(">iIIHi", 1, len(data), len(encoded), method|0x40, len(records))
    for offset, count, flags, name in records:
        metadata += struct.pack(">qqI", offset, count, flags)+name.encode()+b"\0"
    packed = compress(metadata)
    header = b"UnityFS\0"+struct.pack(">I", version)+b"5.x.x\0"+engine.encode()+b"\0"
    field = len(header)
    header += struct.pack(">QIII", 0, len(packed), len(metadata), 0x40|method)
    if version >= 7:
        header += b"\0"*(-len(header)%16)
    output = bytearray(header+packed+encoded)
    struct.pack_into(">Q", output, field, len(output))
    return bytes(output)


class ExtendedBundleTests(unittest.TestCase):
    def test_output_and_cancellation_cursor_moves_cannot_redirect_chunked_extents(self):
        payload = bytes(range(256))*700
        asset, _, _ = fixture([(1, 49, payload)])
        for kind in ("serialized", "bundle"):
            for operation in ("read_member", "rebuild"):
                with self.subTest(kind=kind, operation=operation):
                    if kind == "serialized":
                        raw, config = asset, {"variant": SERIALIZED, "unity_version": "2018.4.9f1"}
                        cls = SerializedArchiveCodec
                    else:
                        raw, config = bundle([("owned", payload)], method=0, version=6), {"variant": ORIGINAL}
                        cls = UnityFSArchiveCodec
                    source = BytesIO(raw)
                    class Cancellation:
                        def check(self): source.seek(0)
                    class Output(BytesIO):
                        def write(self, value):
                            count = super().write(value)
                            source.seek(0)
                            return count
                    codec = cls(Cancellation())
                    index = codec.inspect(source, config)
                    output = Output()
                    if operation == "read_member":
                        codec.read_member(source, index, index.members[0].key, output, config)
                        expected = payload
                    else:
                        codec.rebuild(source, index, {}, output, config)
                        expected = raw
                    self.assertEqual(output.getvalue(), expected)
                    self.assertEqual(source.getvalue(), raw)

    def test_plain_mapping_is_captured_before_output_callback_and_lookup_checked(self):
        raw = bundle([("owned", b"old")])
        source = BytesIO(raw)
        codec, config = PlainUnityFSArchiveCodec(), {"variant": PLAIN}
        index = codec.inspect(source, config)
        replacements = {index.members[0].key: BytesIO(b"changed")}
        class Output(BytesIO):
            def write(self, value):
                replacements[index.members[0].key] = source
                config["variant"] = "swapped"
                return super().write(value)
        output = Output()
        codec.rebuild(source, index, replacements, output, config)
        self.assertEqual(source.getvalue(), raw)
        fresh = codec.inspect(BytesIO(output.getvalue()), {"variant": PLAIN})
        read = BytesIO()
        codec.read_member(BytesIO(output.getvalue()), fresh, fresh.members[0].key, read, {"variant": PLAIN})
        self.assertEqual(read.getvalue(), b"changed")
        object.__setattr__(fresh, "_members_by_key", {})
        with self.assertRaises(GameAssetError):
            codec.read_member(BytesIO(output.getvalue()), fresh, fresh.members[0].key, BytesIO(), {"variant": PLAIN})

    def test_lzma8_noop_replacement_and_exact_old_encoded_body(self):
        for method in (0, 1, 2, 3):
            raw = bundle([("owned", b"raw"*10), ("opaque", b"keep-this")], method=method)
            codec, config = PlainUnityFSArchiveCodec(), {"variant": PLAIN}
            index = codec.inspect(BytesIO(raw), config)
            output = BytesIO()
            codec.rebuild(BytesIO(raw), index, {}, output, config)
            self.assertEqual(output.getvalue(), raw)
            changed = BytesIO()
            codec.rebuild(BytesIO(raw), index, {index.members[0].key: BytesIO(b"changed"*100)}, changed, config)
            built = changed.getvalue()
            fresh = codec.inspect(BytesIO(built), config)
            old_block, new_block = index.state.blocks[0], fresh.state.blocks[0]
            self.assertEqual(raw[old_block.physical:old_block.physical+old_block.stored],
                             built[new_block.physical:new_block.physical+new_block.stored])
            read = BytesIO()
            codec.read_member(BytesIO(built), fresh, fresh.members[0].key, read, config)
            self.assertEqual(read.getvalue(), b"changed"*100)

    def test_lzma_properties_output_trailing_and_opaque_hash_refusals(self):
        codec = PlainUnityFSArchiveCodec()
        framed = lzma.compress(b"owned", format=lzma.FORMAT_ALONE, preset=3)
        native = framed[:5]+framed[13:]
        for raw, expected in ((native, 6), (native+b"tail", 5), (native[:-1], 5),
                              (b"\xff"+native[1:], 5), (native[:1]+b"\xff"*4+native[5:], 5)):
            with self.assertRaises(GameAssetError):
                codec._decode(raw, expected, 1, 1024)
        raw = bundle([("owned", b"data")], digest=b"x"*16)
        index = codec.inspect(BytesIO(raw), {"variant": PLAIN})
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            codec.rebuild(BytesIO(raw), index, {index.members[0].key: BytesIO(b"edit")}, output, {"variant": PLAIN})
        self.assertEqual(output.getvalue(), b"")

    def test_nested_raw_texture_public_edit_and_opaque_nodes(self):
        version = "2022.3.32f1"
        pixels = bytes(range(16))
        asset, _records, _start = fixture([(17, 28, texture(streamed=True, pixels=pixels,
            unity_version=version)), (18, 49, b"opaque-owned-textasset")], version=22, unity_version=version)
        resource = b"pre"+pixels+b"OPAQUE-RESOURCE-TAIL"
        raw = bundle([("CAB-owned", asset), ("pixels.resS", resource), ("opaque", b"untouched")])
        codec, config = UnityTextureBundleCodec(), {"variant": TEXTURES}
        index = codec.inspect(BytesIO(raw), config)
        self.assertEqual(len(index.members), 1)
        read = BytesIO()
        codec.read_member(BytesIO(raw), index, index.members[0].key, read, config)
        image, image_config = RawTextureCodec(), {"variant": IMAGE, "unity_version": version}
        document = image.decode(read.getvalue(), image_config)
        frame = document.frames[0]
        w, h, rgba = decode_png_rgba(frame.png)
        changed = bytes([rgba[0]^1])+rgba[1:]
        edited = image.encode(document, {frame.frame_id: encode_rgba_png(w, h, changed)}, image_config)
        for replacement in ({}, {index.members[0].key: BytesIO(read.getvalue())}):
            noop = BytesIO()
            codec.rebuild(BytesIO(raw), index, replacement, noop, config)
            self.assertEqual(noop.getvalue(), raw)
        output = BytesIO()
        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(BytesIO(raw), index, {index.members[0].key: BytesIO(edited)}, output, config)
        self.assertEqual(raised.exception.code, 'stream_write_unsupported')
        self.assertEqual(output.getvalue(), b'')
        forged = replace(index, members=(replace(index.members[0], size=index.members[0].size+1),))
        with self.assertRaises(GameAssetError):
            codec.read_member(BytesIO(raw), forged, index.members[0].key, BytesIO(), config)

    def test_single_file_inline_adapter_snapshot_and_noop(self):
        asset, _, _ = fixture([(1, 28, texture())])
        codec, config = InlineSerializedTextureCodec(), {"variant": INLINE, "unity_version": "2018.4.9f1"}
        index = codec.inspect(BytesIO(asset), config)
        self.assertEqual(len(index.members), 1)
        output = BytesIO()
        codec.rebuild(BytesIO(asset), index, {}, output, config)
        self.assertEqual(output.getvalue(), asset)
        object.__setattr__(index, "_members_by_key", {})
        with self.assertRaises(GameAssetError):
            codec.read_member(BytesIO(asset), index, index.members[0].key, BytesIO(), config)
