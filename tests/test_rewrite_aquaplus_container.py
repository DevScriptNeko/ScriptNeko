"""Own synthetic SDAT structures; no game data or external implementation."""
from dataclasses import replace
from io import BytesIO
import struct
import unittest

from plugins.vn_aquaplus_container.archive import CHUNK, SteamSDATCodec, VARIANT
from scriptneko.sdk import GameAssetError

CONFIG = {'variant': VARIANT}


def fixture(files=None):
    if files is None:
        files = [('own/scene.bin', b'Own opaque story placeholder'), ('image.tex', b'Own opaque texture')]
    names, offsets = bytearray(), []
    for name, _ in files:
        offsets.append(4 * len(files) + len(names))
        names += name.encode('utf-8') + b'\0'
    metadata = bytearray(b'Filename    ' + struct.pack('<I', 16 + 4 * len(files) + len(names)))
    metadata += struct.pack('<' + 'I' * len(offsets), *offsets) + names
    while len(metadata) % 8:
        metadata += b'\xD1'
    pack_start = len(metadata)
    metadata += b'Pack        ' + struct.pack('<II', 20 + len(files) * 8, len(files))
    payload_at = (pack_start + 20 + len(files) * 8 + 7) & ~7
    data = bytearray()
    for _, payload in files:
        metadata += struct.pack('<II', payload_at + len(data), len(payload))
        data += payload
    while len(metadata) < payload_at:
        metadata += b'\xD2'
    return bytes(metadata) + bytes(data)


class BoundedIO(BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.reads = []

    def read(self, size=-1):
        if not 0 <= size <= CHUNK:
            raise AssertionError('Unbounded read')
        self.reads.append((self.tell(), size))
        return super().read(size)


class SDATRewriteTests(unittest.TestCase):
    def setUp(self):
        self.codec = SteamSDATCodec()

    def member_bytes(self, source, index, key):
        output = BytesIO()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def test_inspection_reads_only_metadata(self):
        source = BoundedIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        end = len(index.state.metadata)
        self.assertTrue(source.reads)
        self.assertTrue(all(at + size <= end for at, size in source.reads))
        self.assertEqual([m.name for m in index.members], ['own/scene.bin', 'image.tex'])
        self.assertEqual(self.codec.metadata_summary(source, CONFIG)['inner_formats_decoded'], 0)

    def test_utf8_names_virtual_root_and_empty_payload(self):
        source = BytesIO(fixture([('\\作品\\own.bin', b'own'), ('empty.txt', b'')]))
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([m.name for m in index.members], ['作品/own.bin', 'empty.txt'])
        self.assertEqual(self.member_bytes(source, index, index.members[0].key), b'own')
        self.assertEqual(self.member_bytes(source, index, index.members[1].key), b'')

    def test_noop_and_identical_replacement_are_byte_exact(self):
        raw = fixture()
        for replacements in ({}, {'member-000000': BytesIO(b'Own opaque story placeholder')}):
            source, output = BytesIO(raw), BytesIO()
            index = self.codec.inspect(source, CONFIG)
            self.codec.rebuild(source, index, replacements, output, CONFIG)
            self.assertEqual(output.getvalue(), raw)

    def test_edit_only_patches_record_and_appends_preserving_opaque_bytes(self):
        raw = fixture()
        source, output = BytesIO(raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        replacement = 'Own longer replacement żółw'.encode()
        self.codec.rebuild(source, index, {index.members[0].key: BytesIO(replacement)}, output, CONFIG)
        result = output.getvalue()
        changed = index.members[0].state.fields_at
        self.assertEqual(result[:changed], raw[:changed])
        self.assertEqual(result[changed + 8:len(raw)], raw[changed + 8:])
        self.assertEqual(result[len(raw):], replacement)
        again = self.codec.inspect(BytesIO(result), CONFIG)
        self.assertEqual(again.members[1].state, index.members[1].state)
        self.assertEqual(self.member_bytes(BytesIO(result), again, again.members[0].key), replacement)

    def test_empty_replacement_and_reparse(self):
        source, output = BytesIO(fixture()), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {index.members[0].key: BytesIO()}, output, CONFIG)
        again = self.codec.inspect(BytesIO(output.getvalue()), CONFIG)
        self.assertEqual(again.members[0].size, 0)
        self.assertEqual(self.member_bytes(BytesIO(output.getvalue()), again, again.members[0].key), b'')

    def test_explicit_variant_is_required(self):
        for config in ({}, {'variant': 'console-sdat'}, {'variant': VARIANT, 'key': 'not-used'}):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture()), config)

    def test_names_path_traversal_collisions_and_invalid_utf8_rejected(self):
        for name in ('../own', '/own', '\\\\server\\own', 'C:/own', 'own/CON.txt', 'own//file'):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture([(name, b'x')])), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(fixture([('own.bin', b'x'), ('OWN.BIN', b'y')])), CONFIG)
        raw = bytearray(fixture([('own.bin', b'x')]))
        raw[20] = 0xff
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(raw), CONFIG)

    def test_name_table_and_pack_count_corruption_rejected(self):
        for offset, value in ((12, 0xffffffff), (16, 0), (16, 5), (16, 0xffffffff)):
            raw = bytearray(fixture())
            struct.pack_into('<I', raw, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)
        raw = bytearray(fixture())
        pack_at = raw.index(b'Pack        ')
        struct.pack_into('<I', raw, pack_at + 16, 3)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(raw), CONFIG)

    def test_unknown_sections_out_of_bounds_and_overlap_rejected(self):
        raw = fixture()
        valid = self.codec.inspect(BytesIO(raw), CONFIG)
        for edit in ('magic', 'pack', 'metadata', 'outside', 'overlap', 'huge'):
            damaged = bytearray(raw)
            if edit == 'magic':
                damaged[0] = 0
            elif edit == 'pack':
                damaged[damaged.index(b'Pack        ')] = 0
            elif edit == 'metadata':
                struct.pack_into('<I', damaged, valid.members[0].state.fields_at, 0)
            elif edit == 'outside':
                struct.pack_into('<I', damaged, valid.members[0].state.fields_at, len(raw) + 1)
            elif edit == 'huge':
                struct.pack_into('<I', damaged, valid.members[0].state.fields_at + 4, 0xffffffff)
            else:
                struct.pack_into('<I', damaged, valid.members[1].state.fields_at, valid.members[0].state.offset)
            with self.subTest(edit=edit), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(damaged), CONFIG)

    def test_snapshot_binding_and_output_aliases_rejected_before_writes(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        for invalid in (replace(index, codec_id='other:codec'), replace(index, state=None)):
            output = BytesIO()
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, invalid, {}, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
        for output, replacements in ((source, {}), (BytesIO(), {index.members[0].key: source}),
                                     (BytesIO(b'occupied'), {})):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, replacements, output, CONFIG)
        source.seek(0)
        source.write(b'X')
        with self.assertRaises(GameAssetError) as error:
            self.codec.read_member(source, index, index.members[0].key, BytesIO(), CONFIG)
        self.assertEqual(error.exception.code, 'conflict')

    def test_forged_private_entry_positions_fail_before_read_or_rebuild(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        original = index.members[0]
        for changes in ({'offset': 0}, {'size': 1}, {'fields_at': 12},
                        {'offset': float(original.state.offset)}, {'fields_at': float(original.state.fields_at)}):
            members = (replace(original, state=replace(original.state, **changes)), *index.members[1:])
            self.assertEqual(members, index.members)
            forged = replace(index, members=members, state=replace(index.state, members=members))
            for action in ('read', 'rebuild'):
                with self.subTest(changes=changes, action=action):
                    output = BytesIO()
                    with self.assertRaises(GameAssetError) as error:
                        if action == 'read':
                            self.codec.read_member(source, forged, original.key, output, CONFIG)
                        else:
                            self.codec.rebuild(source, forged, {original.key: BytesIO(b'new')}, output, CONFIG)
                    self.assertEqual(error.exception.code, 'index')
                    self.assertEqual(output.getvalue(), b'')

    def test_forged_metadata_extents_are_rejected_before_output(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        for changes in ({'size': float(index.state.size)}, {'metadata': b''},
                        {'metadata': bytearray(index.state.metadata)}):
            output = BytesIO()
            with self.subTest(changes=changes), self.assertRaises(GameAssetError) as error:
                self.codec.rebuild(source, replace(index, state=replace(index.state, **changes)), {}, output, CONFIG)
            self.assertEqual(error.exception.code, 'index')
            self.assertEqual(output.getvalue(), b'')

    def test_unknown_replacement_key_and_payload_budget(self):
        source, output = BytesIO(fixture()), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'missing': BytesIO(b'own')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_large_opaque_payload_is_streamed_and_cancellable(self):
        raw = fixture([('own.bin', b'x' * (CHUNK * 3 + 7))])
        source, output = BoundedIO(raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)
        class Cancel:
            def check(self):
                raise GameAssetError('cancelled', 'Own synthetic cancellation')
        with self.assertRaises(GameAssetError):
            SteamSDATCodec(Cancel()).inspect(BytesIO(raw), CONFIG)

    def test_replacement_mutation_between_validation_and_copy_is_detected(self):
        class ChangingIO(BytesIO):
            def __init__(self):
                super().__init__(b'first')
                self.starts = 0

            def read(self, size=-1):
                if self.tell() == 0:
                    self.starts += 1
                    if self.starts == 2:
                        self.write(b'other')
                        self.seek(0)
                return super().read(size)
        source, output = BytesIO(fixture()), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {index.members[0].key: ChangingIO()}, output, CONFIG)

    def test_truncated_structures_are_rejected(self):
        raw = fixture()
        for cut in (0, 16, 24, len(raw) - 1):
            with self.subTest(cut=cut), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw[:cut]), CONFIG)


if __name__ == '__main__':
    unittest.main()
