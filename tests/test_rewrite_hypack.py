"""GPL-3.0-only. Generated HyPack fixtures; no original resources or network."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
from types import MappingProxyType
import unittest

from scriptneko.sdk import GameAssetError, RasterImageCodec, decode_png_rgba, encode_rgba_png
from plugins.vn_hypack.archive import CONFIG, MAX_PROOFS, HyPackArchiveCodec
from plugins.vn_hypack.crc16 import update as crc16


def oracle(data, state=0xffff):
    for value in data:
        state ^= value
        for _ in range(8):
            state = (state >> 1) ^ (0x8408 if state & 1 else 0)
    return state


def fixture(entries=None):
    entries = entries or [("one.png", b"owned-first-payload", 0), ("opaque.bin", b"owned-compressed-opaque", 2), ("two.png", b"owned-second-payload", 0)]
    result = bytearray(b"HyPack" + struct.pack("<HIi", 0x300, 0, len(entries)))
    directory = bytearray()
    for ordinal, (name, data, method) in enumerate(entries):
        result.extend(b"\x9d" * (-len(result) % 16))
        offset = len(result) - 16
        result.extend(data)
        base, _dot, extension = name.rpartition(".")
        record = base.encode("cp932").ljust(21, b"\0") + extension.encode("cp932").ljust(3, b"\0")
        record += struct.pack("<IIIBBHq", offset, len(data) if method == 0 else len(data) + 51,
            len(data), method, 1, oracle(data) if method == 0 else 0xa612, 132123456789000000 + ordinal)
        assert len(record) == 48
        directory.extend(record)
    result.extend(b"\xad" * (-len(result) % 16))
    struct.pack_into("<I", result, 8, len(result) - 16)
    result.extend(directory)
    result.extend(struct.pack("<H", oracle(result)))
    return bytes(result)


def footer(raw):
    raw = bytearray(raw)
    struct.pack_into("<H", raw, len(raw) - 2, oracle(raw[:-2]))
    return bytes(raw)


class CallbackSink(BytesIO):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def write(self, data):
        amount = super().write(data)
        self.callback()
        self.seek(0)
        return amount


class HyPackTests(unittest.TestCase):
    def test_crc_known_reflection_and_chunks(self):
        self.assertEqual(crc16(b"123456789"), 0x6f91)
        for amount in (0, 1, 7, 16, 257, 65536):
            data = bytes((i * 71 + (i >> 2)) & 255 for i in range(amount))
            self.assertEqual(crc16(data), oracle(data))
            value = 0xffff
            for start in range(0, amount, 13):
                value = crc16(data[start:start + 13], value)
            self.assertEqual(value, oracle(data))

    def test_native_empty_equal_and_append_preserves_exact_opaque_fields(self):
        raw, codec = fixture(), HyPackArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        self.assertEqual([m.name for m in index.members], ["one.png", "two.png"])
        for replacements in ({}, {index.members[0].key: BytesIO(b"owned-first-payload")}):
            output = BytesIO()
            codec.rebuild(source, index, replacements, output, CONFIG)
            self.assertEqual(output.getvalue(), raw)
        output, replacement = BytesIO(), b"changed owned payload with a new size"
        codec.rebuild(source, index, {index.members[0].key: BytesIO(replacement)}, output, CONFIG)
        built = output.getvalue()
        current = codec.inspect(BytesIO(built), CONFIG)
        self.assertEqual(built[16:len(raw)], raw[16:])
        self.assertEqual(built[:8], raw[:8])
        self.assertEqual(built[12:16], raw[12:16])
        self.assertEqual(current.state.directory[48:], index.state.directory[48:])
        self.assertEqual(current.state.directory[:24], index.state.directory[:24])
        self.assertEqual(current.state.directory[36:38], index.state.directory[36:38])
        self.assertEqual(current.state.directory[40:48], index.state.directory[40:48])
        self.assertEqual(oracle(built[:-2]), int.from_bytes(built[-2:], "little"))
        extracted = BytesIO()
        codec.read_member(BytesIO(built), current, current.members[0].key, extracted, CONFIG)
        self.assertEqual(extracted.getvalue(), replacement)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {"member-000001": BytesIO(b"forbidden")}, BytesIO(), CONFIG)

    def test_raw_png_pixels_native_reparse(self):
        image = RasterImageCodec("vn_hypack:raster", version="1.0.0")
        png = encode_rgba_png(2, 2, b"\x10\x20\x30\xff" * 4)
        raw = fixture([("ui.png", png, 0)])
        codec, source = HyPackArchiveCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        image_config = {"format": "png"}
        doc = image.decode(png, image_config)
        self.assertEqual(image.encode(doc, {}, image_config), png)
        self.assertEqual(image.encode(doc, {f.frame_id: f.png for f in doc.frames}, image_config), png)
        width, height, pixels = decode_png_rgba(doc.frames[0].png)
        changed = bytes([pixels[0] ^ 1]) + pixels[1:]
        native = image.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(width, height, changed)}, image_config)
        output = BytesIO()
        codec.rebuild(source, index, {index.members[0].key: BytesIO(native)}, output, CONFIG)
        fresh = codec.inspect(BytesIO(output.getvalue()), CONFIG)
        sink = BytesIO()
        codec.read_member(BytesIO(output.getvalue()), fresh, fresh.members[0].key, sink, CONFIG)
        self.assertEqual(decode_png_rgba(image.decode(sink.getvalue(), image_config).frames[0].png)[2], changed)

    def test_malformed_header_version_count_directory_footer_and_raw_crc(self):
        raw = fixture()
        start = 16 + struct.unpack_from("<I", raw, 8)[0]
        edits = [(0, b"NO"), (6, struct.pack("<H", 0x301)), (12, struct.pack("<i", 0)),
            (8, struct.pack("<I", 0xffffffff)), (start + 36, b"\x03"), (start + 37, b"\0"),
            (start + 28, struct.pack("<I", 999)), (start + 24, struct.pack("<I", 1)),
            (start + 38, b"\0\0"), (start + 2, b"\0X"), (start + 48, raw[start:start + 24]),
            (start + 2 * 48 + 24, raw[start + 24:start + 28])]
        for offset, value in edits:
            changed = bytearray(raw)
            changed[offset:offset + len(value)] = value
            with self.subTest(offset=offset, value=value), self.assertRaises(GameAssetError):
                HyPackArchiveCodec().inspect(BytesIO(footer(changed)), CONFIG)
        for changed in (raw[:-1], raw + b"unknown", raw[:-2] + b"\0\0", raw[:16] + b"X" + raw[17:]):
            with self.assertRaises(GameAssetError):
                HyPackArchiveCodec().inspect(BytesIO(changed), CONFIG)

    def test_cached_and_evicted_snapshot_and_lookup_forgeries(self):
        for evict in (False, True):
            for target in ("state", "member", "lookup"):
                codec, source = HyPackArchiveCodec(), BytesIO(fixture())
                index = codec.inspect(source, CONFIG)
                if evict:
                    keep = [codec.inspect(BytesIO(fixture()), CONFIG) for _ in range(MAX_PROOFS + 1)]
                    self.assertTrue(keep)
                    self.assertNotIn(id(index), codec._proofs)
                if target == "state":
                    object.__setattr__(index.state, "source_sha256", bytes(32))
                elif target == "member":
                    object.__setattr__(index.members[0].state, "offset", 0)
                else:
                    object.__setattr__(index, "_members_by_key", MappingProxyType({index.members[0].key: index.members[-1]}))
                with self.subTest(evict=evict, target=target), self.assertRaises(GameAssetError):
                    codec.read_member(source, index, "member-000000", BytesIO(), CONFIG)
        codec = HyPackArchiveCodec()
        index = codec.inspect(BytesIO(fixture()), CONFIG)
        primitive = codec._proofs[id(index)][1]
        self.assertIsNot(primitive[4], index.state.entries)
        self.assertIsNot(primitive[4][0], index.state.entries[0])
        object.__setattr__(index.state, "entries", ())
        self.assertEqual(len(primitive[4]), 3)
        self.assertLessEqual(codec._proof_bytes, 32 * 1024**2)

    def test_selected_and_unrelated_source_changes_and_crc_failures(self):
        for byte in (16, 48):
            raw, codec = fixture(), HyPackArchiveCodec()
            source = BytesIO(raw)
            index = codec.inspect(source, CONFIG)
            source.seek(byte)
            source.write(bytes([raw[byte] ^ 1]))
            if byte == 16:
                with self.assertRaises(GameAssetError):
                    codec.read_member(source, index, index.members[0].key, BytesIO(), CONFIG)
            with self.assertRaises(GameAssetError):
                codec.rebuild(source, index, {}, BytesIO(), CONFIG)
        raw, codec = fixture(), HyPackArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        source.seek(-1, 2)
        source.write(b"\0")
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, BytesIO(), CONFIG)

    def test_callback_cursor_isolation_mapping_snapshot_freeze_and_cancel(self):
        raw = fixture([("large.png", b"z" * 150000, 0), ("other.bin", b"opaque", 2)])
        source, codec = BytesIO(raw), HyPackArchiveCodec()
        index = codec.inspect(source, CONFIG)
        class Move:
            def check(self):
                source.seek(0)
        codec.cancellation = Move()
        extracted = CallbackSink(lambda: source.seek(0))
        codec.read_member(source, index, index.members[0].key, extracted, CONFIG)
        self.assertEqual(extracted.getvalue(), b"z" * 150000)
        replacement, config = {index.members[0].key: BytesIO(b"changed")}, dict(CONFIG)
        def mutate():
            source.seek(0)
            replacement.clear()
            config.clear()
            object.__setattr__(index.state, "header", b"forged")
            object.__setattr__(index.members[0].state, "offset", 0)
        output = CallbackSink(mutate)
        codec.rebuild(source, index, replacement, output, config)
        fresh = HyPackArchiveCodec().inspect(BytesIO(output.getvalue()), CONFIG)
        self.assertEqual(fresh.members[0].size, 7)
        self.assertEqual(source.getvalue(), raw)
        class Stop:
            def check(self):
                raise RuntimeError("owned cancellation")
        codec.cancellation = Stop()
        with self.assertRaisesRegex(RuntimeError, "owned cancellation"):
            codec.inspect(source, CONFIG)

    def test_mapping_iteration_callback_cannot_redirect_native_fields(self):
        raw, codec = fixture(), HyPackArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        class Mutate(Mapping):
            def __len__(self): return 1
            def __iter__(self):
                object.__setattr__(index.state, "header", b"fake")
                object.__setattr__(index.members[0].state, "offset", 0)
                yield index.members[0].key
            def __getitem__(self, key): return BytesIO(b"new literal")
        output = BytesIO()
        codec.rebuild(source, index, Mutate(), output, CONFIG)
        self.assertEqual(HyPackArchiveCodec().inspect(BytesIO(output.getvalue()), CONFIG).members[0].size, 11)

    def test_short_reads_and_all_filesystem_aliases(self):
        class Short(BytesIO):
            def read(self, count=-1): return super().read(min(count, 7))
        raw, codec = fixture(), HyPackArchiveCodec()
        source = Short(raw)
        index = codec.inspect(source, CONFIG)
        output = BytesIO()
        codec.rebuild(source, index, {index.members[0].key: BytesIO(b"new")}, output, CONFIG)
        HyPackArchiveCodec().inspect(BytesIO(output.getvalue()), CONFIG)
        with tempfile.TemporaryDirectory(prefix="owned-hypack-alias-") as temporary:
            path = Path(temporary) / "source.pak"
            path.write_bytes(raw)
            with path.open("rb") as a, path.open("rb") as b, (Path(temporary) / "out").open("w+b") as out:
                index = codec.inspect(a, CONFIG)
                for output in (a, b):
                    with self.assertRaises(GameAssetError):
                        codec.read_member(a, index, index.members[0].key, output, CONFIG)
                    with self.assertRaises(GameAssetError):
                        codec.rebuild(a, index, {}, output, CONFIG)
                with self.assertRaises(GameAssetError):
                    codec.rebuild(a, index, {index.members[0].key: b}, out, CONFIG)
                with self.assertRaises(GameAssetError):
                    codec.rebuild(a, index, {index.members[0].key: out}, out, CONFIG)
            self.assertEqual(path.read_bytes(), raw)

    def test_source_write_from_callback_is_detected_after_transport(self):
        raw, codec = fixture(), HyPackArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        def mutate():
            source.seek(16)
            source.write(b"X")
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {}, CallbackSink(mutate), CONFIG)
        self.assertNotEqual(sha256(source.getvalue()).digest(), index.state.source_sha256)

    def test_crc_collision_still_requires_literal_selected_and_whole_source_sha(self):
        original = b"ABCD"
        target = oracle(original)
        collision = next(b"XY" + struct.pack("<H", suffix) for suffix in range(65536)
                         if crc16(b"XY" + struct.pack("<H", suffix)) == target)
        self.assertNotEqual(collision, original)
        raw = fixture([("a.png", original, 0)])
        codec, source = HyPackArchiveCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        source.seek(16)
        source.write(collision)
        self.assertEqual(crc16(source.getvalue()[:-2]), int.from_bytes(raw[-2:], "little"))
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, BytesIO(), CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {}, BytesIO(), CONFIG)


if __name__ == "__main__":
    unittest.main()
