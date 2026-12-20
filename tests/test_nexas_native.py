"""Synthetic fixtures for the native NeXAS format and canonical replacements."""
from io import BytesIO
import struct
import unittest
import zlib

from plugins.vn_nexas.archive import NexasPac4, VARIANT as ARCHIVE, encode_index, decode_index
from plugins.vn_nexas.bmp_padding import NexasBmpPadding, VARIANT as BMP_PADDING
from plugins.vn_nexas.scenario import NexasDialogue, VARIANT as SCENARIO
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png


def script(text=b'@v12345678@s0003Original@nline'):
    pairs = ((0, 0), (5, 0), (0, 2), (5, 0), (0, 0), (5, 1), (0, 1), (5, 1), (7, (4 << 16) + 345))
    instructions = b''.join(struct.pack('<II', *pair) for pair in pairs)
    return (struct.pack('<I', len(pairs)) + instructions + struct.pack('<I', 2)
            + b'Owned actor\0' + text + b'\0' + struct.pack('<I', 1) + b'Owned property\0'
            + struct.pack('<I', 1) + bytes(range(68)))


def pac(files):
    body = bytearray(struct.pack('<4sII', b'PACv', len(files), 4))
    table = bytearray()
    for label, content, compressed in files:
        stored = zlib.compress(content) if compressed else content
        table.extend(struct.pack('<64sIII', label, len(body), len(content), len(stored)))
        body.extend(stored)
    index = encode_index(table)
    return bytes(body) + index + struct.pack('<I', len(index))


class NexasTests(unittest.TestCase):
    def test_huffman_roundtrips_and_rejects_truncation(self):
        raw = bytes(range(256)) * 3 + b'0' * 193
        encoded = encode_index(raw)
        self.assertEqual(decode_index(encoded, len(raw)), raw)
        with self.assertRaises(GameAssetError):
            decode_index(encoded[:-1], len(raw))

    def test_script_edits_keep_author_instruction_table_and_constants(self):
        cfg = {'variant': SCENARIO}
        codec = NexasDialogue()
        baseline = script()
        document = codec.parse(baseline, cfg)
        unit, = document.units
        self.assertEqual((unit.source, unit.speaker), ('@v12345678@s0003Original@nline', 'Owned actor'))
        target = '@v12345678@s0003Different length@nline'
        updated = codec.render(document, {unit.key: target}, cfg)
        self.assertEqual(updated, script(target.encode('ascii')))
        self.assertEqual(codec.parse(updated, cfg).units[0].source, target)
        with self.assertRaisesRegex(FormatError, 'control'):
            codec.render(document, {unit.key: target.replace('@n', '')}, cfg)
        with self.assertRaisesRegex(FormatError, 'CP932'):
            codec.render(document, {unit.key: target + ' ł'}, cfg)

    def test_archive_native_ordinal_names_and_compression_are_preserved(self):
        cfg = {'variant': ARCHIVE, 'projection': 'script'}
        old = pac(((b'Native:part.bin', script(), True), (b'kept.dat', b'original plain bytes', False)))
        archive = NexasPac4()
        input_file = BytesIO(old)
        baseline = archive.inspect(input_file, cfg)
        self.assertEqual(baseline.members[0].name, 'script/00000-Native_part.bin')
        output = BytesIO()
        archive.rebuild(input_file, baseline, {}, output, cfg)
        self.assertEqual(output.getvalue(), old)
        output = BytesIO()
        changed = script(b'@s0003New line')
        archive.rebuild(input_file, baseline, {'0': BytesIO(changed)}, output, cfg)
        after = archive.inspect(output, cfg)
        self.assertEqual(after.state.records[0].label, baseline.state.records[0].label)
        self.assertTrue(after.state.records[0].compressed)
        readback = BytesIO()
        archive.read_member(output, after, '0', readback, cfg)
        self.assertEqual(readback.getvalue(), changed)
        output.seek(after.state.records[1].offset)
        self.assertEqual(output.read(after.state.records[1].stored), b'original plain bytes')

    def test_bmp_zero_padding_and_native_header_survive_pixel_edit(self):
        cfg = {'variant': BMP_PADDING}
        pixels = b'\x01\x02\x03\x00'
        padding = b'\0' * 6
        header = struct.pack('<2sIII', b'BM', 54 + len(pixels) + len(padding), 0, 54)
        dib = struct.pack('<IiiHHIIIIII', 40, 1, 1, 1, 24, 0, len(pixels) + len(padding), 0, 0, 0, 0)
        raw = header + dib + pixels + padding
        codec = NexasBmpPadding()
        document = codec.decode(raw, cfg)
        self.assertEqual(decode_png_rgba(document.frames[0].png), (1, 1, b'\x03\x02\x01\xff'))
        changed = codec.encode(document, {'0': encode_rgba_png(1, 1, b'\x05\x02\x01\xff')}, cfg)
        self.assertEqual(changed, raw[:54] + b'\x01\x02\x05\x00' + padding)
        with self.assertRaisesRegex(GameAssetError, 'all zero'):
            codec.decode(raw[:-1] + b'\x01', cfg)
