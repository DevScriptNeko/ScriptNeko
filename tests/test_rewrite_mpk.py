"""Owned synthetic MPK2 raw fixtures; no game content, keys or network."""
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

from plugin_manager import PluginManager
from plugins.vn_mages_container.archive import (ALIGNMENT, CHUNK, ENTRY_SIZE, HEADER_SIZE,
    MAGIC, MAX_ARCHIVE, MAX_MEMBER, MAX_MEMBERS, VARIANT, MpkArchiveCodec)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, GameAssetError, PluginError

ROOT = Path(__file__).resolve().parents[1]
CONFIG = {'variant': VARIANT}


def fixture(files=None, *, unused=0, trailer=b'owned opaque trailer', opaque=True):
    """Generate field layout from owned names and bytes, without game fixtures."""
    files = files if files is not None else [(19, 'data/first.bin', b'Owned first payload'),
                                             (4, 'second.bin', b'Owned second payload')]
    count = len(files) + unused
    header = bytearray(HEADER_SIZE)
    struct.pack_into('<4sHHI', header, 0, MAGIC, 0, 2, count)
    if opaque:
        header[12:] = bytes((position * 11 + 1) % 256 for position in range(HEADER_SIZE - 12))
    directory = bytearray(count * ENTRY_SIZE)
    data = bytearray(header + directory)
    for slot, (identity, name, body) in enumerate(files):
        padding = (-len(data)) % ALIGNMENT
        data.extend(b'P' * padding)
        offset = len(data)
        data.extend(body)
        name_bytes = name.encode('ascii')
        if not 0 < len(name_bytes) < 224:
            raise ValueError('Synthetic name too long')
        record = struct.pack('<IIQQQ', 0, identity, offset, len(body), len(body))
        record += name_bytes + b'\0' + (b'\xa5' if opaque else b'\0') * (223 - len(name_bytes))
        directory[slot * ENTRY_SIZE:(slot + 1) * ENTRY_SIZE] = record
    data[HEADER_SIZE:HEADER_SIZE + len(directory)] = directory
    return bytes(data) + trailer


class AuditedInput(BytesIO):
    def __init__(self, raw, *, metadata_end=None):
        super().__init__(raw)
        self.metadata_end = metadata_end
        self.reads = []

    def read(self, size=-1):
        if not 0 <= size <= CHUNK:
            raise AssertionError('Unbounded MPK input read')
        if self.metadata_end is not None and self.tell() + size > self.metadata_end:
            raise AssertionError('Metadata inspection read member content')
        self.reads.append((self.tell(), size))
        return super().read(size)


class AuditedOutput(BytesIO):
    def write(self, data):
        if len(data) > CHUNK:
            raise AssertionError('Unbounded MPK output write')
        return super().write(data)


class MpkTests(unittest.TestCase):
    def setUp(self):
        self.codec = MpkArchiveCodec()
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No external requests')))
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No external sockets')))

    def inspect(self, raw):
        source = AuditedInput(raw)
        return source, self.codec.inspect(source, CONFIG)

    def member(self, source, index, key):
        output = AuditedOutput()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def rebuilt(self, source, index, replacements):
        output = AuditedOutput()
        self.codec.rebuild(source, index, {key: AuditedInput(value) for key, value in replacements.items()}, output, CONFIG)
        return output.getvalue()

    def test_inspection_reads_metadata_only_and_stable_ids_keep_original_entry_order(self):
        raw = fixture(unused=3)
        directory_end = HEADER_SIZE + 5 * ENTRY_SIZE
        source = AuditedInput(raw, metadata_end=directory_end)
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([(member.key, member.name, member.size) for member in index.members],
                         [('19', 'data/first.bin', 19), ('4', 'second.bin', 20)])
        self.assertEqual(sum(length for _, length in source.reads), directory_end)
        self.assertEqual(source.tell(), directory_end)
        self.assertIsInstance(index, ArchiveIndex)
        self.codec._snapshot(source, index, CONFIG)

    def test_raw_reads_noop_and_identical_replacements_are_exact_bytes(self):
        raw = fixture(unused=2)
        source, index = self.inspect(raw)
        self.assertEqual(self.member(source, index, '19'), b'Owned first payload')
        self.assertEqual(self.member(source, index, '4'), b'Owned second payload')
        for replacements in ({}, {'19': b'Owned first payload'},
                             {'4': b'Owned second payload', '19': b'Owned first payload'}):
            self.assertEqual(self.rebuilt(source, index, replacements), raw)

    def test_writer_appends_selected_data_and_preserves_opaque_bytes_and_other_entries(self):
        raw = fixture(unused=2)
        source, index = self.inspect(raw)
        replacement = b'Owned replacement with a different length' * 5
        rebuilt = self.rebuilt(source, index, {'19': replacement})
        changed = HEADER_SIZE + 8
        self.assertEqual(rebuilt[:changed], raw[:changed])
        self.assertEqual(rebuilt[changed + 24:len(raw)], raw[changed + 24:])
        self.assertEqual(struct.unpack_from('<I', rebuilt, 8), (4,))
        offset, stored, expanded = struct.unpack_from('<QQQ', rebuilt, changed)
        self.assertEqual(offset % ALIGNMENT, 0)
        self.assertGreaterEqual(offset, len(raw))
        self.assertEqual((stored, expanded), (len(replacement), len(replacement)))
        rebuilt_source, rebuilt_index = self.inspect(rebuilt)
        self.assertEqual([member.key for member in rebuilt_index.members], ['19', '4'])
        self.assertEqual(self.member(rebuilt_source, rebuilt_index, '19'), replacement)
        self.assertEqual(self.member(rebuilt_source, rebuilt_index, '4'), b'Owned second payload')
        self.assertEqual(self.rebuilt(rebuilt_source, rebuilt_index, {}), rebuilt)

    def test_multiple_changes_follow_directory_order_and_allow_zero_length(self):
        raw = fixture()
        source, index = self.inspect(raw)
        forward = self.rebuilt(source, index, {'19': b'', '4': b'Changed last member'})
        reverse = self.rebuilt(source, index, {'4': b'Changed last member', '19': b''})
        self.assertEqual(forward, reverse)
        reopened, changed = self.inspect(forward)
        self.assertEqual(self.member(reopened, changed, '19'), b'')
        self.assertEqual(self.member(reopened, changed, '4'), b'Changed last member')

    def test_unknown_variants_compression_and_raw_length_disagreement_are_rejected(self):
        original = fixture()
        mutations = []
        for minor, major in ((0, 1), (1, 2), (0, 3)):
            raw = bytearray(original)
            struct.pack_into('<HH', raw, 4, minor, major)
            mutations.append(raw)
        for flag in (1, 2, 0xffffffff):
            raw = bytearray(original)
            struct.pack_into('<I', raw, HEADER_SIZE, flag)
            mutations.append(raw)
        raw = bytearray(original)
        struct.pack_into('<Q', raw, HEADER_SIZE + 16, 1)
        mutations.append(raw)
        for raw in mutations:
            with self.subTest(header=bytes(raw[:12])), self.assertRaises(GameAssetError):
                self.inspect(raw)
        for config in ({}, {'variant': 'mpk1'}, {'variant': VARIANT, 'key': 'not-supported'}, None, []):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(original), config)

    def test_offset_truncation_overlap_and_resource_budgets_fail_before_payload_reads(self):
        original = fixture(trailer=b'')
        mutations = [original[:count] for count in (0, 3, 11, HEADER_SIZE - 1,
                     HEADER_SIZE + ENTRY_SIZE - 1, len(original) - 1)]
        for offset in (0, HEADER_SIZE, 2049, len(original) + 2048, 0xfffffffffffff800):
            raw = bytearray(original)
            struct.pack_into('<Q', raw, HEADER_SIZE + 8, offset)
            mutations.append(raw)
        for size in (MAX_MEMBER + 1, 0xffffffffffffffff):
            raw = bytearray(original)
            struct.pack_into('<QQ', raw, HEADER_SIZE + 16, size, size)
            mutations.append(raw)
        raw = bytearray(original)
        struct.pack_into('<I', raw, 8, MAX_MEMBERS + 1)
        mutations.append(raw)
        raw = bytearray(original)
        struct.pack_into('<Q', raw, HEADER_SIZE + ENTRY_SIZE + 8,
                         struct.unpack_from('<Q', original, HEADER_SIZE + 8)[0])
        mutations.append(raw)
        for raw in mutations:
            with self.subTest(size=len(raw)), self.assertRaises(GameAssetError):
                self.inspect(raw)
        class Huge(BytesIO):
            def tell(self):
                return MAX_ARCHIVE + 1 if super().tell() == len(original) else super().tell()
        with self.assertRaises(GameAssetError):
            self.codec.inspect(Huge(original), CONFIG)

    def test_unsafe_ascii_names_duplicate_names_ids_and_nonterminal_unused_slots_are_rejected(self):
        original = fixture()
        mutations = []
        for name in (b'', b'../escape', b'/absolute', b'a\\b', b'NUL.bin', b'name\n', b'\xff.bin', b'A' * 224):
            raw = bytearray(original)
            raw[HEADER_SIZE + 32:HEADER_SIZE + ENTRY_SIZE] = (name + bytes(224))[:224]
            mutations.append(raw)
        for identity in (19,):
            raw = bytearray(original)
            struct.pack_into('<I', raw, HEADER_SIZE + ENTRY_SIZE + 4, identity)
            mutations.append(raw)
        for name in (b'data/first.bin', b'DATA/FIRST.BIN'):
            raw = bytearray(original)
            raw[HEADER_SIZE + ENTRY_SIZE + 32:HEADER_SIZE + 2 * ENTRY_SIZE] = (name + bytes(224))[:224]
            mutations.append(raw)
        raw = bytearray(original)
        raw[HEADER_SIZE:HEADER_SIZE + ENTRY_SIZE] = bytes(ENTRY_SIZE)
        mutations.append(raw)
        for raw in mutations:
            with self.subTest(header=bytes(raw[HEADER_SIZE:HEADER_SIZE + 32])), self.assertRaises(GameAssetError):
                self.inspect(raw)

    def test_snapshot_and_unknown_replacements_are_rejected_before_output(self):
        raw = fixture()
        source, index = self.inspect(raw)
        altered = bytearray(raw)
        altered[12] ^= 1
        other = bytearray(raw)
        other[HEADER_SIZE + ENTRY_SIZE + 40] ^= 1
        for stream, selected in ((AuditedInput(altered), index), (AuditedInput(other), index),
                                 (source, replace(index, codec_id='foreign:mpk')),
                                 (source, replace(index, state={})),
                                 (source, replace(index, members=(ArchiveMember('19', 'changed.bin', 19),)))):
            output = AuditedOutput()
            with self.subTest(index=selected.codec_id), self.assertRaises(GameAssetError):
                self.codec.rebuild(stream, selected, {}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
        output = AuditedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'absent': BytesIO(b'bad')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, index, 'absent', output, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, source, CONFIG)

    def test_derived_entry_offsets_and_write_slots_must_match_source_directory(self):
        source, index = self.inspect(fixture([(1, 'first.bin', b'AAA'), (2, 'second.bin', b'BBB')]))
        first, second = index.state.entries
        moved = replace(first, offset=second.offset)
        by_key = dict(index.state.by_key)
        by_key[first.key] = moved
        read_forgery = replace(index, state=replace(index.state, by_key=by_key))
        # Keeping raw directory bytes used to let this read BBB as member 1.
        output = AuditedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, read_forgery, first.key, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        # Keeping those same bytes also used to patch member 2's directory slot.
        write_forgery = replace(index, state=replace(index.state,
            entries=(replace(first, slot=second.slot), second)))
        output = AuditedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, write_forgery, {first.key: BytesIO(b'CCC')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_replacement_and_export_budgets_are_admitted_before_output(self):
        source, index = self.inspect(fixture())
        for limit, value in (('MAX_MEMBER', 3), ('MAX_ARCHIVE', len(source.getvalue()) + 1)):
            output = AuditedOutput()
            with self.subTest(limit=limit), patch('plugins.vn_mages_container.archive.' + limit, value), self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {'19': BytesIO(b'A different payload')}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
        output = BytesIO(b'preexisting bytes')
        output.seek(0)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'preexisting bytes')

    def test_bounded_streaming_and_cancellation_before_and_during_operations(self):
        body = b'x' * (CHUNK * 5 + 17)
        source, index = self.inspect(fixture([(1, 'large.bin', body)]))
        self.assertEqual(self.member(source, index, '1'), body)
        changed = self.rebuilt(source, index, {'1': body + b'changed'})
        reopened, changed_index = self.inspect(changed)
        self.assertEqual(self.member(reopened, changed_index, '1'), body + b'changed')
        self.codec.cancellation = Cancellation(lambda: True)
        for operation in ('inspect', 'read', 'rebuild'):
            with self.subTest(operation=operation), self.assertRaises(PluginError) as raised:
                if operation == 'inspect':
                    self.codec.inspect(source, CONFIG)
                elif operation == 'read':
                    self.member(source, index, '1')
                else:
                    self.rebuilt(source, index, {})
            self.assertEqual(raised.exception.code, 'cancelled')
        cancelled = [False]
        self.codec.cancellation = Cancellation(lambda: cancelled[0])
        class StopDuringRead(AuditedInput):
            def read(self, size=-1):
                data = super().read(size)
                if self.tell() > 2048:
                    cancelled[0] = True
                return data
        output = AuditedOutput()
        with self.assertRaises(PluginError):
            self.codec.read_member(StopDuringRead(source.getvalue()), index, '1', output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_registry_and_lazy_plugin_registration_preserve_disabled_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / 'plugins/engines/vn_mages_container', root / 'vn_mages_container',
                            ignore=shutil.ignore_patterns('__pycache__'))
            config = {'PLUGINS': {}}
            manager = PluginManager(root, config_getter=lambda: config)
            self.addCleanup(manager.shutdown)
            self.assertEqual(manager.discovery_errors, [])
            self.assertIsNone(manager.records['vn_mages_container']['context'])
            manifest = json.loads((root / 'vn_mages_container/plugin.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['capabilities'], ['archive_codecs', 'image_codecs'])
            self.assertFalse(manifest['enabled_by_default'])
            self.assertIn('vn_mages_container:png', manifest['image_codecs'])
            self.assertIn('vn_mages_container:mpk', manifest['archive_codecs'])
            self.assertNotIn('game_profiles', manifest)
            registry = GameAssetRegistry()
            manager.register_game_assets(registry)
            raw = fixture()
            with self.assertRaises(GameAssetError):
                registry.inspect(self.codec.codec_id, BytesIO(raw), CONFIG, version='1.0.0')
            config['PLUGINS']['vn_mages_container'] = {'enabled': True}
            index = registry.inspect(self.codec.codec_id, BytesIO(raw), CONFIG, version='1.0.0')
            context = manager.records['vn_mages_container']['context']
            self.assertIsNotNone(context)
            self.assertCountEqual(manifest['archive_codecs'], context.archive_codecs)
            self.assertCountEqual(manifest['image_codecs'], context.image_codecs)
            output = BytesIO()
            registry.rebuild(self.codec.codec_id, BytesIO(raw), index, {}, output, CONFIG, version='1.0.0')
            self.assertEqual(output.getvalue(), raw)

    def test_deterministic_metadata_mutations_cannot_escape_or_break_noop(self):
        original = fixture(opaque=False, trailer=b'')
        generator = random.Random(902106)
        for _ in range(180):
            mutated = bytearray(original)
            for _ in range(generator.randint(1, 3)):
                mutated[generator.randrange(HEADER_SIZE + 2 * ENTRY_SIZE)] ^= generator.randrange(1, 256)
            try:
                source, index = self.inspect(mutated)
                for member in index.members:
                    self.member(source, index, member.key)
                self.assertEqual(self.rebuilt(source, index, {}), mutated)
            except GameAssetError:
                pass


if __name__ == '__main__':
    unittest.main()
