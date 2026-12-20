"""Independent owned PC ARC7 fixtures; no game payloads, fonts, keys or network."""
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import random
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from plugin_manager import PluginManager
from plugins.vn_mt_arc.archive import (Arc7Codec, CHUNK, DATA_ALIGNMENT, ENTRY_SIZE,
    HEADER_SIZE, MAGIC, MAX_MEMBER, MAX_MEMBERS, NAME_SIZE, SIZE_PREFIX, VARIANT)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import ArchiveMember, Cancellation, GameAssetError, PluginError

ROOT = Path(__file__).resolve().parents[1]
CONFIG = {'variant': VARIANT}


def fixture(files=None, *, trailer=b'Owned ARC opaque trailer'):
    files = files if files is not None else [
        ('folder\\first', 0x01020304, b'Owned raw data', False),
        ('second', 0xfedcba98, b'Owned compressed data. ' * 70, True)]
    header = struct.pack('<4sHH', MAGIC, 7, len(files))
    directory = bytearray(len(files) * ENTRY_SIZE)
    data = bytearray(header + directory)
    data.extend(b'Q' * ((-len(data)) % DATA_ALIGNMENT))
    for slot, (name, tag, body, compressed) in enumerate(files):
        native = name.encode('ascii')
        if not 0 < len(native) < NAME_SIZE:
            raise ValueError('Owned fixture name is outside its explicit layout')
        stored = zlib.compress(body, 6) if compressed else body
        if compressed and len(stored) == len(body):
            stored = zlib.compress(body, 0)
        record = native + bytes(NAME_SIZE - len(native))
        record += struct.pack('<4I', tag, len(stored), SIZE_PREFIX | len(body), len(data))
        directory[slot * ENTRY_SIZE:(slot + 1) * ENTRY_SIZE] = record
        data.extend(stored)
    data[HEADER_SIZE:HEADER_SIZE + len(directory)] = directory
    return bytes(data) + trailer


class BoundedInput(BytesIO):
    def __init__(self, data, *, metadata_end=None):
        super().__init__(data)
        self.metadata_end = metadata_end

    def read(self, size=-1):
        if not 0 <= size <= CHUNK:
            raise AssertionError('ARC input read exceeded its bounded chunk')
        if self.metadata_end is not None and self.tell() + size > self.metadata_end:
            raise AssertionError('ARC metadata inspection read a member payload')
        return super().read(size)


class BoundedOutput(BytesIO):
    def write(self, data):
        if len(data) > CHUNK:
            raise AssertionError('ARC output write exceeded its bounded chunk')
        return super().write(data)


class Arc7Tests(unittest.TestCase):
    def setUp(self):
        self.codec = Arc7Codec()
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No external requests')))
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No external sockets')))

    def inspect(self, raw):
        source = BoundedInput(raw)
        return source, self.codec.inspect(source, CONFIG)

    def read(self, source, index, key):
        output = BoundedOutput()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def rebuild(self, source, index, changes):
        output = BoundedOutput()
        self.codec.rebuild(source, index, {key: BoundedInput(data) for key, data in changes.items()}, output, CONFIG)
        return output.getvalue()

    def test_metadata_only_exposes_portable_paths_and_opaque_type_tags_without_a_database(self):
        raw = fixture()
        end = HEADER_SIZE + 2 * ENTRY_SIZE
        source = BoundedInput(raw, metadata_end=end)
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([(member.key, member.name) for member in index.members],
                         [('0', 'folder/first.01020304'), ('1', 'second.fedcba98')])
        self.assertEqual(source.tell(), end)
        self.assertEqual(index.members[0].size, len(b'Owned raw data'))
        self.codec._snapshot(source, index, CONFIG)

    def test_raw_zlib_reads_and_empty_or_identical_replacements_preserve_exact_archive(self):
        raw = fixture()
        source, index = self.inspect(raw)
        bodies = {member.key: self.read(source, index, member.key) for member in index.members}
        self.assertEqual(bodies['0'], b'Owned raw data')
        self.assertEqual(bodies['1'], b'Owned compressed data. ' * 70)
        for changes in ({}, {'0': bodies['0']}, {'1': bodies['1']}, bodies):
            self.assertEqual(self.rebuild(source, index, changes), raw)

    def test_changed_streams_append_and_preserve_header_names_tags_gaps_and_unselected_payloads(self):
        raw = fixture()
        source, index = self.inspect(raw)
        value = b'Owned replacement zlib content. ' * 230
        rebuilt = self.rebuild(source, index, {'1': value})
        changed = HEADER_SIZE + ENTRY_SIZE + NAME_SIZE + 4
        self.assertEqual(rebuilt[:changed], raw[:changed])
        self.assertEqual(rebuilt[changed + 12:len(raw)], raw[changed + 12:])
        stored, packed, offset = struct.unpack_from('<III', rebuilt, changed)
        self.assertEqual(packed, SIZE_PREFIX | len(value))
        self.assertEqual(offset, len(raw))
        self.assertNotEqual(stored, len(value))
        self.assertEqual(zlib.decompress(rebuilt[offset:offset + stored]), value)
        reopened, updated = self.inspect(rebuilt)
        self.assertEqual(self.read(reopened, updated, '1'), value)
        self.assertEqual(self.read(reopened, updated, '0'), b'Owned raw data')
        self.assertEqual(self.rebuild(reopened, updated, {}), rebuilt)

    def test_empty_changes_and_storage_length_collision_keep_explicit_storage_kind(self):
        source, index = self.inspect(fixture())
        collision = b'a' * 11
        self.assertEqual(len(zlib.compress(collision, 9)), len(collision))
        rebuilt = self.rebuild(source, index, {'1': collision, '0': b''})
        reverse = self.rebuild(source, index, {'0': b'', '1': collision})
        self.assertEqual(rebuilt, reverse)
        reopened, changed = self.inspect(rebuilt)
        self.assertEqual(self.read(reopened, changed, '0'), b'')
        self.assertEqual(self.read(reopened, changed, '1'), collision)
        stored, packed = struct.unpack_from('<II', rebuilt, HEADER_SIZE + ENTRY_SIZE + NAME_SIZE + 4)
        self.assertNotEqual(stored, packed & 0xffffff)

    def test_versions_size_field_variants_normal_name_layout_and_unknown_config_are_rejected(self):
        original = fixture()
        cases = []
        for version in (4, 8, 9, 17):
            raw = bytearray(original)
            struct.pack_into('<H', raw, 4, version)
            cases.append(raw)
        raw = bytearray(original)
        raw[:4] = b'\0CRA'
        cases.append(raw)
        for high in (0, 0x41, 0x80):
            raw = bytearray(original)
            struct.pack_into('<I', raw, HEADER_SIZE + NAME_SIZE + 8, (high << 24) | 14)
            cases.append(raw)
        normal = bytearray(struct.pack('<4sHH', MAGIC, 7, 1) + b'file' + bytes(60))
        normal.extend(struct.pack('<4I', 0x01020304, 1, SIZE_PREFIX | 1, DATA_ALIGNMENT))
        normal.extend(b'Q' * (DATA_ALIGNMENT - len(normal)))
        normal.extend(b'x')
        cases.append(normal)
        for raw in cases:
            with self.subTest(header=bytes(raw[:8])), self.assertRaises(GameAssetError):
                self.inspect(raw)
        for config in ({}, None, [], {'variant': 'console'}, {'variant': VARIANT, 'key': 'unsupported'}):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(original), config)

    def test_truncated_overlapping_and_out_of_bounds_directories_are_rejected(self):
        original = fixture(trailer=b'')
        cases = [original[:cut] for cut in (0, 3, 7, HEADER_SIZE + ENTRY_SIZE - 1, len(original) - 1)]
        for offset in (0, HEADER_SIZE + 2 * ENTRY_SIZE, DATA_ALIGNMENT - 1, len(original) + 1, 0xffffffff):
            raw = bytearray(original)
            struct.pack_into('<I', raw, HEADER_SIZE + NAME_SIZE + 12, offset)
            cases.append(raw)
        raw = bytearray(original)
        struct.pack_into('<H', raw, 6, MAX_MEMBERS + 1)
        cases.append(raw)
        raw = bytearray(original)
        struct.pack_into('<I', raw, HEADER_SIZE + ENTRY_SIZE + NAME_SIZE + 12, DATA_ALIGNMENT)
        cases.append(raw)
        for raw in cases:
            with self.subTest(size=len(raw)), self.assertRaises(GameAssetError):
                self.inspect(raw)

    def test_unsafe_names_ascii_padding_and_duplicate_portable_paths_are_rejected(self):
        original = fixture()
        cases = []
        for name in (b'', b'../escape', b'/absolute', b'C:\\outside', b'folder\\..\\escape',
                     b'NUL', b'bad\nname', b'\xff', b'A' * 128):
            raw = bytearray(original)
            raw[HEADER_SIZE:HEADER_SIZE + NAME_SIZE] = (name + bytes(NAME_SIZE))[:NAME_SIZE]
            cases.append(raw)
        raw = bytearray(original)
        raw[HEADER_SIZE + 100] = 1
        cases.append(raw)
        for name in (b'folder\\first', b'FOLDER\\FIRST'):
            raw = bytearray(original)
            raw[HEADER_SIZE + ENTRY_SIZE:HEADER_SIZE + ENTRY_SIZE + NAME_SIZE] = (name + bytes(NAME_SIZE))[:NAME_SIZE]
            struct.pack_into('<I', raw, HEADER_SIZE + ENTRY_SIZE + NAME_SIZE, 0x01020304)
            cases.append(raw)
        for raw in cases:
            with self.subTest(name=bytes(raw[HEADER_SIZE:HEADER_SIZE + 20])), self.assertRaises(GameAssetError):
                self.inspect(raw)

    def test_zlib_crc_truncation_trailing_concatenation_and_output_bombs_are_bounded(self):
        plain = b'Owned zlib data ' * 60
        encoded = zlib.compress(plain)
        bad_crc = encoded[:-1] + bytes([encoded[-1] ^ 1])
        cases = [(encoded[:-1], len(plain)), (bad_crc, len(plain)), (encoded + b'extra', len(plain)),
                 (encoded + zlib.compress(b'other'), len(plain)), (encoded, len(plain) + 1),
                 (encoded, len(plain) - 1), (zlib.compress(b'x' * (CHUNK * 8)), 1)]
        encoder = zlib.compressobj(wbits=-15)
        cases.append((encoder.compress(plain) + encoder.flush(), len(plain)))
        for payload, expanded in cases:
            raw = bytearray(fixture([('owned', 0x01020304, plain, True)], trailer=b''))
            offset = struct.unpack_from('<I', raw, HEADER_SIZE + NAME_SIZE + 12)[0]
            raw[offset:] = payload
            struct.pack_into('<II', raw, HEADER_SIZE + NAME_SIZE + 4, len(payload), SIZE_PREFIX | expanded)
            source, index = self.inspect(raw)
            with self.subTest(stored=len(payload), expanded=expanded), self.assertRaises(GameAssetError):
                self.read(source, index, '0')
            output = BoundedOutput()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {'0': BytesIO(b'changed')}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')

    def test_derived_entry_offsets_and_write_slots_must_match_source_directory(self):
        source, index = self.inspect(fixture([('first', 1, b'AAA', False), ('second', 2, b'BBB', False)]))
        first, second = index.state.entries
        by_key = dict(index.state.by_key)
        by_key[first.key] = replace(first, offset=second.offset)
        forged = replace(index, state=replace(index.state, by_key=by_key))
        output = BoundedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, forged, first.key, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        forged = replace(index, state=replace(index.state,
            entries=(replace(first, slot=second.slot), second)))
        output = BoundedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, forged, {first.key: BytesIO(b'CCC')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_snapshot_alias_unknown_key_and_budget_errors_do_not_start_export(self):
        raw = fixture()
        source, index = self.inspect(raw)
        mutated = bytearray(raw)
        mutated[HEADER_SIZE + NAME_SIZE] ^= 1
        for stream, current in ((BoundedInput(mutated), index), (source, replace(index, state={})),
                (source, replace(index, codec_id='foreign:arc')),
                (source, replace(index, members=(ArchiveMember('0', 'changed.bin', 14),)))):
            output = BoundedOutput()
            with self.subTest(identity=current.codec_id), self.assertRaises(GameAssetError):
                self.codec.rebuild(stream, current, {}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
        for changes in ({'unknown': BytesIO(b'bad')}, {'0': source}):
            output = BoundedOutput()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, changes, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
        for name, value in (('MAX_MEMBER', 1), ('MAX_ARCHIVE', len(raw) + 1)):
            output = BoundedOutput()
            with patch('plugins.vn_mt_arc.archive.' + name, value), self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {'0': BytesIO(b'A changed payload')}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')

    def test_bounded_large_raw_and_zlib_reads_and_cooperative_cancellation(self):
        body = bytes(range(256)) * 2600
        raw = fixture([('large_raw', 1, body, False), ('large_zlib', 2, body, True)])
        source, index = self.inspect(raw)
        self.assertEqual(self.read(source, index, '0'), body)
        self.assertEqual(self.read(source, index, '1'), body)
        updated = self.rebuild(source, index, {'0': body + b'raw change', '1': body + b'zlib change'})
        reopened, changed = self.inspect(updated)
        self.assertEqual(self.read(reopened, changed, '0'), body + b'raw change')
        self.assertEqual(self.read(reopened, changed, '1'), body + b'zlib change')
        self.codec.cancellation = Cancellation(lambda: True)
        with self.assertRaises(PluginError):
            self.codec.inspect(source, CONFIG)
        with self.assertRaises(PluginError):
            self.read(source, index, '0')
        with self.assertRaises(PluginError):
            self.rebuild(source, index, {})
        stopped = [False]
        self.codec.cancellation = Cancellation(lambda: stopped[0])
        class StopDuringRead(BoundedInput):
            def read(self, size=-1):
                data = super().read(size)
                if self.tell() > DATA_ALIGNMENT:
                    stopped[0] = True
                return data
        output = BoundedOutput()
        with self.assertRaises(PluginError) as raised:
            self.codec.read_member(StopDuringRead(raw), index, '0', output, CONFIG)
        self.assertEqual(raised.exception.code, 'cancelled')
        self.assertEqual(output.getvalue(), b'')

    def test_lazy_plugin_is_disabled_and_registers_only_the_container(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(ROOT / 'plugins/engines/vn_mt_arc', root / 'vn_mt_arc', ignore=shutil.ignore_patterns('__pycache__'))
            config = {'PLUGINS': {}}
            manager = PluginManager(root, config_getter=lambda: config)
            self.addCleanup(manager.shutdown)
            self.assertEqual(manager.discovery_errors, [])
            registry = GameAssetRegistry()
            manager.register_game_assets(registry)
            with self.assertRaises(GameAssetError):
                registry.inspect(self.codec.codec_id, BytesIO(fixture()), CONFIG, version='1.0.0')
            config['PLUGINS']['vn_mt_arc'] = {'enabled': True}
            raw = fixture()
            index = registry.inspect(self.codec.codec_id, BytesIO(raw), CONFIG, version='1.0.0')
            output = BytesIO()
            registry.rebuild(self.codec.codec_id, BytesIO(raw), index, {}, output, CONFIG, version='1.0.0')
            self.assertEqual(output.getvalue(), raw)
            manifest = json.loads((root / 'vn_mt_arc/plugin.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['capabilities'], ['archive_codecs'])
            self.assertNotIn('game_profiles', manifest)

    def test_deterministic_metadata_mutations_are_controlled_and_noop_is_exact_when_accepted(self):
        raw = fixture()
        generator = random.Random(779125)
        for _ in range(140):
            mutated = bytearray(raw)
            for _ in range(generator.randint(1, 3)):
                mutated[generator.randrange(HEADER_SIZE + 2 * ENTRY_SIZE)] ^= generator.randrange(1, 256)
            try:
                source, index = self.inspect(mutated)
                for member in index.members:
                    self.read(source, index, member.key)
                self.assertEqual(self.rebuild(source, index, {}), mutated)
            except GameAssetError:
                pass


if __name__ == '__main__':
    unittest.main()
