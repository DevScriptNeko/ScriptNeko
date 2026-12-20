# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic System 4 fixtures. No game resources."""
from hashlib import sha256
from io import BytesIO
import struct
import unittest
import zlib

from PIL import Image

from plugins.vn_alicesoft_system4.afa2 import Afa2Archive, CONFIG as AFA
from plugins.vn_alicesoft_system4.ain6 import Ain6Messages, HEADER, VARIANT
from plugins.vn_alicesoft_system4.flat_qnt import CONFIG as FLAT, FlatQnt
from plugins.vn_alicesoft_system4.webp import System4Webp, CONFIG as WEBP, framing, with_length
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png


def archive(items):
    data_offset = 2048
    info = bytearray()
    body = bytearray()
    for name, value in items:
        name = name.encode('cp932')
        info += struct.pack('<II', len(name), len(name)) + name
        info += struct.pack('<IIII', 0x17, 0x21, 8 + len(body), len(value))
        body += value
    packed = zlib.compress(info)
    gap = data_offset - 44 - len(packed)
    return (struct.pack('<4sI8sIII4sIII', b'AFAH', 28, b'AlicArch', 2, 1, data_offset, b'INFO',
                        len(packed) + 16, len(info), len(items))
            + packed + b'DUMM' + struct.pack('<I', gap) + bytes(gap - 8)
            + b'DATA' + struct.pack('<I', 8 + len(body)) + body)


def ain_message(text):
    data = text.encode('cp932')
    return struct.pack('<I', len(data)) + bytes((b + i + 0x60) % 256 for i, b in enumerate(data))


def ain():
    code = b''.join(struct.pack('<HI', op, arg) for op, arg in
        ((0x41, 0), (0x41, 1), (0x00, 2), (0x00, 3), (0x30, 7), (0x59, 0), (0x59, 1)))
    prefix = b'VERS\x06\0\0\0KEYC\0\0\0\0CODE' + struct.pack('<I', len(code)) + code + b'FUNC'
    offset = len(prefix)
    prefix += b'MSG1' + struct.pack('<II', 2, 0)
    tail = b'MAIN\0\0\0\0SWI0\0\0\0\0GVER\0\0\0\0STR0\x02\0\0\0\0Owned Speaker\0FNAM'
    body = prefix + ain_message('Owned sentence.') + ain_message('Owned narration.') + tail
    packed = zlib.compress(body)
    raw = HEADER.pack(b'AI2\0\0\0\0\0', len(body), len(packed)) + packed
    config = dict(variant=VARIANT, message_offset=offset, prefix_sha256=sha256(prefix).hexdigest(),
                  tail_sha256=sha256(tail).hexdigest(), speaker_functions=[7], voice_function=8,
                  string_offset=tail.index(b'STR0'), switch_offset=tail.index(b'SWI0'))
    return raw, config


def flat_fixture():
    width, height = 3, 3
    pixels = [[tuple((11 + x * 27 + y * 41 + c * 19) % 256 for c in range(4))
               for x in range(width)] for y in range(height)]

    def residual(x, y, channel):
        if x >= width or y >= height:
            return 0x5a  # Opaque edge padding has a distinct test value.
        left = pixels[y][x - 1][channel] if x else 0
        up = pixels[y - 1][x][channel] if y else 0
        if x == y == 0:
            return pixels[y][x][channel]
        predict = (left + up) // 2 if x and y else left + up
        return (predict - pixels[y][x][channel]) % 256

    packed = []
    for channel in (2, 1, 0):
        for top in (0, 2):
            for left in (0, 2):
                for x, y in ((left, top), (left, top + 1), (left + 1, top), (left + 1, top + 1)):
                    packed.append(residual(x, y, channel))
    rgb = zlib.compress(bytes(packed))
    alpha = zlib.compress(bytes(residual(x, y, 3) for y in range(4) for x in range(4)))
    header = b'QNT\0' + struct.pack('<10I', 2, 68, 11, 17, width, height, 24, 19, len(rgb), len(alpha))
    qnt = header.ljust(68, b'\x37') + rgb + alpha

    def section(tag, data):
        return tag + struct.pack('<I', len(data)) + data

    def item(name, kind, payload):
        name_wire = name.ljust((len(name) + 3) & ~3, b'\0')
        data = payload.ljust((len(payload) + 3) & ~3, b'\0')
        return struct.pack('<I', len(name)) + name_wire + struct.pack('<II', kind, len(payload)) + data

    opaque = item(b'opaque-name', 7, b'opaque-library-payload')
    library = struct.pack('<I', 2) + item(b'not-interpreted', 2, b'\1\0\0\0' + qnt) + opaque
    flat = (section(b'ELNA', b'') + section(b'FLAT', b'\x07' + bytes(63))
            + section(b'MTLC', b'opaque-timeline') + section(b'LIBL', library))
    return flat, bytes(v for row in pixels for p in row for v in p), opaque


class System4OwnedTests(unittest.TestCase):
    def test_afa2_native_edit_preserves_unselected_data_and_table_fields(self):
        raw = archive([('a.webp', b'owned image'), ('b.webp', b'unselected owned image')])
        codec = Afa2Archive()
        stream = BytesIO(raw)
        index = codec.inspect(stream, AFA)
        same = BytesIO()
        codec.rebuild(stream, index, {}, same, AFA)
        self.assertEqual(same.getvalue(), raw)
        out = BytesIO()
        codec.rebuild(stream, index, {index.members[0].key: BytesIO(b'changed image')}, out, AFA)
        fresh = codec.inspect(out, AFA)
        first, second = fresh.members
        self.assertEqual(second, index.members[1])
        self.assertEqual(out.getvalue()[2056:len(raw)], raw[2056:])
        read = BytesIO()
        codec.read_member(out, fresh, first.key, read, AFA)
        self.assertEqual(read.getvalue(), b'changed image')
        with self.assertRaises(GameAssetError):
            codec.inspect(BytesIO(raw + b'x'), AFA)

    def test_ai2_text_edit_preserves_literal_native_speaker_and_opaque_sections(self):
        raw, config = ain()
        codec = Ain6Messages()
        doc = codec.parse(raw, config)
        self.assertEqual([u.speaker for u in doc.units], ['Owned Speaker', None])
        self.assertEqual(codec.render(doc, {}, config), raw)
        changed = codec.render(doc, {doc.units[0].key: 'Replacement.'}, config)
        fresh = codec.parse(changed, config)
        self.assertEqual([(u.source, u.speaker) for u in fresh.units],
                         [('Replacement.', 'Owned Speaker'), ('Owned narration.', None)])
        with self.assertRaises(FormatError):
            codec.render(doc, {doc.units[0].key: 'Unsafe [token]'}, config)
        with self.assertRaises(FormatError):
            codec.parse(raw, dict(config, tail_sha256='0' * 64))

    def test_system4_webp_preserves_private_chunk_and_advisory_extent(self):
        pixels = b'\x17\x32\xa2\xff' * 4
        stream = BytesIO()
        with Image.frombytes('RGBA', (2, 2), pixels) as image:
            image.save(stream, format='WEBP', lossless=True, exact=True)
        original = stream.getvalue()
        chunk = b'OVER' + struct.pack('<I', 8) + b'owned123'
        raw = with_length(original + chunk, len(original) + 12)
        codec = System4Webp()
        doc = codec.decode(raw, WEBP)
        self.assertEqual(codec.encode(doc, {}, WEBP), raw)
        frame = doc.frames[0]
        target = b'\xf0' + pixels[1:]
        encoded = codec.encode(doc, {frame.frame_id: encode_rgba_png(2, 2, target)}, WEBP)
        self.assertEqual(framing(encoded).opaque, chunk)
        new = codec.decode(encoded, WEBP)
        self.assertEqual(decode_png_rgba(new.frames[0].png)[2], target)
        with self.assertRaises(GameAssetError):
            codec.decode(with_length(raw, len(raw)), WEBP)

    def test_qnt2_sprite_wire_order_matches_independent_odd_geometry_fixture(self):
        raw, expected, opaque = flat_fixture()
        codec = FlatQnt()
        doc = codec.decode(raw, FLAT)
        frame, = doc.frames
        self.assertEqual(decode_png_rgba(frame.png), (3, 3, expected))
        self.assertEqual(codec.encode(doc, {}, FLAT), raw)
        changed = expected[:-1] + bytes([expected[-1] ^ 1])
        out = codec.encode(doc, {frame.frame_id: encode_rgba_png(3, 3, changed)}, FLAT)
        self.assertTrue(out.endswith(opaque))
        self.assertEqual(raw[:raw.index(b'LIBL')], out[:out.index(b'LIBL')])
        fresh, = codec.decode(out, FLAT).frames
        self.assertEqual(decode_png_rgba(fresh.png), (3, 3, changed))
