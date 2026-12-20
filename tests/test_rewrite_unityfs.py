"""Owned UnityFS/LZ4/raster fixtures; no game names, assets, keys or network."""
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import random
import struct
import unittest
from unittest.mock import patch

from PIL import Image

from plugin_manifest import validate_manifest

from plugins.vn_unity_container.archive import CHUNK, VARIANT, UnityFSArchiveCodec, _aliases, _size, _write
from plugins.vn_unity_container.lz4_block import decode, literals
from plugins.vn_unity_container.plugin import setup
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}


def encoded(raw, method):
    if not method:
        return raw
    count = len(raw)
    prefix = bytes([min(count, 15) * 16])
    if count >= 15:
        extra = count - 15
        while extra >= 255:
            prefix += b'\xff'
            extra -= 255
        prefix += bytes([extra])
    return prefix + raw


def fixture(files=None, *, format_version=6, engine='2018.2.19f1', metadata_method=3,
            block_method=2, at_end=False, extra_flags=0, digest=bytes(16), chunk_size=37,
            node_flags=None, padding_byte=0, metadata_tail=b'', block_override=None):
    files = files if files is not None else [('first.bin', b'Owned first node.'), ('keep.bin', b'Owned second node.')]
    virtual, nodes = bytearray(b'OwnGap'), []
    for ordinal, (name, raw) in enumerate(files):
        nodes.append((len(virtual), len(raw), (node_flags or {}).get(ordinal, 4 if ordinal == 0 else 0), name))
        virtual += raw + b'OwnPad'
    body, records = bytearray(), []
    for start in range(0, len(virtual), chunk_size):
        raw = bytes(virtual[start:start + chunk_size])
        packed = encoded(raw, block_method) if block_override is None else block_override
        records.append((len(raw), len(packed), block_method | 0x40))
        body += packed
    metadata = digest + struct.pack('>i', len(records))
    metadata += b''.join(struct.pack('>IIH', *record) for record in records)
    metadata += struct.pack('>i', len(nodes))
    metadata += b''.join(struct.pack('>qqI', offset, size, flags) + name.encode() + b'\0'
                         for offset, size, flags, name in nodes) + metadata_tail
    packed = encoded(metadata, metadata_method)
    flags = 0x40 | metadata_method | (0x80 if at_end else 0) | extra_flags
    prefix = b'UnityFS\0' + struct.pack('>I', format_version) + b'5.x.x\0' + engine.encode() + b'\0'
    size_field = len(prefix)
    prefix += struct.pack('>QIII', 0, len(packed), len(metadata), flags)
    aligned = format_version >= 7 or engine.startswith('2019.4.15')
    header_padding = bytes([padding_byte]) * ((-len(prefix)) % 16) if aligned else b''
    start = len(prefix) + len(header_padding) + (0 if at_end else len(packed))
    data_padding = bytes([padding_byte]) * ((-start) % 16) if extra_flags & 0x200 else b''
    raw = bytearray(prefix + header_padding + (b'' if at_end else packed) + data_padding + body
                    + (packed if at_end else b''))
    struct.pack_into('>Q', raw, size_field, len(raw))
    return bytes(raw)


class BoundedInput(BytesIO):
    def __init__(self, raw, forbidden=None):
        super().__init__(raw)
        self.forbidden = forbidden

    def read(self, size=-1):
        if not 0 <= size <= CHUNK:
            raise AssertionError('Unbounded UnityFS read')
        if self.forbidden is not None:
            first, end = self.forbidden
            if self.tell() < end and first < self.tell() + size:
                raise AssertionError('Metadata inspection read a storage payload')
        return super().read(size)


class BoundedOutput(BytesIO):
    def write(self, raw):
        if len(raw) > CHUNK:
            raise AssertionError('Unbounded UnityFS write')
        return super().write(raw)


class Lz4Tests(unittest.TestCase):
    def test_distant_short_and_exact_distance_matches(self):
        for distance, count in ((60000, 4), (60000, 60000), (17, 16), (17, 17), (17, 18)):
            with self.subTest(distance=distance, count=count):
                prefix = random.Random(distance).randbytes(distance)
                literal_extra = distance - 15
                match_extra = count - 4 - 15
                token = (min(distance, 15) << 4) | min(count - 4, 15)
                raw = bytes([token])
                if distance >= 15:
                    raw += b'\xff' * (literal_extra // 255) + bytes([literal_extra % 255])
                raw += prefix + struct.pack('<H', distance)
                if count - 4 >= 15:
                    raw += b'\xff' * (match_extra // 255) + bytes([match_extra % 255])
                tail = b'OWNEDEND'
                raw += literals(tail)
                expected = prefix + (prefix * (count // distance + 1))[:count] + tail
                self.assertEqual(decode(raw, len(expected), len(expected), lambda: None), expected)

    def test_literal_lengths_empty_and_independent_overlapping_matches(self):
        for size in (0, 1, 14, 15, 270, 65537):
            raw = random.Random(size).randbytes(size)
            self.assertEqual(decode(literals(raw), size, 100000, lambda: None), raw)
        matched = b'\x33abc\x03\x00\x50TAIL!'
        self.assertEqual(decode(matched, 15, 100, lambda: None), b'abcabcabcaTAIL!')
        remaining = 70000 - 19
        extension = b'\xff' * (remaining // 255) + bytes([remaining % 255])
        matched = b'\x3fabc\x03\x00' + extension + b'\x50TAIL!'
        expected = b'abc' + (b'abc' * 23334)[:70000] + b'TAIL!'
        self.assertEqual(decode(matched, len(expected), 100000, lambda: None), expected)

    def test_truncation_invalid_distance_expansion_and_terminal_rules(self):
        valid = b'\x33abc\x03\x00\x50TAIL!'
        for raw in (b'', b'\xf0', b'\x10', b'\x10A\x00\x00\x50TAIL!',
                    b'\x10A\x02\x00\x50TAIL!', valid[:-1], valid + b'\0', b'\x10A\x01\x00'):
            with self.subTest(raw=raw), self.assertRaises(GameAssetError):
                decode(raw, 15, 100, lambda: None)
        with self.assertRaises(GameAssetError):
            decode(literals(b'abcdef'), 6, 5, lambda: None)
        generator = random.Random(48129)
        for _ in range(300):
            raw, expected = generator.randbytes(generator.randrange(1, 64)), generator.randrange(100)
            try:
                result = decode(raw, expected, 100, lambda: None)
                self.assertEqual(len(result), expected)
            except GameAssetError:
                pass


class UnityFSTests(unittest.TestCase):
    def setUp(self):
        self.codec = UnityFSArchiveCodec()

    def test_stream_wrappers_preserve_structured_cancellation(self):
        class CancelTell(BytesIO):
            def tell(self):
                raise GameAssetError('cancelled', 'Owned cancellation fixture')
        class CancelWrite(BytesIO):
            def write(self, raw):
                raise GameAssetError('cancelled', 'Owned cancellation fixture')
        class CancelFileno(BytesIO):
            def fileno(self):
                raise GameAssetError('cancelled', 'Owned cancellation fixture')
        for callback in (lambda: _size(CancelTell()), lambda: _write(CancelWrite(), b'own'),
                         lambda: _aliases(CancelFileno(), BytesIO())):
            with self.subTest(callback=callback), self.assertRaises(GameAssetError) as failure:
                callback()
            self.assertEqual(failure.exception.code, 'cancelled')

    def inspect(self, raw):
        source = BoundedInput(raw)
        return source, self.codec.inspect(source, CONFIG)

    def read(self, source, index, key):
        output = BoundedOutput()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def rebuilt(self, source, index, values):
        output = BoundedOutput()
        self.codec.rebuild(source, index, {key: BytesIO(value) for key, value in values.items()}, output, CONFIG)
        return output.getvalue()

    def test_metadata_only_census_raw_lz4_storage_and_both_index_locations(self):
        for format_version, engine in ((6, '2018.2.19f1'), (7, '2021.3.2f1'), (6, '2019.4.15f1')):
            for method in (0, 2, 3):
                for at_end in (False, True):
                    raw = fixture(format_version=format_version, engine=engine, metadata_method=method,
                                  block_method=method, at_end=at_end)
                    source, index = self.inspect(raw)
                    state = index.state
                    guarded = BoundedInput(raw, (state.data_start, state.data_end))
                    self.codec.inspect(guarded, CONFIG)
                    self.codec._checked(guarded, index, CONFIG)
                    self.assertEqual(self.read(source, index, 'node-000000'), b'Owned first node.')
                    self.assertEqual(self.read(source, index, 'node-000001'), b'Owned second node.')
                    self.assertEqual(self.rebuilt(source, index, {}), raw)
                    self.assertEqual(self.rebuilt(source, index, {'node-000000': b'Owned first node.'}), raw)

    def test_changed_nodes_append_raw_blocks_preserving_original_blocks_flags_and_unselected_nodes(self):
        for at_end in (False, True):
            for padding in (0, 0x200):
                raw = fixture(format_version=7, engine='2021.3.2f1', extra_flags=padding, at_end=at_end)
                source, index = self.inspect(raw)
                result = self.rebuilt(source, index, {'node-000000': b'Owned changed node' * 100})
                again, updated = self.inspect(result)
                old, new = index.state, updated.state
                self.assertEqual(self.read(again, updated, 'node-000000'), b'Owned changed node' * 100)
                self.assertEqual(self.read(again, updated, 'node-000001'), b'Owned second node.')
                self.assertEqual([member.name for member in index.members], [member.name for member in updated.members])
                self.assertEqual([node.flags for node in old.nodes], [node.flags for node in new.nodes])
                self.assertEqual([(b.expanded, b.stored, b.flags) for b in old.blocks],
                                 [(b.expanded, b.stored, b.flags) for b in new.blocks[:len(old.blocks)]])
                self.assertEqual(raw[old.data_start:old.data_end],
                                 result[new.data_start:new.data_start + old.data_end - old.data_start])
                self.assertEqual(self.rebuilt(again, updated, {}), result)

    def test_empty_and_multiple_changes_keep_keys_and_mapping_order(self):
        source, index = self.inspect(fixture([('場所.bin', b'First'), ('empty.bin', b'')]))
        values = {'node-000001': b'Filled', 'node-000000': b''}
        first = self.rebuilt(source, index, values)
        self.assertEqual(self.rebuilt(source, index, dict(reversed(list(values.items())))), first)
        again, updated = self.inspect(first)
        self.assertEqual([m.key for m in updated.members], [m.key for m in index.members])
        self.assertEqual(self.read(again, updated, 'node-000000'), b'')
        self.assertEqual(self.read(again, updated, 'node-000001'), b'Filled')

    def test_version_aware_encryption_unknown_flags_prefixes_and_nodes_are_refused(self):
        for raw in (fixture(extra_flags=0x200), fixture(extra_flags=0x100), fixture(extra_flags=0x400),
                    fixture(format_version=7, engine='2021.3.2f1', extra_flags=0x400),
                    fixture(format_version=7, engine='2022.1.1f1', extra_flags=0x1000),
                    fixture(engine='2020.3.33f1', extra_flags=0x200),
                    fixture(engine='2021.3.1f1', extra_flags=0x200),
                    fixture(format_version=8), fixture(engine='unknown'),
                    fixture(node_flags={0: 1}), fixture(node_flags={0: 2}), fixture(metadata_tail=b'unknown')):
            with self.subTest(prefix=raw[:12]), self.assertRaises(GameAssetError):
                self.inspect(raw)
        for engine in ('2020.3.34f1', '2021.3.2f1', '2022.1.1f1'):
            source, index = self.inspect(fixture(format_version=7, engine=engine, extra_flags=0x200))
            self.assertEqual(self.read(source, index, 'node-000000'), b'Owned first node.')
        for prefix in (b'UnityCN\0', b'UnityWeb', b'UnityRaw', b'Unknown!'):
            with self.assertRaises(GameAssetError):
                self.inspect(prefix + fixture()[8:])

    def test_nonzero_hash_and_opaque_padding_keep_exact_noop_but_refuse_changes(self):
        for raw in (fixture(digest=b'H' * 16),
                    fixture(format_version=7, engine='2021.3.2f1', padding_byte=7)):
            source, index = self.inspect(raw)
            self.assertEqual(self.rebuilt(source, index, {}), raw)
            self.assertEqual(self.rebuilt(source, index, {'node-000000': b'Owned first node.'}), raw)
            output = BytesIO()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {'node-000000': BytesIO(b'changed')}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')

    def test_truncation_declared_size_trailing_and_malformed_compression_are_controlled(self):
        raw = fixture(metadata_method=0, block_method=0)
        source, index = self.inspect(raw)
        for altered in (raw[:-1], raw + b'junk'):
            with self.assertRaises(GameAssetError):
                self.inspect(altered)
        altered = bytearray(raw)
        struct.pack_into('>I', altered, index.state.size_field + 12, 2**31)
        with self.assertRaises(GameAssetError):
            self.inspect(altered)
        for count in (-1, 100001):
            altered = bytearray(raw)
            struct.pack_into('>i', altered, index.state.metadata_offset + 16, count)
            with self.assertRaises(GameAssetError):
                self.inspect(altered)
        source, index = self.inspect(fixture(block_override=b'\x10A\x00\x00'))
        with self.assertRaises(GameAssetError):
            self.read(source, index, 'node-000000')
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'node-000000': BytesIO(b'longer changed source')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        for config in ({}, CONFIG | {'crc32': 1}, CONFIG | {'key': 'excluded'}):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), config)

    def test_malformed_block_node_tables_names_and_metadata_fuzz_are_fail_closed(self):
        original = fixture(metadata_method=0, block_method=0)
        source, index = self.inspect(original)
        start = index.state.metadata_offset
        nodes = start + 24 + len(index.state.blocks) * 10
        mutations = []
        for offset, value, layout in ((start + 28, 0x80, '>H'),
                                      (nodes - 4, 100001, '>i'),
                                      (nodes, -1, '>q'),
                                      (nodes + 8, 2**31, '>q'),
                                      (nodes + 16, 2, '>I')):
            raw = bytearray(original)
            struct.pack_into(layout, raw, offset, value)
            mutations.append(raw)
        # Redirect node two onto the first node's virtual bytes.
        raw = bytearray(original)
        second = nodes + 20 + len(b'first.bin') + 1
        struct.pack_into('>q', raw, second, index.state.nodes[0].offset)
        mutations.append(raw)
        for raw in mutations:
            with self.assertRaises(GameAssetError):
                self.inspect(raw)
        for files in ([('../escape', b'owned')], [('A.bin', b'own'), ('a.bin', b'other')]):
            with self.assertRaises(GameAssetError):
                self.inspect(fixture(files))
        generator = random.Random(81953)
        for _ in range(150):
            raw = bytearray(original)
            raw[generator.randrange(len(raw))] ^= generator.randrange(1, 256)
            try:
                stream, parsed = self.inspect(raw)
                for member in parsed.members:
                    self.read(stream, parsed, member.key)
            except GameAssetError:
                pass

    def test_snapshot_fields_and_compare_false_member_states_cannot_redirect_reads_or_writes(self):
        source, index = self.inspect(fixture())
        first, second = index.members
        members = (replace(first, state=replace(first.state, offset=second.state.offset)), second)
        variants = (replace(index, members=members, state=replace(index.state, members=members)),
                    replace(index, state=replace(index.state, flags=0x40)),
                    replace(index, state=replace(index.state, nodes=(replace(first.state, ordinal=1), second.state))),
                    replace(index, state=replace(index.state, expanded=float(index.state.expanded))))
        for forged in variants:
            for operation in ('read', 'write'):
                output = BytesIO()
                with self.subTest(operation=operation), self.assertRaises(GameAssetError):
                    if operation == 'read':
                        self.codec.read_member(source, forged, first.key, output, CONFIG)
                    else:
                        self.codec.rebuild(source, forged, {first.key: BytesIO(b'changed')}, output, CONFIG)
                self.assertEqual(output.getvalue(), b'')

    def test_bounded_partial_reads_mutation_output_rules_and_cancellation(self):
        raw = fixture([('own.bin', b'A' * (CHUNK * 5))], block_method=0, chunk_size=CHUNK * 2)
        source, index = self.inspect(raw)
        class Partial(BoundedInput):
            def read(self, size=-1):
                return super().read(min(size, 317))
        self.assertEqual(self.read(Partial(raw), index, 'node-000000'), b'A' * (CHUNK * 5))
        for output in (BytesIO(b'keep'), BytesIO()):
            if not output.getvalue():
                output.seek(3)
            before, position = output.getvalue(), output.tell()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {}, output, CONFIG)
            self.assertEqual((output.getvalue(), output.tell()), (before, position))
        class Growing(BytesIO):
            def read(self, size=-1):
                raw = super().read(size)
                self.seek(0, 2)
                self.write(b'X')
                return raw
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'node-000000': Growing(b'changed')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        self.codec.cancellation = Cancellation(lambda: True)
        with self.assertRaises(PluginError):
            self.codec.inspect(source, CONFIG)
        stopped = [False]
        class StopAfterWrite(BoundedOutput):
            def write(self, raw):
                count = super().write(raw)
                if raw:
                    stopped[0] = True
                return count
        self.codec.cancellation = Cancellation(lambda: stopped[0])
        output = StopAfterWrite()
        with self.assertRaises(PluginError):
            self.codec.read_member(source, index, 'node-000000', output, CONFIG)
        self.assertEqual(len(output.getvalue()), CHUNK)

    def test_public_setup_harness_loose_png_jpeg_and_strict_raster_config(self):
        context = PluginContext('vn_unity_container')
        setup(context)
        self.assertTrue({'vn_unity_container:unityfs', 'vn_unity_container:loose',
            'vn_unity_container:unityfs-plain', 'vn_unity_container:serialized',
            'vn_unity_container:inline-raw-textures', 'vn_unity_container:bundle-raw-textures',
            'vn_unity_container:bundle-2021-raw-stream64', 'vn_unity_container:serialized-v15-534f1'} <= set(context.archive_codecs))
        self.assertTrue({'vn_unity_container:raster', 'vn_unity_container:texture2d-raw',
            'vn_unity_container:texture2d-2021-raw-stream-envelope'} <= set(context.image_codecs))
        self.assertTrue({'vn_unity_container:csv-column', 'vn_unity_container:marked-textasset',
                                                'vn_unity_container:yarn-textasset', 'vn_unity_container:yarn-bundle',
                                                'vn_unity_container:iffound-loca-en', 'vn_unity_container:unbound-i2-en'} <= set(context.formats))
        self.assertTrue({'vn_unity_container:serialized-textures', 'vn_unity_container:serialized-bc3-textures',
            'vn_unity_container:serialized-mixed-textures'} <= set(context.package_codecs))
        self.assertFalse(context.game_profiles)
        manifest = json.loads((Path(__file__).resolve().parents[1] / 'plugins/engines/vn_unity_container/plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual(set(manifest['archive_codecs']), set(context.archive_codecs))
        self.assertEqual(set(manifest['image_codecs']), set(context.image_codecs))
        self.assertEqual(set(manifest['package_codecs']), set(context.package_codecs))
        self.assertEqual(set(manifest['formats']), set(context.formats))
        exercise(context, archives=[('vn_unity_container:unityfs', fixture(), CONFIG, {'node-000000': b'changed'}),
                                   ('vn_unity_container:loose', b'owned loose bytes', {'member_name': 'own.bin'}, {'0': b'changed'})])
        codec = context.image_codecs['vn_unity_container:raster']
        for format_name, kind in (('png', 'PNG'), ('jpeg', 'JPEG')):
            output = BytesIO()
            Image.new('RGB', (3, 2), (18, 90, 130)).save(output, kind)
            raw = output.getvalue()
            self.assertEqual(exercise(context, images=[(codec.codec_id, raw, {'format': format_name}, {})]), [raw])
            document = codec.decode(raw, {'format': format_name})
            replacement = BytesIO()
            target = (255, 255, 255) if format_name == 'jpeg' else (250, 20, 10)
            Image.new('RGB', (3, 2), target).save(replacement, 'PNG')
            changed = exercise(context, images=[(codec.codec_id, raw, {'format': format_name},
                {document.frames[0].frame_id: replacement.getvalue()})])[0]
            self.assertNotEqual(changed, raw)
            with Image.open(BytesIO(changed)) as image:
                self.assertEqual(image.size, (3, 2))
                self.assertGreater(image.convert('RGB').getpixel((0, 0))[0], 200)
        for config in ({}, {'format': 'webp'}, {'format': 'bmp'}, {'format': 'png', 'texture': True}):
            with self.assertRaises(GameAssetError):
                codec.validate_config(config)
        # PNG has an actual CRC; UnityFS/LZ4 does not have an embedded CRC32.
        output = BytesIO()
        Image.new('RGB', (2, 2), (30, 60, 90)).save(output, 'PNG')
        corrupt = bytearray(output.getvalue())
        corrupt[29] ^= 1
        with self.assertRaises(GameAssetError):
            codec.decode(bytes(corrupt), {'format': 'png'})

    def test_resource_budgets_and_unknown_keys_fail_before_output(self):
        source, index = self.inspect(fixture())
        for values in ({'missing': BytesIO(b'x')}, {'node-000000': source}):
            output = BytesIO()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, values, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
        with self.assertRaises(GameAssetError):
            self.codec._inspect(BoundedInput(fixture()), CONFIG, private_node_limit=4)

    def test_raw_blocks_stream_ranges_independently_of_lz4_buffer_budget(self):
        raw = fixture([('own.bin', b'Owned raw bytes' * 1000)], metadata_method=0,
                      block_method=0, chunk_size=100000)
        with patch('plugins.vn_unity_container.archive.MAX_BLOCK', 32), \
                patch('plugins.vn_unity_container.archive.MAX_STORED_BLOCK', 64):
            source, index = self.inspect(raw)
            self.assertEqual(self.read(source, index, 'node-000000'), b'Owned raw bytes' * 1000)
            with self.assertRaises(GameAssetError):
                self.inspect(fixture([('own.bin', b'Owned raw bytes' * 1000)], block_method=2, chunk_size=100000))


if __name__ == '__main__':
    unittest.main()
