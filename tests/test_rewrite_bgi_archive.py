"""Owned synthetic ARC20 fixtures; no installed-game content."""
from io import BytesIO
import random
import struct
import unittest

from plugins.vn_bgi.archive import BgiArc20Codec, CHUNK, MAGIC, VARIANT
from plugins.vn_bgi.plugin import setup
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError

CONFIG = {"variant": VARIANT, "name_encoding": "cp932"}


def fixture(files=None):
    files = files if files is not None else [("first.bin", b"Owned synthetic bytes"), ("last.bin", b"Tail")]
    header = MAGIC + struct.pack("<I", len(files))
    directory, body = bytearray(), bytearray(b"PAD")
    for ordinal, (name, data) in enumerate(files):
        encoded = name.encode("cp932")
        if len(encoded) > 95:
            raise ValueError("Fixture name too long")
        # Nonzero name padding and opaque trailer deliberately expose accidental
        # normalization or dropping of undocumented bytes during rebuilding.
        raw_name = encoded + b"\0" + bytes([ordinal + 1]) * (95 - len(encoded))
        directory += raw_name + struct.pack("<II", len(body), len(data)) + bytes([ordinal + 17]) * 24
        body += data + b"GAP"
    return header + bytes(directory) + bytes(body) + b"TRAILING"


class Arc20Tests(unittest.TestCase):
    def read(self, codec, source, index, key):
        result = BytesIO()
        codec.read_member(source, index, key, result, CONFIG)
        return result.getvalue()

    def test_setup_registers_explicit_versioned_bgi_contracts(self):
        context = PluginContext("vn_bgi")
        setup(context)
        self.assertEqual(set(context.archive_codecs), {
            "vn_bgi:arc20",
            "vn_bgi:arc20-cbg1",
            "vn_bgi:arc20-dsc1",
            "vn_bgi:wonderful-cbg2-arc",
            "vn_bgi:wonderful-padded-alpha-arc",
            "vn_bgi:wonderful-exact-sprite-arc",
            "vn_bgi:wonderful-bgr24-edit-collision-arc",
            "vn_bgi:wonderful-gray8-edit-collision-arc",
            "vn_bgi:wonderful-gray8-mirrored-collision-arc",
        })
        self.assertEqual(set(context.image_codecs), {
            "vn_bgi:cbg1",
            "vn_bgi:cbg2-exact-promote-cbg1",
            "vn_bgi:cbg2-stock-color-alpha",
            "vn_bgi:wonderful-cbg2-alpha",
            "vn_bgi:wonderful-padded-alpha",
            "vn_bgi:wonderful-exact-sprite-alpha",
            "vn_bgi:wonderful-cbg2-bgr24-edit",
            "vn_bgi:wonderful-cbg2-gray8-edit",
        })
        self.assertEqual(set(context.package_codecs), {
            "vn_bgi:making-cbg-reviewed-loader-package",
            "vn_bgi:making-cbg-stock-color-alpha-package",
        })
        self.assertEqual(set(context.formats), {
            "vn_bgi:scenario1",
            "vn_bgi:scenario1-literal-runs",
            "vn_bgi:scenario1-strict-line-feed",
            "vn_bgi:wonderful-steam-base-v1",
            "vn_bgi:scenario1-fureraba-bold-header",
            "vn_bgi:scenario1-making-selectex",
            "vn_bgi:scenario1-making-glyph-selectex",
            "vn_bgi:scenario1-fureraba-terminal-d606-private",
            "vn_bgi:scenario1-fureraba-interior-d606-private",
            "vn_bgi:scenario1-fureraba-terminal-d015-private",
            "vn_bgi:scenario1-fureraba-edge-d015",
            "vn_bgi:scenario1-fureraba-extra-prologue-d015",
            "vn_bgi:scenario1-fureraba-extra-route-d015",
            "vn_bgi:scenario1-fureraba-fixed-punctuation",
            "vn_bgi:scenario1-fureraba-route-choices",
            "vn_bgi:scenario1-fureraba-story-choices",
            "vn_bgi:scenario1-fureraba-combined-text-scopes",
            "vn_bgi:scenario1-fureraba-locked-route-choice",
            "vn_bgi:scenario1-fureraba-window-caption",
            "vn_bgi:making-lovers-confirmation-text",
            "vn_bgi:scenario1-making-pairs",
            "vn_bgi:scenario1-making-selecth",
        })
        self.assertFalse(context.game_profiles)

    def test_inspection_is_directory_only_and_preserves_order(self):
        raw = fixture([("場所.bin", b"one"), ("a.bin", b"two")])
        data_start = 16 + 2 * 128

        class MetadataOnly(BytesIO):
            def read(self, amount=-1):
                assert 0 <= amount <= CHUNK
                assert self.tell() + amount <= data_start
                return super().read(amount)

        codec = BgiArc20Codec()
        index = codec.inspect(MetadataOnly(raw), CONFIG)
        self.assertEqual([m.name for m in index.members], ["場所.bin", "a.bin"])
        self.assertEqual([m.key for m in index.members], ["member-000000", "member-000001"])
        summary = codec.metadata_summary(MetadataOnly(raw), CONFIG)
        self.assertFalse(summary["payload_read"])
        self.assertEqual(summary["opaque_trailer_records"], 2)

    def test_raw_reads_and_bounded_short_reads(self):
        data = b"fixture" * 30000
        raw = fixture([("large.bin", data), ("empty.bin", b"")])

        class Bounded(BytesIO):
            def read(self, amount=-1):
                assert 0 <= amount <= CHUNK
                return super().read(min(amount, 991))

        codec, source = BgiArc20Codec(), Bounded(raw)
        index = codec.inspect(source, CONFIG)
        self.assertEqual(self.read(codec, source, index, index.members[0].key), data)
        self.assertEqual(self.read(codec, source, index, index.members[1].key), b"")

    def test_noop_and_identical_replacement_are_byte_exact(self):
        raw = fixture()
        codec, source = BgiArc20Codec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        for replacements in ({}, {index.members[0].key: BytesIO(b"Owned synthetic bytes")}):
            output = BytesIO()
            codec.rebuild(source, index, replacements, output, CONFIG)
            self.assertEqual(output.getvalue(), raw)

    def test_identical_replacement_with_different_short_read_boundaries_is_noop(self):
        class Short(BytesIO):
            def __init__(self, raw, block_size):
                super().__init__(raw)
                self.block_size = block_size
            def read(self, amount=-1):
                self.assert_bounded(amount)
                return super().read(min(amount, self.block_size))
            @staticmethod
            def assert_bounded(amount):
                assert 0 <= amount <= CHUNK

        data = b"owned bytes" * 1000
        raw = fixture([("a.bin", data)])
        codec, source, output = BgiArc20Codec(), Short(raw, 31), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {index.members[0].key: Short(data, 7)}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)

    def test_overlapping_and_aliased_payload_spans_are_rejected(self):
        for relative in (3, 4):
            raw = bytearray(fixture())
            struct.pack_into("<I", raw, 16 + 128 + 96, relative)
            with self.subTest(relative=relative), self.assertRaises(GameAssetError) as failure:
                BgiArc20Codec().inspect(BytesIO(raw), CONFIG)
            self.assertEqual(failure.exception.code, "overlap")

    def test_changed_rebuild_appends_and_patches_only_documented_fields(self):
        raw = fixture()
        codec, source, output = BgiArc20Codec(), BytesIO(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {index.members[0].key: BytesIO(b"changed fixture")}, output, CONFIG)
        rebuilt = output.getvalue()
        self.assertEqual(rebuilt[index.state.data_offset:len(raw)], raw[index.state.data_offset:])
        mutable_fields = set(range(16 + 96, 16 + 104))
        self.assertTrue(all(before == rebuilt[position] for position, before in enumerate(raw[:index.state.data_offset])
                            if position not in mutable_fields))
        again = codec.inspect(BytesIO(rebuilt), CONFIG)
        self.assertEqual(again.members[0].state.offset, len(raw))
        self.assertEqual(again.members[1].state, index.members[1].state)
        self.assertEqual(self.read(codec, BytesIO(rebuilt), again, again.members[0].key), b"changed fixture")
        self.assertEqual(self.read(codec, BytesIO(rebuilt), again, again.members[1].key), b"Tail")

    def test_unsupported_inner_formats_fail_before_output(self):
        for prefix, kind in ((b"DSC FORMAT 1.00\0", "DSC"), (b"CompressedBG___", "CBG"),
                             (b"CBG", "CBG"), (b"BSE 1.0\0", "BSE")):
            with self.subTest(kind=kind, prefix=prefix):
                codec, source = BgiArc20Codec(), BytesIO(fixture([("opaque.bin", prefix + bytes(64))]))
                index = codec.inspect(source, CONFIG)
                output = BytesIO()
                with self.assertRaises(GameAssetError) as failure:
                    codec.read_member(source, index, index.members[0].key, output, CONFIG)
                self.assertEqual(failure.exception.code, "inner_format")
                self.assertEqual(output.getvalue(), b"")
                self.assertEqual(codec.header_summary(source, index, CONFIG)["categories"], {kind: 1})
                output = BytesIO()
                codec.rebuild(source, index, {}, output, CONFIG)
                self.assertEqual(output.getvalue(), source.getvalue())
                output = BytesIO()
                with self.assertRaises(GameAssetError):
                    codec.rebuild(source, index, {index.members[0].key: BytesIO(b"changed")}, output, CONFIG)
                self.assertFalse(output.getvalue())

    def test_transformed_replacement_is_rejected(self):
        codec, source, output = BgiArc20Codec(), BytesIO(fixture()), BytesIO()
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {index.members[0].key: BytesIO(b"BSE 1.0\0")}, output, CONFIG)
        self.assertFalse(output.getvalue())

    def test_names_and_collisions_rejected(self):
        for name in ("../outside.bin", "/absolute.bin", "C:/drive.bin", "back\\slash.bin", "CON.txt", "bad. "):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                BgiArc20Codec().inspect(BytesIO(fixture([(name, b"owned")])), CONFIG)
        with self.assertRaises(GameAssetError):
            BgiArc20Codec().inspect(BytesIO(fixture([("A.bin", b"a"), ("a.bin", b"b")])), CONFIG)
        bad = bytearray(fixture())
        bad[16:18] = b"\x81\0"
        with self.assertRaises(GameAssetError):
            BgiArc20Codec().inspect(BytesIO(bad), CONFIG)

    def test_variant_bounds_and_budget_mutations_rejected(self):
        for mutation in ("magic", "count", "directory", "offset", "length", "member_budget"):
            with self.subTest(mutation=mutation):
                raw = bytearray(fixture())
                if mutation == "magic":
                    raw[:12] = b"PackFile    "
                elif mutation == "count":
                    struct.pack_into("<I", raw, 12, 100001)
                elif mutation == "directory":
                    struct.pack_into("<I", raw, 12, 100)
                elif mutation == "offset":
                    struct.pack_into("<I", raw, 16 + 96, 0xffffffff)
                elif mutation == "length":
                    struct.pack_into("<I", raw, 16 + 100, len(raw))
                else:
                    struct.pack_into("<I", raw, 16 + 100, 256 * 1024**2 + 1)
                with self.assertRaises(GameAssetError):
                    BgiArc20Codec().inspect(BytesIO(raw), CONFIG)

    def test_source_metadata_and_size_mutation_rejected(self):
        for mutation in ("index", "length"):
            source, codec = BytesIO(fixture()), BgiArc20Codec()
            index = codec.inspect(source, CONFIG)
            if mutation == "index":
                source.seek(16 + 120)
                source.write(b"X")
            else:
                source.seek(0, 2)
                source.write(b"X")
            with self.assertRaises(GameAssetError) as failure:
                self.read(codec, source, index, index.members[0].key)
            self.assertEqual(failure.exception.code, "conflict")

    def test_replacement_mutation_detected(self):
        class Mutating(BytesIO):
            calls = 0
            def read(self, amount=-1):
                self.calls += 1
                original = super().read(amount)
                return b"Z" * len(original) if self.calls >= 4 else original

        codec, source, output = BgiArc20Codec(), BytesIO(fixture([("a.bin", b"x")])), BytesIO()
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as failure:
            codec.rebuild(source, index, {index.members[0].key: Mutating(b"y")}, output, CONFIG)
        self.assertEqual(failure.exception.code, "conflict")

    def test_cancellation_and_aliases_fail(self):
        codec, source = BgiArc20Codec(), BytesIO(fixture([("large.bin", b"x" * 1024**2)]))
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {index.members[0].key: source}, BytesIO(), CONFIG)
        output = BytesIO()
        codec.cancellation = Cancellation(lambda: bool(output.getvalue()))
        with self.assertRaises(PluginError) as failure:
            codec.read_member(source, index, index.members[0].key, output, CONFIG)
        self.assertEqual(failure.exception.code, "cancelled")
        self.assertTrue(0 < len(output.getvalue()) < 1024**2)

    def test_config_and_unknown_member_rejected(self):
        codec, source = BgiArc20Codec(), BytesIO(fixture())
        for invalid in ({}, {"variant": "auto", "name_encoding": "cp932"},
                        {"variant": VARIANT, "name_encoding": "auto"}, {**CONFIG, "filter": "custom"}):
            with self.assertRaises(GameAssetError):
                codec.inspect(source, invalid)
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.read(codec, source, index, "unknown")
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {"unknown": BytesIO()}, output, CONFIG)
        self.assertFalse(output.getvalue())

    def test_bounded_truncation_and_deterministic_fuzz(self):
        seed, codec, generator = fixture(), BgiArc20Codec(), random.Random(658621)
        corpus = [seed[:offset] for offset in range(len(seed))]
        for _ in range(100):
            raw = bytearray(seed)
            for _ in range(generator.randint(1, 4)):
                raw[generator.randrange(len(raw))] ^= generator.randrange(1, 256)
            corpus.append(bytes(raw))
        for raw in corpus:
            try:
                source = BytesIO(raw)
                index = codec.inspect(source, CONFIG)
                for member in index.members:
                    self.read(codec, source, index, member.key)
            except GameAssetError:
                pass


if __name__ == "__main__":
    unittest.main()
