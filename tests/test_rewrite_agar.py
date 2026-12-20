"""Owned synthetic AGAR fixtures, independent of installed-game content."""
from io import BytesIO
import random
import struct
import unittest

from plugins.vn_agar.archive import AgarWadCodec, CHUNK, VARIANT
from plugins.vn_agar.plugin import setup
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError

CONFIG = {"variant": VARIANT, "name_encoding": "utf-8"}


def text(value, encoding):
    raw = value.encode(encoding)
    return struct.pack("<I", len(raw)) + raw


def fixture(files=None, *, version=(1, 1), extra_header=0, child_kind=0, root_name="", encoding="utf-8"):
    files = files if files is not None else [("assets/z.bin", b"Owned AGAR fixture"), ("assets/a.bin", b"Last")]
    metadata = bytearray(b"AGAR" + struct.pack("<III", *version, extra_header) + struct.pack("<I", len(files)))
    body = bytearray(b"PAD")
    for name, data in files:
        metadata += text(name, encoding) + struct.pack("<QQ", len(data), len(body))
        body += data + b"GAP"
    metadata += struct.pack("<I", 2)
    metadata += text(root_name, encoding) + struct.pack("<I", len(files))
    for name, _ in files:
        metadata += text(name, encoding) + bytes([child_kind])
    metadata += text("empty-directory", encoding) + struct.pack("<I", 0)
    return bytes(metadata) + bytes(body) + b"TAIL"


class AgarTests(unittest.TestCase):
    def read(self, codec, source, index, key, config=CONFIG):
        output = BytesIO()
        codec.read_member(source, index, key, output, config)
        return output.getvalue()

    def test_setup_registers_explicit_containers_and_fixed_byte_text_without_profile(self):
        context = PluginContext("vn_agar")
        setup(context)
        self.assertEqual(set(context.archive_codecs), {'vn_agar:wad','vn_agar:pak','vn_agar:dr2-us-direct-lin-mirror-wad'})
        self.assertEqual(set(context.formats), {'vn_agar:lin2-fixed-text','vn_agar:dr2-fixed-lin','vn_agar:dr2-localization-common-literals'})
        self.assertEqual(set(context.image_codecs), {'vn_agar:dr2-tga','vn_agar:dr2-direct-icons','vn_agar:dr2-direct-icns','vn_agar:dr2-pak-tga'})
        self.assertFalse(context.game_profiles)

    def test_metadata_only_names_order_tree_and_relative_offsets(self):
        raw = fixture()
        baseline = AgarWadCodec().inspect(BytesIO(raw), CONFIG)
        end = len(baseline.state.metadata)

        class MetadataOnly(BytesIO):
            def read(self, amount=-1):
                assert 0 <= amount <= CHUNK
                assert self.tell() + amount <= end
                return super().read(amount)

        codec = AgarWadCodec()
        index = codec.inspect(MetadataOnly(raw), CONFIG)
        self.assertEqual([m.name for m in index.members], ["assets/z.bin", "assets/a.bin"])
        self.assertEqual([m.key for m in index.members], ["member-000000", "member-000001"])
        self.assertEqual(index.members[0].state.offset, end + 3)
        summary = codec.metadata_summary(MetadataOnly(raw), CONFIG)
        self.assertEqual(summary["directory_count"], 2)
        self.assertEqual(summary["child_count"], 2)
        self.assertFalse(summary["payload_read"])

    def test_bounded_short_reads_and_empty_members(self):
        data = b"opaque bytes" * 25000
        raw = fixture([("large.bin", data), ("empty.bin", b"")])

        class Bounded(BytesIO):
            def read(self, amount=-1):
                assert 0 <= amount <= CHUNK
                return super().read(min(amount, 991))

        codec, source = AgarWadCodec(), Bounded(raw)
        index = codec.inspect(source, CONFIG)
        self.assertEqual(self.read(codec, source, index, index.members[0].key), data)
        self.assertEqual(self.read(codec, source, index, index.members[1].key), b"")

    def test_noop_and_identical_replacement_are_byte_exact(self):
        raw = fixture()
        codec, source = AgarWadCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        for replacements in ({}, {index.members[0].key: BytesIO(b"Owned AGAR fixture")}):
            output = BytesIO()
            codec.rebuild(source, index, replacements, output, CONFIG)
            self.assertEqual(output.getvalue(), raw)

    def test_noop_uses_exact_comparison_across_different_short_read_sizes(self):
        class Short(BytesIO):
            def __init__(self, data, block_size):
                super().__init__(data)
                self.block_size = block_size
            def read(self, amount=-1):
                assert 0 <= amount <= CHUNK
                return super().read(min(amount, self.block_size))
        data = b"own bytes" * 1000
        raw = fixture([("data.bin", data)])
        codec, source, output = AgarWadCodec(), Short(raw, 31), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {index.members[0].key: Short(data, 7)}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)

    def test_overlapping_or_aliased_data_spans_fail_closed(self):
        raw = fixture()
        index = AgarWadCodec().inspect(BytesIO(raw), CONFIG)
        for relative in (3, 4):
            mutated = bytearray(raw)
            struct.pack_into("<Q", mutated, index.members[1].state.field_position + 8, relative)
            with self.subTest(relative=relative), self.assertRaises(GameAssetError) as failure:
                AgarWadCodec().inspect(BytesIO(mutated), CONFIG)
            self.assertEqual(failure.exception.code, "overlap")

    def test_changed_roundtrip_preserves_directory_bytes_and_unchanged_offsets(self):
        raw = fixture()
        codec, source, output = AgarWadCodec(), BytesIO(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {index.members[0].key: BytesIO(b"changed owned fixture")}, output, CONFIG)
        rebuilt = output.getvalue()
        again = codec.inspect(BytesIO(rebuilt), CONFIG)
        self.assertEqual(again.members[0].state.offset, len(raw))
        self.assertEqual(again.members[1].state, index.members[1].state)
        self.assertEqual(rebuilt[len(index.state.metadata):len(raw)], raw[len(index.state.metadata):])
        patched = set(range(index.members[0].state.field_position, index.members[0].state.field_position + 16))
        self.assertTrue(all(value == rebuilt[position] for position, value in enumerate(index.state.metadata) if position not in patched))
        self.assertEqual(self.read(codec, BytesIO(rebuilt), again, again.members[0].key), b"changed owned fixture")
        self.assertEqual(self.read(codec, BytesIO(rebuilt), again, again.members[1].key), b"Last")

    def test_inner_script_image_and_pak_bytes_are_opaque(self):
        files = [("scene.lin", b"OWNED fake LIN"), ("assets.pak", b"OWNED fake PAK"), ("image.btx", b"OWNED fake image")]
        codec, source = AgarWadCodec(), BytesIO(fixture(files))
        index = codec.inspect(source, CONFIG)
        for member, (_, data) in zip(index.members, files):
            self.assertEqual(self.read(codec, source, index, member.key), data)
        self.assertEqual(codec.metadata_summary(source, CONFIG)["inner_formats_decoded"], 0)

    def test_wrong_magic_version_header_and_directory_flags_rejected(self):
        variants = [fixture(version=(1, 0)), fixture(version=(2, 1)), fixture(extra_header=1),
                    fixture(child_kind=2), fixture(root_name="../unsafe")]
        variants.append(b"PWAD" + fixture()[4:])
        for raw in variants:
            with self.subTest(prefix=raw[:16]), self.assertRaises(GameAssetError):
                AgarWadCodec().inspect(BytesIO(raw), CONFIG)

    def test_encoding_is_explicit_and_lossless(self):
        for encoding in ("utf-8", "cp932"):
            config = {"variant": VARIANT, "name_encoding": encoding}
            raw = fixture([("text/場所.bin", b"owned")], encoding=encoding)
            codec, source, output = AgarWadCodec(), BytesIO(raw), BytesIO()
            index = codec.inspect(source, config)
            self.assertEqual(index.members[0].name, "text/場所.bin")
            codec.rebuild(source, index, {}, output, config)
            self.assertEqual(output.getvalue(), raw)
        raw = bytearray(fixture())
        raw[24] = 0xff
        with self.assertRaises(GameAssetError):
            AgarWadCodec().inspect(BytesIO(raw), CONFIG)

    def test_safe_paths_and_case_collisions_enforced(self):
        for name in ("../outside.bin", "/absolute.bin", "C:/drive.bin", "back\\slash.bin", "CON.bin", "trailing. "):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                AgarWadCodec().inspect(BytesIO(fixture([(name, b"owned")])), CONFIG)
        with self.assertRaises(GameAssetError):
            AgarWadCodec().inspect(BytesIO(fixture([("A.bin", b"one"), ("a.bin", b"two")])), CONFIG)

    def test_counts_name_lengths_members_and_offset_budgets(self):
        base = fixture()
        codec = AgarWadCodec()
        baseline = codec.inspect(BytesIO(base), CONFIG)
        for mutation in ("files", "name", "member", "offset", "directories", "children"):
            raw = bytearray(base)
            if mutation == "files":
                struct.pack_into("<I", raw, 16, 100001)
            elif mutation == "name":
                struct.pack_into("<I", raw, 20, 0xffffffff)
            elif mutation == "member":
                struct.pack_into("<Q", raw, baseline.members[0].state.field_position, 256 * 1024**2 + 1)
            elif mutation == "offset":
                struct.pack_into("<Q", raw, baseline.members[0].state.field_position + 8, 0xffffffffffffffff)
            else:
                files_end = 20 + sum(4 + len(name.encode()) + 16 for name in ("assets/z.bin", "assets/a.bin"))
                struct.pack_into("<I", raw, files_end if mutation == "directories" else files_end + 8,
                                 100001 if mutation == "directories" else 200001)
            with self.subTest(mutation=mutation), self.assertRaises(GameAssetError):
                codec.inspect(BytesIO(raw), CONFIG)

    def test_source_and_replacement_mutation_detected(self):
        for change_size in (False, True):
            codec, source = AgarWadCodec(), BytesIO(fixture())
            index = codec.inspect(source, CONFIG)
            source.seek(0, 2) if change_size else source.seek(24)
            source.write(b"X")
            with self.assertRaises(GameAssetError) as failure:
                self.read(codec, source, index, index.members[0].key)
            self.assertEqual(failure.exception.code, "conflict")

        class Mutating(BytesIO):
            calls = 0
            def read(self, amount=-1):
                self.calls += 1
                data = super().read(amount)
                return b"Z" * len(data) if self.calls >= 3 else data

        codec, source, output = AgarWadCodec(), BytesIO(fixture([("a.bin", b"x")])), BytesIO()
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as failure:
            codec.rebuild(source, index, {index.members[0].key: Mutating(b"y")}, output, CONFIG)
        self.assertEqual(failure.exception.code, "conflict")

    def test_config_aliases_unknown_keys_and_cancellation(self):
        codec, source = AgarWadCodec(), BytesIO(fixture([("large.bin", b"x" * 1024**2)]))
        for bad in ({}, {"variant": "auto", "name_encoding": "utf-8"}, {**CONFIG, "filter": "x"}):
            with self.assertRaises(GameAssetError):
                codec.inspect(source, bad)
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {index.members[0].key: source}, BytesIO(), CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {"unknown": BytesIO()}, BytesIO(), CONFIG)
        output = BytesIO()
        # Trigger after real output, independent of metadata validation checks.
        codec.cancellation = Cancellation(lambda: bool(output.getvalue()))
        with self.assertRaises(PluginError) as failure:
            codec.read_member(source, index, index.members[0].key, output, CONFIG)
        self.assertEqual(failure.exception.code, "cancelled")
        self.assertTrue(0 < len(output.getvalue()) < 1024**2)

    def test_empty_archive_and_deterministic_fuzz(self):
        codec, source = AgarWadCodec(), BytesIO(fixture([]))
        self.assertEqual(codec.inspect(source, CONFIG).members, ())
        raw, generator = fixture(), random.Random(413421)
        corpus = [raw[:offset] for offset in range(len(raw))]
        for _ in range(150):
            mutated = bytearray(raw)
            for _ in range(generator.randint(1, 4)):
                mutated[generator.randrange(len(mutated))] ^= generator.randrange(1, 256)
            corpus.append(bytes(mutated))
        for data in corpus:
            try:
                source = BytesIO(data)
                index = codec.inspect(source, CONFIG)
                for member in index.members:
                    self.read(codec, source, index, member.key)
            except GameAssetError:
                pass


if __name__ == "__main__":
    unittest.main()
