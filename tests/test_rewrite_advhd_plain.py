"""GPL-3.0-only. Generated WillV2 bytes; no games, archived code or network."""
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
from threading import Barrier
from types import MappingProxyType
import unittest
from unittest.mock import patch

from scriptneko.sdk import ArchiveIndex, GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_advhd_plain import archive
from plugins.vn_advhd_plain.archive import CONFIG, WillV2ArchiveCodec
from plugins.vn_advhd_plain.plugin import PNGCodec


def fixture(entries=None, *, gap=b"", trailer=b""):
    entries = entries or [("one.png", b"owned first"), ("opaque.pna", b"PNAP opaque payload"),
                          ("two.MOS", b"owned second"), ("script.ws2", b"opaque script bytes")]
    table, body = bytearray(), bytearray(gap)
    for name, data in entries:
        table.extend(struct.pack("<II", len(data), len(body)))
        table.extend(name.encode("utf-16-le") + b"\0\0")
        body.extend(data)
    return struct.pack("<iI", len(entries), len(table)) + bytes(table) + bytes(body) + trailer


def records(raw):
    """Independent small fixture oracle: do not invoke the production parser."""
    count, size = struct.unpack_from("<iI", raw)
    offset, result = 8, []
    for _ in range(count):
        start = offset
        amount, relative = struct.unpack_from("<II", raw, offset)
        offset += 8
        begin = offset
        while raw[offset:offset + 2] != b"\0\0":
            offset += 2
        name = raw[begin:offset].decode("utf-16-le")
        offset += 2
        result.append((name, amount, size + 8 + relative, start, raw[start:offset]))
    assert offset == size + 8
    return result


class CallbackSink(BytesIO):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def write(self, raw):
        result = super().write(raw)
        self.callback()
        self.seek(0)
        return result


class WillV2Tests(unittest.TestCase):
    def test_native_noop_equal_fixed_order_append_and_full_opaque_preservation(self):
        raw = fixture(gap=b"opaque prefix gap", trailer=b"unknown trailer")
        codec, source = WillV2ArchiveCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        self.assertEqual([m.name for m in index.members], ["one.png", "two.MOS"])
        self.assertEqual(len(index.state.entries), 4)
        for replacements in ({}, {index.members[0].key: BytesIO(b"owned first")}):
            output = BytesIO()
            codec.rebuild(source, index, replacements, output, CONFIG)
            self.assertEqual(output.getvalue(), raw)
        # Caller mapping order must never dictate native append order.
        output = BytesIO()
        codec.rebuild(source, index, {index.members[1].key: BytesIO(b"second edit"),
                                     index.members[0].key: BytesIO(b"first edit")}, output, CONFIG)
        built, old = output.getvalue(), records(raw)
        new = records(built)
        base = 8 + struct.unpack_from("<I", raw, 4)[0]
        self.assertEqual(built[:8], raw[:8])
        self.assertEqual(built[base:len(raw)], raw[base:])
        self.assertEqual(built[len(raw):], b"first editsecond edit")
        for ordinal in range(4):
            if ordinal in (0, 2):
                self.assertEqual(new[ordinal][4][8:], old[ordinal][4][8:])
            else:
                self.assertEqual(new[ordinal], old[ordinal])
        self.assertEqual(new[0][2], len(raw))
        self.assertEqual(new[2][2], len(raw) + len(b"first edit"))
        fresh = WillV2ArchiveCodec().inspect(BytesIO(built), CONFIG)
        extracted = BytesIO()
        codec.read_member(BytesIO(built), fresh, fresh.members[1].key, extracted, CONFIG)
        self.assertEqual(extracted.getvalue(), b"second edit")
        for key in ("member-000001", "member-000003", "member-000004", "member-00000１", "0", 0):
            with self.subTest(key=key), self.assertRaises(GameAssetError):
                codec.rebuild(source, index, {key: BytesIO(b"x")}, BytesIO(), CONFIG)

    def test_png_under_mos_is_explicit_png_and_preserves_unknown_payloads(self):
        raster = PNGCodec()
        png = encode_rgba_png(2, 2, b"\x10\x20\x30\xff" * 4)
        raw = fixture([("owned.MOS", png), ("script.json", b"unknown stored text"), ("frame.pna", b"PNAPopaque")])
        codec, source = WillV2ArchiveCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        self.assertEqual([m.name for m in index.members], ["owned.MOS"])
        doc = raster.decode(png, {"format": "png"})
        self.assertEqual(raster.encode(doc, {}, {"format": "png"}), png)
        self.assertEqual(raster.encode(doc, {doc.frames[0].frame_id: doc.frames[0].png}, {"format": "png"}), png)
        width, height, pixels = decode_png_rgba(doc.frames[0].png)
        changed = bytes([pixels[0] ^ 1]) + pixels[1:]
        native = raster.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(width, height, changed)}, {"format": "png"})
        output = BytesIO()
        codec.rebuild(source, index, {index.members[0].key: BytesIO(native)}, output, CONFIG)
        fresh = codec.inspect(BytesIO(output.getvalue()), CONFIG)
        extracted = BytesIO()
        codec.read_member(BytesIO(output.getvalue()), fresh, fresh.members[0].key, extracted, CONFIG)
        self.assertEqual(decode_png_rgba(raster.decode(extracted.getvalue(), {"format": "png"}).frames[0].png)[2], changed)
        for config in ({}, {"format": "bmp"}, {"format": "png", "extra": 1}, {"format": True}):
            with self.assertRaises(GameAssetError): raster.decode(png, config)

    def test_malformed_headers_directory_bounds_unicode_names_and_overlaps(self):
        raw = fixture()
        mutations = []
        for offset, value in ((0, struct.pack("<i", 0)), (0, struct.pack("<i", -1)),
                              (0, struct.pack("<i", 100001)), (4, struct.pack("<I", 0xffffffff)),
                              (8, struct.pack("<I", 0)), (12, struct.pack("<I", 0xffffffff)),
                              (16, b"\x00\xd8")):
            changed = bytearray(raw)
            changed[offset:offset + len(value)] = value
            mutations.append(bytes(changed))
        second_start = records(raw)[1][3]
        alias = bytearray(raw)
        struct.pack_into("<I", alias, second_start + 4, 0)
        mutations += [bytes(alias), raw[:7], raw[:-1]]
        count, size = struct.unpack_from("<iI", raw)
        mutations.append(struct.pack("<iI", count, size + 2) + raw[8:8 + size] + b"xx" + raw[8 + size:])
        for value in mutations:
            with self.subTest(sha=sha256(value).hexdigest()), self.assertRaises(GameAssetError):
                WillV2ArchiveCodec().inspect(BytesIO(value), CONFIG)
        for name in ("../escape.png", "a/b.png", "a\\b.png", "con.png", "x*.png", "trailing.png.",
                     "trailing.png ", "control\x7f.png", "", "one\x00.png"):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                WillV2ArchiveCodec().inspect(BytesIO(fixture([(name, b"x")])), CONFIG)
        for names in (("one.png", "ONE.PNG"), ("é.png", "e\u0301.png")):
            with self.assertRaises(GameAssetError):
                WillV2ArchiveCodec().inspect(BytesIO(fixture([(n, b"x") for n in names])), CONFIG)

    def test_explicit_configuration_and_limits_before_output(self):
        raw, codec = fixture(), WillV2ArchiveCodec()
        for config in ({}, {"variant": "will-v1"}, {"variant": True}, {"variant": CONFIG["variant"], "extra": 0}, []):
            with self.assertRaises(GameAssetError): codec.inspect(BytesIO(raw), config)
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        for symbol, maximum in (("MAX_BYTES", len(raw) - 1), ("MAX_MEMBERS", 1), ("MAX_METADATA", 10), ("MAX_MEMBER", 1)):
            with patch.object(archive, symbol, maximum), self.subTest(symbol=symbol), self.assertRaises(GameAssetError):
                codec.inspect(source, CONFIG)
        for value in (b"", b"x" * 11):
            output = BytesIO()
            with patch.object(archive, "MAX_PREPARED", 10), self.assertRaises(GameAssetError):
                codec.rebuild(source, index, {index.members[0].key: BytesIO(value)}, output, CONFIG)
            self.assertEqual(output.getvalue(), b"")
        with patch.object(archive, "MAX_BYTES", len(raw) + 2), self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {index.members[0].key: BytesIO(b"longer")}, BytesIO(), CONFIG)

    def test_snapshot_lookup_types_forgery_cache_hit_and_eviction(self):
        for evict in (False, True):
            for target in ("hash", "entries", "extent", "lookup", "bool", "member-name"):
                codec, source = WillV2ArchiveCodec(), BytesIO(fixture())
                index = codec.inspect(source, CONFIG)
                if evict:
                    keep = [codec.inspect(BytesIO(fixture()), CONFIG) for _ in range(archive.MAX_PROOFS + 1)]
                    self.assertTrue(keep)
                    self.assertNotIn(id(index), codec._proofs)
                if target == "hash": object.__setattr__(index.state, "source_sha256", bytes(32))
                if target == "entries": object.__setattr__(index.state, "entries", ())
                if target == "extent": object.__setattr__(index.members[0].state, "offset", 0)
                if target == "lookup": object.__setattr__(index, "_members_by_key", MappingProxyType({index.members[0].key: index.members[-1]}))
                if target == "bool": object.__setattr__(index.state, "size", True)
                if target == "member-name": object.__setattr__(index.members[0], "name", "forged.png")
                with self.subTest(evict=evict, target=target), self.assertRaises(GameAssetError):
                    codec.read_member(source, index, "member-000000", BytesIO(), CONFIG)
        codec, source = WillV2ArchiveCodec(), BytesIO(fixture())
        index = codec.inspect(source, CONFIG)
        private = codec._proofs[id(index)][1]
        self.assertIsNot(private[3], index.state.entries)
        self.assertIsNot(private[3][0], index.state.entries[0])
        forged = ArchiveIndex(index.codec_id, index.members, replace(index.state, source_sha256=bytes(32)))
        with self.assertRaises(GameAssetError): codec.rebuild(source, forged, {}, BytesIO(), CONFIG)

    def test_cached_read_fresh_selected_and_literal_metadata_whole_rebuild_sha(self):
        raw = fixture()
        for location in (records(raw)[0][2], records(raw)[1][2], 16):
            codec, source = WillV2ArchiveCodec(), BytesIO(raw)
            index = codec.inspect(source, CONFIG)
            source.seek(location)
            source.write(bytes([raw[location] ^ 1]))
            if location != records(raw)[1][2]:
                with self.assertRaises(GameAssetError):
                    codec.read_member(source, index, index.members[0].key, BytesIO(), CONFIG)
            output = BytesIO()
            with self.assertRaises(GameAssetError): codec.rebuild(source, index, {}, output, CONFIG)
            self.assertEqual(output.getvalue(), b"")

    def test_cursors_config_mapping_snapshot_callbacks_are_frozen(self):
        raw = fixture([("large.png", bytes(range(256)) * 800), ("opaque.pna", b"unselected")])
        codec, source = WillV2ArchiveCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        class Move:
            def check(self): source.seek(0)
        codec.cancellation = Move()
        output = CallbackSink(lambda: source.seek(0))
        codec.read_member(source, index, index.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), bytes(range(256)) * 800)
        replacement, config = {index.members[0].key: BytesIO(b"changed")}, dict(CONFIG)
        def mutate():
            source.seek(0)
            replacement.clear()
            config.clear()
            object.__setattr__(index.state, "directory", b"forged")
            object.__setattr__(index.members[0].state, "offset", 0)
        output = CallbackSink(mutate)
        codec.rebuild(source, index, replacement, output, config)
        built = output.getvalue()
        new = records(built)[0]
        self.assertEqual(built[new[2]:new[2] + new[1]], b"changed")
        self.assertEqual(source.getvalue(), raw)

    def test_mapping_items_can_mutate_public_snapshot_but_not_captured_plan(self):
        raw, codec = fixture(), WillV2ArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        class Mutate(Mapping):
            def __iter__(self): return iter(("member-000000",))
            def __len__(self): return 1
            def __getitem__(self, key): return source
            def items(self):
                object.__setattr__(index.state, "entries", ())
                object.__setattr__(index.members[0].state, "offset", 0)
                return (("member-000000", BytesIO(b"captured")),)
        output = BytesIO()
        codec.rebuild(source, index, Mutate(), output, CONFIG)
        built = output.getvalue()
        first = records(built)[0]
        self.assertEqual(built[first[2]:first[2] + first[1]], b"captured")
        self.assertEqual(source.getvalue(), raw)

    def test_read_output_callback_cannot_redirect_member(self):
        raw, codec = fixture([("a.png", b"AAAA"), ("b.png", b"BBBB")]), WillV2ArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        def mutate(): object.__setattr__(index.members[0].state, "offset", index.members[1].state.offset)
        output = CallbackSink(mutate)
        codec.read_member(source, index, index.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), b"AAAA")

    def test_short_reads_write_refusal_and_cancellation(self):
        class Short(BytesIO):
            def read(self, count=-1): return super().read(min(count, 7))
        raw, codec = fixture(), WillV2ArchiveCodec()
        source = Short(raw)
        index = codec.inspect(source, CONFIG)
        output = BytesIO()
        codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)
        class Stop:
            def check(self): raise RuntimeError("owned cancellation")
        codec.cancellation = Stop()
        with self.assertRaisesRegex(RuntimeError, "owned cancellation"): codec.inspect(source, CONFIG)
        class Reject(BytesIO):
            def write(self, data): return 0
        codec.cancellation = None
        with self.assertRaises(GameAssetError): codec.rebuild(source, index, {}, Reject(), CONFIG)

    def test_filesystem_aliases_including_inherited_descriptor(self):
        raw, codec = fixture(), WillV2ArchiveCodec()
        with tempfile.TemporaryDirectory(prefix="owned-advhd-alias-") as temporary:
            path, destination = Path(temporary) / "owned.arc", Path(temporary) / "out"
            path.write_bytes(raw)
            with path.open("rb") as a, path.open("rb") as b, destination.open("w+b") as out:
                index = codec.inspect(a, CONFIG)
                class Inherited(BytesIO):
                    def fileno(self): return b.fileno()
                for alias in (a, b, Inherited()):
                    with self.assertRaises(GameAssetError): codec.rebuild(a, index, {}, alias, CONFIG)
                    with self.assertRaises(GameAssetError): codec.read_member(a, index, index.members[0].key, alias, CONFIG)
                    with self.assertRaises(GameAssetError): codec.rebuild(a, index, {index.members[0].key: alias}, out, CONFIG)
                with self.assertRaises(GameAssetError): codec.rebuild(a, index, {index.members[0].key: out}, out, CONFIG)
            self.assertEqual(path.read_bytes(), raw)

    def test_source_mutation_from_output_is_detected_before_success(self):
        raw, codec = fixture(), WillV2ArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        def mutate():
            source.seek(records(raw)[1][2])
            source.write(b"X")
        with self.assertRaises(GameAssetError): codec.rebuild(source, index, {}, CallbackSink(mutate), CONFIG)

    def test_mutation_after_last_original_body_write_is_still_detected(self):
        raw, codec = fixture(), WillV2ArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        calls = 0
        def mutate():
            nonlocal calls
            calls += 1
            if calls == 3:  # Header, full directory, then the complete old body.
                source.seek(records(raw)[1][2])
                source.write(b"X")
        with self.assertRaises(GameAssetError): codec.rebuild(source, index, {}, CallbackSink(mutate), CONFIG)
        self.assertEqual(calls, 3)

    def test_configuration_and_png_replacements_use_captured_items_only(self):
        class ItemsOnly(Mapping):
            def __init__(self, pair): self.pair = pair
            def __iter__(self): raise AssertionError("Do not reread the mapping")
            def __len__(self): return 1
            def __getitem__(self, key): raise AssertionError("Do not reread the mapping")
            def items(self): return (self.pair,)
        codec = WillV2ArchiveCodec()
        source = BytesIO(fixture([("日本語.png", b"owned")]))
        index = codec.inspect(source, ItemsOnly(("variant", CONFIG["variant"])))
        self.assertEqual(index.members[0].name, "日本語.png")
        extracted = BytesIO()
        codec.read_member(source, index, index.members[0].key, extracted, ItemsOnly(("variant", CONFIG["variant"])))
        self.assertEqual(extracted.getvalue(), b"owned")
        png = encode_rgba_png(1, 1, b"\x10\x20\x30\xff")
        raster = PNGCodec()
        doc = raster.decode(png, ItemsOnly(("format", "png")))
        self.assertEqual(raster.encode(doc, ItemsOnly((doc.frames[0].frame_id, png)), ItemsOnly(("format", "png"))), png)

    def test_shared_registry_concurrent_sources_and_bounded_atomic_eviction(self):
        codec, barrier = WillV2ArchiveCodec(), Barrier(4)
        def work(worker):
            barrier.wait()
            for serial in range(8):
                payload = f"owned-{worker}-{serial}".encode()
                source = BytesIO(fixture([("one.png", payload)]))
                index = codec.inspect(source, CONFIG)
                output = BytesIO()
                codec.read_member(source, index, index.members[0].key, output, CONFIG)
                self.assertEqual(output.getvalue(), payload)
        with patch.object(archive, "MAX_PROOF_BYTES", 1700), ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(work, range(4)))
            self.assertLessEqual(codec._proof_bytes, 1700)
            self.assertLessEqual(len(codec._proofs), archive.MAX_PROOFS)
            self.assertEqual(codec._proof_bytes, sum(row[2] for row in codec._proofs.values()))
        with patch.object(archive, "MAX_PROOF_BYTES", 1):
            index = codec.inspect(BytesIO(fixture()), CONFIG)
            self.assertNotIn(id(index), codec._proofs)


if __name__ == "__main__": unittest.main()
