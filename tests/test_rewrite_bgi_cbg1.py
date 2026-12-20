# SPDX-License-Identifier: GPL-3.0-only
"""Owned CBG1 pixels/streams; no original game resources."""
from dataclasses import replace
from copy import copy
from collections.abc import Mapping
import io
import struct
import unittest

from plugins.vn_bgi.archive import BgiArc20Codec
from plugins.vn_bgi.cbg_archive import BgiArc20Cbg1Codec
from plugins.vn_bgi.cbg1 import Cbg1ImageCodec, CONFIG, MAGIC, TALL_CONFIG
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png

ARC = {'variant': 'arc20-cbg1-native-v1', 'name_encoding': 'cp932'}


def own_image(width=3, height=2, channels=4, *, seed=0x12345678, padding=b''):
    # Independent scalar fixture, a fixed uniform Huffman table and a single
    # literal run. It does not import the encoder or its helper functions.
    plane = bytes((i * 37 + 19) & 255 for i in range(width * height * channels))
    diff = bytearray()
    for y in range(height):
        for x in range(width):
            for c in range(channels):
                at = (y * width + x) * channels + c
                left = plane[at - channels] if x else 0
                top = plane[at - width * channels] if y else 0
                average = (left + top) // 2 if x and y else left + top
                diff.append((plane[at] - average) % 256)
    count = len(diff)
    prefix = bytearray()
    while count > 127:
        prefix.append(count % 128 + 128)
        count //= 128
    prefix.append(count)
    packed = prefix + diff
    table = bytearray()
    key = seed
    for _ in range(256):
        # Same field recurrence expressed as explicit two-limb multiplication.
        product = 20021 * (key & 0xffff)
        high = (20021 * (key >> 16) + 346 * key + product // 65536) % 65536
        key = (high * 65536 + product % 65536 + 1) % 2**32
        table.append((1 + high) % 256)
    header = bytearray(48)
    header[:16] = MAGIC
    struct.pack_into('<HHI', header, 16, width, height, channels * 8)
    header[24:32] = b'OWNEDHDR'
    struct.pack_into('<III', header, 32, len(packed), seed, 256)
    header[46:48] = b'\x01\0'
    return bytes(header + table + packed) + padding, plane


def own_archive(items):
    header = b'BURIKO ARC20' + struct.pack('<I', len(items))
    index = bytearray(128 * len(items))
    body = bytearray(b'owned-padding')
    for ordinal, (name, raw) in enumerate(items):
        offset = ordinal * 128
        value = name.encode('cp932')
        index[offset:offset + len(value)] = value
        struct.pack_into('<II', index, offset + 96, len(body), len(raw))
        index[offset + 104:offset + 128] = bytes([ordinal + 1]) * 24
        body.extend(raw)
    return header + index + body


class CbgTests(unittest.TestCase):
    def setUp(self):
        self.codec = Cbg1ImageCodec()

    def test_owned_pixel_channels_predictor_and_noop(self):
        for channels in (1, 3, 4):
            for size in ((1, 1), (1, 4), (4, 1), (3, 2), (11, 9)):
                with self.subTest(channels=channels, size=size):
                    raw, plane = own_image(*size, channels)
                    doc = self.codec.decode(raw, CONFIG)
                    width, height, rgba = decode_png_rgba(doc.frames[0].png)
                    for i in range(width * height):
                        expected = ((plane[i],) * 3 + (255,) if channels == 1 else
                            (plane[i * channels + 2], plane[i * channels + 1], plane[i * channels],
                             plane[i * channels + 3] if channels == 4 else 255))
                        self.assertEqual(tuple(rgba[i * 4:i * 4 + 4]), expected)
                    self.assertEqual(self.codec.encode(doc, {}, CONFIG), raw)
                    self.assertEqual(self.codec.encode(doc, {'image': doc.frames[0].png}, CONFIG), raw)

    def test_tall_view_edit_preserves_other_rows_and_strict_geometry_gate(self):
        raw, _ = own_image(2, 8193)
        document = self.codec.decode(raw, TALL_CONFIG)
        self.assertEqual(len(document.frames), 9)
        self.assertEqual(self.codec.encode(document, {}, TALL_CONFIG), raw)
        with self.assertRaises(GameAssetError):
            self.codec.decode(raw, CONFIG)
        frame = document.frames[-1]
        self.assertEqual((frame.frame_id, frame.width, frame.height), ('rows-08192', 2, 1))
        _, _, pixels = decode_png_rgba(frame.png)
        changed = bytes([pixels[0] ^ 1]) + pixels[1:]
        output = self.codec.encode(document, {frame.frame_id: encode_rgba_png(2, 1, changed)}, TALL_CONFIG)
        fresh = self.codec.decode(output, TALL_CONFIG)
        self.assertEqual(fresh.frames[:-1], document.frames[:-1])
        self.assertEqual(decode_png_rgba(fresh.frames[-1].png), (2, 1, changed))

    def test_exact_pixel_edit_header_and_determinism(self):
        for channels in (1, 3, 4):
            raw, _ = own_image(channels=channels, padding=bytes(3))
            doc = self.codec.decode(raw, CONFIG)
            width, height, rgba = decode_png_rgba(doc.frames[0].png)
            changed = bytearray(rgba)
            changed[:3] = b'\x44' * 3
            png = encode_rgba_png(width, height, bytes(changed))
            out = self.codec.encode(doc, {'image': png}, CONFIG)
            self.assertEqual(self.codec.encode(doc, {'image': png}, CONFIG), out)
            self.assertEqual(out[:32], raw[:32])
            self.assertEqual(out[36:40], raw[36:40])
            self.assertEqual(decode_png_rgba(self.codec.decode(out, CONFIG).frames[0].png),
                             (width, height, bytes(changed)))

    def test_representation_and_canvas_are_not_silently_changed(self):
        raw, _ = own_image(channels=1)
        doc = self.codec.decode(raw, CONFIG)
        width, height, rgba = decode_png_rgba(doc.frames[0].png)
        for change in (b'\x01\x02\x03\xff', b'\x01\x01\x01\x80'):
            with self.assertRaises(GameAssetError):
                self.codec.encode(doc, {'image': encode_rgba_png(width, height, change + rgba[4:])}, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {'image': encode_rgba_png(1, 1, b'\x01\x01\x01\xff')}, CONFIG)

    def test_truncation_checksums_versions_and_trailing_payload(self):
        raw, _ = own_image()
        altered = []
        for at, value in ((0, 0), (46, 2), (44, 1), (45, 1), (48, raw[48] ^ 1)):
            item = bytearray(raw)
            item[at] = value
            altered.append(bytes(item))
        altered += [raw[:length] for length in (0, 16, 47, 48, 303, len(raw) - 1)]
        altered += [raw + b'\x01', raw + bytes(4)]
        for item in altered:
            with self.subTest(length=len(item)), self.assertRaises(GameAssetError):
                self.codec.decode(item, CONFIG)

    def test_bad_compression_metadata_and_zero_dimension(self):
        raw, _ = own_image()
        for offset, fmt, value in ((16, '<H', 0), (20, '<I', 16), (32, '<I', 0),
                                   (32, '<I', 2**32 - 1), (40, '<I', 255), (40, '<I', 1281)):
            changed = bytearray(raw)
            struct.pack_into(fmt, changed, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(GameAssetError):
                self.codec.decode(bytes(changed), CONFIG)

    def test_derived_and_public_snapshot_mutations(self):
        raw, _ = own_image()
        doc = self.codec.decode(raw, CONFIG)
        forged_frame = copy(doc.frames[0])
        object.__setattr__(forged_frame, 'width', True)
        forged_api = copy(doc)
        object.__setattr__(forged_api, 'api_version', True)
        for changed in (replace(doc, state=replace(doc.state, width=True)),
                        replace(doc, state=replace(doc.state, rgba=b'')),
                        replace(doc, frames=(forged_frame,)),
                        replace(doc, raw=raw + b'bad'), forged_api):
            with self.subTest(changed=repr(changed)[:30]), self.assertRaises(GameAssetError):
                self.codec.encode(changed, {}, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {'other': doc.frames[0].png}, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {'image': bytearray(doc.frames[0].png)}, CONFIG)

    def test_cancellation(self):
        class Stop:
            def check(self):
                raise GameAssetError('cancelled', 'Owned cancellation')
        raw, _ = own_image()
        with self.assertRaises(GameAssetError) as error:
            Cbg1ImageCodec(Stop()).decode(raw, CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')

    def test_replacement_callback_cannot_swap_validated_raw(self):
        raw, _ = own_image()
        doc = self.codec.decode(raw, CONFIG)

        class EmptyMutation(Mapping):
            def __iter__(self):
                object.__setattr__(doc, 'raw', b'callback-forged bytes')
                return iter(())

            def __len__(self):
                return 0

            def __getitem__(self, key):
                raise KeyError(key)

        self.assertEqual(self.codec.encode(doc, EmptyMutation(), CONFIG), raw)

        doc = self.codec.decode(raw, CONFIG)
        width, height, rgba = decode_png_rgba(doc.frames[0].png)
        changed_png = encode_rgba_png(width, height, b'\x01\x02\x03\x04' + rgba[4:])

        class ChangedMutation(EmptyMutation):
            def __iter__(self):
                object.__setattr__(doc, 'raw', b'callback-forged bytes')
                return iter(('image',))

            def __len__(self):
                return 1

            def __getitem__(self, key):
                return changed_png

        out = self.codec.encode(doc, ChangedMutation(), CONFIG)
        self.assertEqual(decode_png_rgba(self.codec.decode(out, CONFIG).frames[0].png),
                         (width, height, b'\x01\x02\x03\x04' + rgba[4:]))

    def test_archive_raw_codec_stays_closed_new_transport_preserves_body(self):
        image, _ = own_image()
        opaque = b'DSC FORMAT 1.00\0' + b'opaque owned bytes'
        source = own_archive([('owned', image), ('opaque', opaque)])
        codec = BgiArc20Cbg1Codec()
        index = codec.inspect(io.BytesIO(source), ARC)
        out = io.BytesIO()
        codec.read_member(io.BytesIO(source), index, index.members[0].key, out, ARC)
        self.assertEqual(out.getvalue(), image)
        raw_codec = BgiArc20Codec()
        raw_config = {'variant': 'arc20-raw-v1', 'name_encoding': 'cp932'}
        with self.assertRaises(GameAssetError):
            raw_codec.read_member(io.BytesIO(source), raw_codec.inspect(io.BytesIO(source), raw_config),
                                  'member-000000', io.BytesIO(), raw_config)
        opaque_copy = io.BytesIO()
        codec.read_member(io.BytesIO(source), index, 'member-000001', opaque_copy, ARC)
        self.assertEqual(opaque_copy.getvalue(), opaque)
        refused_output = io.BytesIO()
        with self.assertRaises(GameAssetError):
            codec.rebuild(io.BytesIO(source), index, {'member-000001': io.BytesIO(image)}, refused_output, ARC)
        self.assertEqual(refused_output.getvalue(), b'')
        for replacements in ({}, {'member-000000': io.BytesIO(image)}):
            out = io.BytesIO()
            codec.rebuild(io.BytesIO(source), index, replacements, out, ARC)
            self.assertEqual(out.getvalue(), source)
        doc = self.codec.decode(image, CONFIG)
        width, height, rgba = decode_png_rgba(doc.frames[0].png)
        changed = self.codec.encode(doc, {'image': encode_rgba_png(width, height, b'\x01\x02\x03\x04' + rgba[4:])}, CONFIG)
        out = io.BytesIO()
        codec.rebuild(io.BytesIO(source), index, {'member-000000': io.BytesIO(changed)}, out, ARC)
        result = out.getvalue()
        base = 16 + len(index.members) * 128
        self.assertEqual(result[base:len(source)], source[base:])
        after = codec.inspect(io.BytesIO(result), ARC)
        self.assertEqual(after.members[1].state, index.members[1].state)
        out = io.BytesIO()
        codec.read_member(io.BytesIO(result), after, 'member-000000', out, ARC)
        self.assertEqual(out.getvalue(), changed)

    def test_archive_output_callbacks_cannot_reposition_multichunk_source(self):
        image, _ = own_image(128, 256, 3)
        raw = own_archive([('owned', image)])
        source = io.BytesIO(raw)
        codec = BgiArc20Cbg1Codec()
        index = codec.inspect(source, ARC)

        class Output(io.BytesIO):
            def write(self, block):
                source.seek(0)
                return super().write(block)

        output = Output()
        codec.read_member(source, index, index.members[0].key, output, ARC)
        self.assertEqual(output.getvalue(), image)
        output = Output()
        codec.rebuild(source, index, {}, output, ARC)
        self.assertEqual(output.getvalue(), raw)


if __name__ == '__main__':
    unittest.main()
