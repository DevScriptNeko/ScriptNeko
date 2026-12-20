"""Owned synthetic clear LUCA PAK fixtures, without original scripts/images."""
from dataclasses import replace
from io import BytesIO, StringIO
import json
from pathlib import Path
import random
import struct
import tempfile
from types import MappingProxyType
import unittest

from plugin_manifest import validate_manifest
from plugins.vn_luca.archive import CHUNK, LucaPakCodec, VARIANT, _aliases, _length, _write
from plugins.vn_luca.plugin import setup
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError

CONFIG = {"variant": VARIANT, "name_encoding": "utf-8"}


def fixture(files=None, *, named=True, block_size=4, unknown_padding=False):
    files = files if files is not None else [("z.bin", b"Owned LUCA fixture"), ("a.bin", b"Last")]
    names = b"".join(name.encode() + b"\0" for name, _ in files) if named else b""
    fixed_end = 40 + 8 * len(files)
    data_offset = ((fixed_end + len(names) + block_size - 1) // block_size + 1) * block_size
    header = struct.pack("<9I", data_offset, len(files), 7, block_size, 0, 0, 0, 0, 512 if named else 0)
    metadata = bytearray(header + struct.pack("<I", fixed_end if named else 0))
    body = bytearray()
    for _, data in files:
        start = data_offset + len(body) if data else 0
        metadata += struct.pack("<II", start // block_size, len(data))
        body += data
        body += bytes((-len(body)) % block_size)
    metadata += names
    metadata += bytes(data_offset - len(metadata))
    if unknown_padding:
        metadata[-1] = 0x42
    return bytes(metadata) + bytes(body) + b"TAIL"


class LucaPakTests(unittest.TestCase):
    def test_snapshot_cannot_clear_unknown_padding_or_redirect_a_record(self):
        codec, source = LucaPakCodec(), BytesIO(fixture(unknown_padding=True))
        index = codec.inspect(source, CONFIG)
        forged = replace(index, state=replace(index.state, unknown_padding=False))
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, forged, {index.members[0].key: BytesIO(b'changed')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        source = BytesIO(fixture([('first.bin', b'AAA'), ('second.bin', b'BBB')]))
        index = codec.inspect(source, CONFIG)
        first, second = index.members
        for entry in (replace(first.state, offset=second.state.offset),
                      replace(first.state, ordinal=second.state.ordinal)):
            members = (replace(first, state=entry), second)
            forged = replace(index, members=members, state=replace(index.state, members=members))
            for operation in ('read', 'write'):
                output = BytesIO()
                with self.subTest(entry=entry, operation=operation), self.assertRaises(GameAssetError):
                    if operation == 'read':
                        codec.read_member(source, forged, first.key, output, CONFIG)
                    else:
                        codec.rebuild(source, forged, {first.key: BytesIO(b'CCC')}, output, CONFIG)
                self.assertEqual(output.getvalue(), b'')

    def read(self, codec, source, index, key):
        output = BytesIO()
        codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def test_setup_registers_explicit_outer_and_inner_codecs(self):
        context = PluginContext("vn_luca")
        setup(context)
        manifest = json.loads((Path(__file__).resolve().parents[1] / 'plugins/engines/vn_luca/plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        required = {
            'archive_codecs': {'vn_luca:pak', 'vn_luca:pak-descriptor-view', 'vn_luca:loopers-pak',
                               'vn_luca:kanon-cg-immutable-aux', 'vn_luca:kanon-font-pak'},
            'formats': {'vn_luca:script', 'vn_luca:loopers-dialogue', 'vn_luca:voice-dialogue'},
            'package_codecs': {'vn_luca:loopers-story', 'vn_luca:voice-story'},
            'image_codecs': {'vn_luca:cz', 'vn_luca:kanon-cz2-font'},
        }
        self.assertCountEqual(manifest['capabilities'], required)
        for field, historical in required.items():
            with self.subTest(field=field):
                registered = getattr(context, field)
                self.assertLessEqual(historical, set(registered))
                self.assertCountEqual(manifest[field], registered)
        self.assertFalse(context.game_profiles)
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual(manifest['version'], '1.27.0')
        self.assertEqual(manifest['api_version'], 2)
        self.assertEqual(manifest['min_sdk'], '2.24.0')
        self.assertEqual(context.archive_codecs['vn_luca:pak'].version, '1.1.0')

    def test_outputs_require_empty_position_zero_without_changing_existing_bytes(self):
        raw = fixture()
        codec, source = LucaPakCodec(), BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        for operation in ('read', 'write'):
            for position, data in ((0, b'Owned existing output suffix' * 10), (3, b'')):
                output = BytesIO(data)
                output.seek(position)
                with self.subTest(operation=operation, position=position), self.assertRaises(GameAssetError) as caught:
                    if operation == 'read':
                        codec.read_member(source, index, index.members[0].key, output, CONFIG)
                    else:
                        codec.rebuild(source, index, {}, output, CONFIG)
                self.assertEqual(caught.exception.code, 'stream')
                self.assertEqual(output.getvalue(), data)
                self.assertEqual(source.getvalue(), raw)

    def test_native_file_handle_aliases_are_refused_before_source_or_replacement_mutation(self):
        raw = fixture([('owned.bin', b'Owned raw')])
        with tempfile.TemporaryDirectory() as folder:
            source_path, output_path = Path(folder) / 'owned.pak', Path(folder) / 'output.bin'
            source_path.write_bytes(raw)
            output_path.write_bytes(b'')
            codec = LucaPakCodec()
            with source_path.open('rb', buffering=0) as source:
                index = codec.inspect(source, CONFIG)
                for operation in ('read', 'write', 'replacement'):
                    with source_path.open('r+b', buffering=0) as alias:
                        with self.subTest(operation=operation), self.assertRaises(GameAssetError) as caught:
                            if operation == 'read':
                                codec.read_member(source, index, index.members[0].key, alias, CONFIG)
                            elif operation == 'write':
                                codec.rebuild(source, index, {index.members[0].key: BytesIO(b'Changed')}, alias, CONFIG)
                            else:
                                codec.rebuild(source, index, {index.members[0].key: alias}, BytesIO(), CONFIG)
                        self.assertEqual(caught.exception.code, 'stream')
                    self.assertEqual(source_path.read_bytes(), raw)
                with output_path.open('r+b', buffering=0) as output, output_path.open('rb', buffering=0) as alias:
                    with self.assertRaises(GameAssetError) as caught:
                        codec.rebuild(source, index, {index.members[0].key: alias}, output, CONFIG)
                    self.assertEqual(caught.exception.code, 'stream')
                    self.assertEqual(output_path.read_bytes(), b'')

    def test_canonical_snapshot_requires_exact_derived_types_and_lookup_records(self):
        codec, source = LucaPakCodec(), BytesIO(fixture([('first.bin', b'AAA'), ('second.bin', b'BBB')]))
        index = codec.inspect(source, CONFIG)
        first, second = index.members
        forged_indexes = []
        for field in ('offset', 'length', 'ordinal', 'native_id'):
            members = (replace(first, state=replace(first.state, **{field: float(getattr(first.state, field))})), second)
            forged_indexes.append(replace(index, members=members, state=replace(index.state, members=members)))
        for field in ('size', 'block_size', 'flags'):
            forged_indexes.append(replace(index, state=replace(index.state, **{field: float(getattr(index.state, field))})))
        forged_indexes.append(replace(index, state=replace(index.state, unknown_padding=0)))
        forged_indexes.append(replace(index, state=replace(index.state, metadata=bytearray(index.state.metadata))))
        hidden_lookup = replace(index)
        object.__setattr__(hidden_lookup, '_members_by_key', MappingProxyType({first.key: second, second.key: second}))
        forged_indexes.append(hidden_lookup)
        for forged in forged_indexes:
            for operation in ('read', 'write'):
                output = BytesIO()
                with self.subTest(operation=operation, state=forged.state), self.assertRaises(GameAssetError) as caught:
                    if operation == 'read':
                        codec.read_member(source, forged, first.key, output, CONFIG)
                    else:
                        codec.rebuild(source, forged, {first.key: BytesIO(b'CCC')}, output, CONFIG)
                self.assertEqual(caught.exception.code, 'index')
                self.assertEqual(output.getvalue(), b'')

    def test_cancellation_survives_length_write_alias_and_canonical_inspect_wrappers(self):
        class CancelTell(BytesIO):
            def tell(self):
                raise GameAssetError('cancelled', 'Owned cancellation')
        class CancelWrite(BytesIO):
            def write(self, raw):
                raise GameAssetError('cancelled', 'Owned cancellation')
        class CancelFileno(BytesIO):
            def fileno(self):
                raise GameAssetError('cancelled', 'Owned cancellation')
        for call in (lambda: _length(CancelTell()), lambda: _write(CancelWrite(), b'owned'),
                     lambda: _aliases(CancelFileno(), BytesIO())):
            with self.assertRaises(GameAssetError) as caught:
                call()
            self.assertEqual(caught.exception.code, 'cancelled')
        class CancelRead(BytesIO):
            def read(self, amount=-1):
                raise GameAssetError('cancelled', 'Owned cancellation')
        raw, codec = fixture(), LucaPakCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        output = BytesIO()
        with self.assertRaises(GameAssetError) as caught:
            codec.read_member(CancelRead(raw), index, index.members[0].key, output, CONFIG)
        self.assertEqual(caught.exception.code, 'cancelled')
        self.assertEqual(output.getvalue(), b'')

    def test_equal_replacement_change_after_comparison_is_not_silently_ignored(self):
        class ChangesAfterFirstRead(BytesIO):
            calls = 0
            def read(self, amount=-1):
                self.calls += 1
                raw = super().read(amount)
                return b'Z' * len(raw) if self.calls >= 2 else raw
        raw, codec = fixture([('owned.bin', b'Owned')]), LucaPakCodec()
        source, output = BytesIO(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as caught:
            codec.rebuild(source, index, {index.members[0].key: ChangesAfterFirstRead(b'Owned')}, output, CONFIG)
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')
        self.assertEqual(source.getvalue(), raw)

    def test_equal_replacement_is_rechecked_after_output_with_or_without_other_edit(self):
        for other_edit in (False, True):
            raw, codec = fixture([('first.bin', b'Owned'), ('second.bin', b'Other')]), LucaPakCodec()
            source, replacement = BytesIO(raw), BytesIO(b'Owned')
            index = codec.inspect(source, CONFIG)
            class ChangeOnOutput(BytesIO):
                changed = False
                def write(self, raw):
                    result = super().write(raw)
                    if raw and not self.changed:
                        self.changed = True
                        replacement.seek(0)
                        replacement.write(b'Zwned')
                    return result
            replacements = {index.members[0].key: replacement}
            if other_edit:
                replacements[index.members[1].key] = BytesIO(b'Changed other')
            with self.subTest(other_edit=other_edit), self.assertRaises(GameAssetError) as caught:
                codec.rebuild(source, index, replacements, ChangeOnOutput(), CONFIG)
            self.assertEqual(caught.exception.code, 'conflict')
            self.assertEqual(source.getvalue(), raw)

    def test_empty_replacement_requires_binary_read_and_output_count_is_strict(self):
        raw, codec = fixture([('empty.bin', b'')]), LucaPakCodec()
        source, output = BytesIO(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as caught:
            codec.rebuild(source, index, {index.members[0].key: StringIO('')}, output, CONFIG)
        self.assertEqual(caught.exception.code, 'stream')
        self.assertEqual(output.getvalue(), b'')
        class InvalidCount(BytesIO):
            def write(self, raw):
                return float(len(raw))
        with self.assertRaises(GameAssetError) as caught:
            codec.read_member(source, index, index.members[0].key, InvalidCount(), CONFIG)
        self.assertEqual(caught.exception.code, 'stream')

    def test_both_supported_header_layouts_and_block_sizes(self):
        for named in (False, True):
            for block_size in (4, 2048):
                with self.subTest(named=named, block_size=block_size):
                    source, codec = BytesIO(fixture(named=named, block_size=block_size)), LucaPakCodec()
                    index = codec.inspect(source, CONFIG)
                    expected_names = ["z.bin", "a.bin"] if named else ["entry-0000000007.bin", "entry-0000000008.bin"]
                    self.assertEqual([m.name for m in index.members], expected_names)
                    self.assertEqual([m.key for m in index.members], ["member-000000", "member-000001"])
                    self.assertEqual(self.read(codec, source, index, index.members[0].key), b"Owned LUCA fixture")
                    self.assertEqual(self.read(codec, source, index, index.members[1].key), b"Last")

    def test_inspection_never_reads_payload(self):
        raw = fixture()
        data_offset, = struct.unpack_from("<I", raw)
        class MetadataOnly(BytesIO):
            def read(self, amount=-1):
                assert 0 <= amount <= CHUNK
                assert self.tell() + amount <= data_offset
                return super().read(amount)
        summary = LucaPakCodec().metadata_summary(MetadataOnly(raw), CONFIG)
        self.assertFalse(summary["payload_read"])
        self.assertEqual(summary["inner_formats_decoded"], 0)
        codec, source = LucaPakCodec(), MetadataOnly(raw)
        index = codec.inspect(source, CONFIG)
        codec._checked(source, index, CONFIG)

    def test_noop_and_equal_replacement_are_byte_exact(self):
        for unknown_padding in (False, True):
            raw = fixture(unknown_padding=unknown_padding)
            codec, source = LucaPakCodec(), BytesIO(raw)
            index = codec.inspect(source, CONFIG)
            for changes in ({}, {index.members[0].key: BytesIO(b"Owned LUCA fixture")}):
                output = BytesIO()
                codec.rebuild(source, index, changes, output, CONFIG)
                self.assertEqual(output.getvalue(), raw)

    def test_changed_rebuild_appends_aligned_bytes_preserving_metadata_and_body(self):
        for block_size in (4, 2048):
            with self.subTest(block_size=block_size):
                raw = fixture(block_size=block_size)
                codec, source, output = LucaPakCodec(), BytesIO(raw), BytesIO()
                index = codec.inspect(source, CONFIG)
                codec.rebuild(source, index, {index.members[0].key: BytesIO(b"changed raw fixture")}, output, CONFIG)
                rebuilt = output.getvalue()
                again = codec.inspect(BytesIO(rebuilt), CONFIG)
                self.assertEqual(again.members[0].state.offset % block_size, 0)
                self.assertGreaterEqual(again.members[0].state.offset, len(raw))
                self.assertEqual(again.members[1].state, index.members[1].state)
                self.assertEqual(rebuilt[len(index.state.metadata):len(raw)], raw[len(index.state.metadata):])
                self.assertTrue(all(value == rebuilt[position] for position, value in enumerate(index.state.metadata)
                                    if position not in range(40, 48)))
                self.assertEqual(self.read(codec, BytesIO(rebuilt), again, again.members[0].key), b"changed raw fixture")
                self.assertEqual(len(rebuilt) % block_size, 0)

    def test_zero_length_member_can_be_filled_and_nonempty_member_cleared(self):
        codec, source, output = LucaPakCodec(), BytesIO(fixture([("empty.bin", b""), ("full.bin", b"old")])), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {index.members[0].key: BytesIO(b"filled"), index.members[1].key: BytesIO()}, output, CONFIG)
        again = codec.inspect(BytesIO(output.getvalue()), CONFIG)
        self.assertEqual(self.read(codec, BytesIO(output.getvalue()), again, again.members[0].key), b"filled")
        self.assertEqual(self.read(codec, BytesIO(output.getvalue()), again, again.members[1].key), b"")
        self.assertEqual(again.members[1].state.offset, 0)

    def test_unknown_trailing_metadata_blocks_edits_before_output(self):
        codec, source, output = LucaPakCodec(), BytesIO(fixture(unknown_padding=True)), BytesIO()
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as failure:
            codec.rebuild(source, index, {index.members[0].key: BytesIO(b"changed")}, output, CONFIG)
        self.assertEqual(failure.exception.code, "variant")
        self.assertFalse(output.getvalue())

    def test_unsafe_names_bad_utf8_and_case_collisions_rejected(self):
        for name in ("../out.bin", "/absolute.bin", "C:/drive.bin", "back\\slash.bin", "CON.txt"):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                LucaPakCodec().inspect(BytesIO(fixture([(name, b"owned")])), CONFIG)
        with self.assertRaises(GameAssetError):
            LucaPakCodec().inspect(BytesIO(fixture([("A.bin", b"a"), ("a.bin", b"b")])), CONFIG)
        raw = bytearray(fixture())
        raw[56] = 0xff
        with self.assertRaises(GameAssetError):
            LucaPakCodec().inspect(BytesIO(raw), CONFIG)

    def test_bad_header_flags_offsets_lengths_and_overlaps_rejected(self):
        for mutation in ("flags", "block", "reserved", "subdir", "extra", "count", "boundary", "member_size", "offset", "overlap"):
            raw = bytearray(fixture())
            if mutation == "flags":
                struct.pack_into("<I", raw, 32, 0x02000001)
            elif mutation == "block":
                struct.pack_into("<I", raw, 12, 0)
            elif mutation == "reserved":
                struct.pack_into("<I", raw, 20, 1)
            elif mutation == "subdir":
                struct.pack_into("<I", raw, 16, 40)
            elif mutation == "extra":
                struct.pack_into("<I", raw, 36, 0)
            elif mutation == "count":
                struct.pack_into("<I", raw, 4, 100001)
            elif mutation == "boundary":
                struct.pack_into("<I", raw, 0, 40)
            elif mutation == "member_size":
                struct.pack_into("<I", raw, 44, 256 * 1024**2 + 1)
            elif mutation == "offset":
                struct.pack_into("<I", raw, 40, 0xffffffff)
            else:
                raw[48:52] = raw[40:44]
            with self.subTest(mutation=mutation), self.assertRaises(GameAssetError):
                LucaPakCodec().inspect(BytesIO(raw), CONFIG)

    def test_short_read_boundaries_do_not_turn_identical_data_into_edit(self):
        class Short(BytesIO):
            def __init__(self, data, limit):
                super().__init__(data)
                self.limit = limit
            def read(self, amount=-1):
                assert 0 <= amount <= CHUNK
                return super().read(min(amount, self.limit))
        data = b"own data" * 2000
        raw = fixture([("large.bin", data)])
        codec, source, output = LucaPakCodec(), Short(raw, 31), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {index.members[0].key: Short(data, 7)}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)

    def test_source_and_replacement_mutation_are_detected(self):
        for length_change in (False, True):
            codec, source = LucaPakCodec(), BytesIO(fixture())
            index = codec.inspect(source, CONFIG)
            source.seek(0, 2) if length_change else source.seek(36)
            source.write(b"X")
            with self.assertRaises(GameAssetError) as failure:
                self.read(codec, source, index, index.members[0].key)
            self.assertEqual(failure.exception.code, "conflict")
        replacement = BytesIO(b'y')
        class MutatingOutput(BytesIO):
            changed = False
            def write(self, raw):
                result = super().write(raw)
                if raw and not self.changed:
                    self.changed = True
                    replacement.seek(0)
                    replacement.write(b'Z')
                return result
        codec, source, output = LucaPakCodec(), BytesIO(fixture([("a.bin", b"x")])), MutatingOutput()
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as failure:
            codec.rebuild(source, index, {index.members[0].key: replacement}, output, CONFIG)
        self.assertEqual(failure.exception.code, "conflict")

    def test_opaque_inner_bytes_are_not_decoded(self):
        data = b"CZ3 owned synthetic inner data"
        codec, source = LucaPakCodec(), BytesIO(fixture([("opaque", data)]))
        index = codec.inspect(source, CONFIG)
        self.assertEqual(self.read(codec, source, index, index.members[0].key), data)

    def test_config_aliases_unknown_keys_and_cancellation(self):
        codec, source = LucaPakCodec(), BytesIO(fixture([("large.bin", b"x" * 1024**2)]))
        for bad in ({}, {"variant": "auto", "name_encoding": "utf-8"}, {**CONFIG, "xor": True}):
            with self.assertRaises(GameAssetError):
                codec.inspect(source, bad)
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {"unknown": BytesIO()}, BytesIO(), CONFIG)
        # Cancel after payload starts, independently of how many bounded
        # metadata checks precede it.
        cancelled = [False]
        metadata_end = len(index.state.metadata)
        class StopAtPayload(BytesIO):
            def read(self, amount=-1):
                raw = super().read(amount)
                if self.tell() > metadata_end:
                    cancelled[0] = True
                return raw
        codec.cancellation = Cancellation(lambda: cancelled[0])
        output = BytesIO()
        with self.assertRaises(PluginError) as failure:
            codec.read_member(StopAtPayload(source.getvalue()), index, index.members[0].key, output, CONFIG)
        self.assertEqual(failure.exception.code, "cancelled")
        self.assertTrue(0 < len(output.getvalue()) < 1024**2)

    def test_empty_container_and_deterministic_mutation_fuzz(self):
        codec = LucaPakCodec()
        self.assertEqual(codec.inspect(BytesIO(fixture([])), CONFIG).members, ())
        seed, generator = fixture(), random.Random(635941)
        corpus = [seed[:end] for end in range(len(seed))]
        for _ in range(150):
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
