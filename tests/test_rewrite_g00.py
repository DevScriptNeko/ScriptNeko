"""Original generated G00 fixtures; no game pixels or upstream fixtures."""
from dataclasses import replace
import random
import struct
import unittest
from unittest.mock import patch

from plugins.vn_reallive.image_g00 import G00ImageCodec, MAX_BYTES, TYPE0, TYPE2
from plugins.vn_reallive import image_g00
from plugins.vn_reallive.plugin import setup
from scriptneko.sdk import (Cancellation, GameAssetError, PluginContext, PluginError,
                            decode_png_rgba, encode_rgba_png)
from scriptneko.sdk.testing import exercise


def literals(raw, unit=1):
    # Owned fixture encoder, deliberately only literals and noncanonical spare bits.
    return b''.join(b'\xff' + raw[i:i + unit * 8] for i in range(0, len(raw), unit * 8))


class AcceleratedG00Tests(unittest.TestCase):
    def test_equivalent_literal_and_overlapping_groups_across_chunk_boundary(self):
        codec = G00ImageCodec()
        for unit in (1, 3):
            seed = bytes(range(1, unit + 1))
            # One literal, then seven overlapping references. Repeat across chunks.
            packed = (b'\x01' + seed + b'\x1f\0' * 7) * 4100
            expected = seed * ((1 + 7 * (16 if unit == 3 else 17)) * 4100)
            for fn in (image_g00._accelerator() or image_g00._expand_chunk, None):
                with self.subTest(unit=unit, accelerated=bool(fn)), patch.object(image_g00, '_accelerator', return_value=fn):
                    self.assertEqual(codec._expand(packed, len(expected), unit), expected)
                    for bad in (packed[:-1], packed + b'\0', b'\x00' + packed[1:], packed[:-2] + b'\x00\x00'):
                        with self.assertRaises(GameAssetError):
                            codec._expand(bad, len(expected), unit)

    def test_truncated_large_stream_validation_and_cancellation(self):
        codec = G00ImageCodec()
        raw = bytes(range(256)) * 1024
        packed = literals(raw)
        with patch.object(image_g00, '_accelerator', return_value=image_g00._expand_chunk):
            self.assertEqual(codec._expand(packed, len(raw), 1), raw)
            for bad in (packed[:-1], packed[:-9]):
                with self.assertRaisesRegex(GameAssetError, 'literal|flags'):
                    codec._expand(bad, len(raw), 1)
            with patch.object(codec, 'check', side_effect=[None, None, RuntimeError('cancel')]):
                with self.assertRaisesRegex(RuntimeError, 'cancel'):
                    codec._expand(packed, len(raw), 1)


def type0(width=3, height=2, pixels=None, packed=None):
    pixels = pixels if pixels is not None else bytes(range(width * height * 3))
    packed = literals(pixels, 3) if packed is None else packed
    return struct.pack('<BHHII', 0, width, height, len(packed) + 8, width * height * 4) + packed


def rectangle(x, y, width, height, pixels):
    header = bytearray(b'R' * 92)
    struct.pack_into('<hh', header, 0, x, y)
    struct.pack_into('<hh', header, 6, width, height)
    return bytes(header) + pixels


def type2(width=3, height=2, parts=None, region=None, body=None):
    region = region if region is not None else (0, 0, width - 1, height - 1, 13, -7)
    if body is None:
        parts = parts if parts is not None else [rectangle(0, 0, width, height, bytes(range(width * height * 4)))]
        block = struct.pack('<HH', 1, len(parts)) + b'H' * 112 + b''.join(parts)
        # Gaps and trailing uninterpreted metadata stay at the same offsets.
        body = struct.pack('<III', 1, 16, len(block)) + b'GAPS' + block + b'TAIL'
    packed = literals(body)
    return struct.pack('<BHHI6iII', 2, width, height, 1, *region, len(packed) + 8, len(body)) + packed


class G00Tests(unittest.TestCase):
    def setUp(self):
        self.codec = G00ImageCodec()

    def decode(self, raw, variant):
        return self.codec.decode(raw, {'variant': variant})

    def encode(self, doc, replacements, variant):
        return self.codec.encode(doc, replacements, {'variant': variant})

    def test_type0_channels_and_opaque_alpha(self):
        doc = self.decode(type0(2, 1, b'\1\2\3\4\5\6'), TYPE0)
        self.assertEqual(decode_png_rgba(doc.frames[0].png), (2, 1, b'\3\2\1\xff\6\5\4\xff'))

    def test_type2_channels_alpha_and_metadata_preserved(self):
        raw = type2(2, 1, [rectangle(0, 0, 2, 1, b'\1\2\3\0\4\5\6\x80')])
        doc = self.decode(raw, TYPE2)
        self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], b'\3\2\1\0\6\5\4\x80')
        pixels = b'\11\12\13\14\15\16\17\20'
        output = self.encode(doc, {'canvas': encode_rgba_png(2, 1, pixels)}, TYPE2)
        self.assertEqual(output[:33], raw[:33])
        before = self.codec._parse(raw, TYPE2)
        after = self.codec._parse(output, TYPE2)
        at = before.parts[0][0]
        self.assertEqual(before.body[:at], after.body[:at])
        self.assertEqual(before.body[at + 8:], after.body[at + 8:])
        self.assertEqual(after.rgba, pixels)

    def test_public_harness_noop_and_changed_roundtrip_both_variants(self):
        context = PluginContext('vn_reallive')
        setup(context)
        self.assertFalse(context.game_profiles)
        for variant, raw in ((TYPE0, type0()), (TYPE2, type2())):
            with self.subTest(variant=variant):
                doc = self.decode(raw, variant)
                original = decode_png_rgba(doc.frames[0].png)[2]
                pixels = bytes([original[0] ^ 127]) + original[1:]
                png = encode_rgba_png(3, 2, pixels)
                output = exercise(context, images=[('vn_reallive:g00', raw, {'variant': variant}, {'canvas': png})])[0]
                self.assertEqual(decode_png_rgba(self.decode(output, variant).frames[0].png)[2], pixels)
                self.assertEqual(self.encode(doc, {}, variant), raw)
                self.assertEqual(self.encode(doc, {'canvas': doc.frames[0].png}, variant), raw)
                self.assertEqual(self.encode(doc, {'canvas': png}, variant), output)

    def test_overlapping_lz_backreferences_both_units(self):
        # First literal followed by a self-overlapping copy, then the next literal.
        packed = b'\5ABC' + struct.pack('<H', (1 << 4) | 2) + b'XYZ'
        raw = type0(5, 1, b'ABC' * 4 + b'XYZ', packed)
        self.assertEqual(self.codec._parse(raw, TYPE0).body, b'ABC' * 4 + b'XYZ')
        self.assertEqual(self.codec._expand(b'\1Z' + struct.pack('<H', (1 << 4) | 15), 18, 1), b'Z' * 18)

    def test_lz_token_run_and_distance_boundaries(self):
        for unit in (1, 3):
            for distance in (1, 2, 15, 4095):
                prefix_units = ((distance + 7) // 8) * 8
                prefix = bytes((i * 13 + 7) % 256 for i in range(prefix_units * unit))
                for nibble in range(16):
                    length = (nibble + (1 if unit == 3 else 2)) * unit
                    period = prefix[-distance * unit:]
                    tail = (period * ((length + len(period) - 1) // len(period)))[:length]
                    packed = literals(prefix, unit) + b'\0' + struct.pack('<H', (distance << 4) | nibble)
                    self.assertEqual(self.codec._expand(packed, len(prefix) + length, unit), prefix + tail)

    def test_sparse_parts_preserve_holes_and_native_placement(self):
        raw = type2(4, 3, [rectangle(0, 0, 1, 1, b'\1\2\3\4')], (1, 1, 3, 2, 0, 0))
        doc = self.decode(raw, TYPE2)
        pixels = bytearray(decode_png_rgba(doc.frames[0].png)[2])
        self.assertEqual(pixels[20:24], b'\3\2\1\4')
        pixels[20:24] = b'\5\6\7\10'
        output = self.encode(doc, {'canvas': encode_rgba_png(4, 3, bytes(pixels))}, TYPE2)
        self.assertEqual(self.codec._parse(output, TYPE2).rgba, bytes(pixels))
        pixels[0] = 1
        with self.assertRaises(GameAssetError):
            self.encode(doc, {'canvas': encode_rgba_png(4, 3, bytes(pixels))}, TYPE2)

    def test_alpha_dimension_unknown_frame_and_png_contracts(self):
        doc = self.decode(type0(), TYPE0)
        cases = [{'other': doc.frames[0].png}, {'canvas': b'bad'}, {'canvas': 'bad'},
                 {'canvas': encode_rgba_png(1, 1, b'\0\0\0\xff')},
                 {'canvas': encode_rgba_png(3, 2, b'\0' * 24)}]
        for replacements in cases:
            with self.subTest(replacements=list(replacements)):
                with self.assertRaises(GameAssetError):
                    self.encode(doc, replacements, TYPE0)

    def test_explicit_config_and_unsupported_types(self):
        for config in ({}, {'variant': 'guess'}, {'variant': TYPE0, 'key': 1}, {'variant': []}):
            with self.assertRaises(GameAssetError):
                self.codec.decode(type0(), config)
        for raw, variant in ((type0(), TYPE2), (b'\1' + type0()[1:], TYPE0), (b'\3' + type0()[1:], TYPE0),
                             (type2()[:5] + struct.pack('<I', 2) + type2()[9:], TYPE2)):
            with self.assertRaises(GameAssetError):
                self.decode(raw, variant)

    def test_snapshot_binding(self):
        doc = self.decode(type0(), TYPE0)
        changed_png = encode_rgba_png(3, 2, b'\0\0\0\xff' * 6)
        cases = [replace(doc, codec_id='other:id'), replace(doc, raw=doc.raw[:-1] + b'X'),
                 replace(doc, state=None), replace(doc, frames=(replace(doc.frames[0], png=changed_png),)),
                 replace(doc, frames=(replace(doc.frames[0], frame_id='other'),))]
        for invalid in cases:
            with self.assertRaises(GameAssetError):
                self.encode(invalid, {}, TYPE0)
        with self.assertRaises(GameAssetError):
            self.encode(doc, {}, TYPE2)

    def test_compression_invalid_distance_truncation_overrun_trailing(self):
        cases = [(b'\0\0\0', 3, 3), (b'\0\20\0', 3, 3), (b'\1AB', 3, 3),
                 (b'\1A\x10\0', 2, 1), (b'\1Aextra', 1, 1), (b'', 1, 1), (b'\0\1', 1, 1)]
        for packed, length, unit in cases:
            with self.subTest(packed=packed):
                with self.assertRaises(GameAssetError):
                    self.codec._expand(packed, length, unit)

    def test_native_bounds_counts_and_overlaps(self):
        raw = type0()
        cases = [b'', raw[:12], raw[:-1], raw + b'X', b'\0\0\0' + raw[3:],
                 raw[:9] + struct.pack('<I', 19) + raw[13:]]
        for invalid in cases:
            with self.assertRaises(GameAssetError):
                self.decode(invalid, TYPE0)
        blocks = [b'\0' * 11, struct.pack('<III', 2, 12, 116) + b'\0' * 116,
                  struct.pack('<III', 1, 0, 116) + b'\0' * 116,
                  struct.pack('<III', 1, 12, 117) + b'\0' * 116]
        variants = [type2(body=body) for body in blocks]
        variants += [type2(parts=[rectangle(-1, 0, 1, 1, b'\0' * 4)]),
                     type2(parts=[rectangle(0, 0, 4, 1, b'\0' * 16)]),
                     type2(parts=[rectangle(0, 0, 0, 1, b'')]),
                     type2(parts=[rectangle(0, 0, 1, 1, b'\0' * 4)] * 2),
                     type2(region=(-1, 0, 2, 1, 0, 0))]
        for invalid in variants:
            with self.assertRaises(GameAssetError):
                self.decode(invalid, TYPE2)

    def test_declared_allocation_and_region_block_fields_are_strict(self):
        raw = type0()
        self.assertEqual(struct.unpack_from('<I', raw, 9)[0], 3 * 2 * 4)
        with self.assertRaises(GameAssetError):
            self.decode(raw[:9] + struct.pack('<I', 3 * 2 * 3) + raw[13:], TYPE0)
        native = self.codec._parse(type2(), TYPE2)
        offset = struct.unpack_from('<I', native.body, 4)[0]
        for field, value in ((0, 2), (2, 0), (2, 2)):
            body = bytearray(native.body)
            struct.pack_into('<H', body, offset + field, value)
            with self.assertRaises(GameAssetError):
                self.decode(type2(body=bytes(body)), TYPE2)

    def test_budgets_before_allocation(self):
        raw = struct.pack('<BHHII', 0, 8192, 8192, 8, 8192 * 8192 * 3)
        with self.assertRaises(GameAssetError):
            self.decode(raw, TYPE0)
        for length in (0, MAX_BYTES + 1):
            with self.assertRaises(GameAssetError):
                self.codec._expand(b'', length, 1)
        with self.assertRaises(GameAssetError):
            self.codec._expand(b'\1A', MAX_BYTES, 1)
        with patch('plugins.vn_reallive.image_g00.MAX_BYTES', 20):
            with self.assertRaises(GameAssetError):
                self.codec._literals(b'A' * 20, 1)

    def test_cancellation_at_entry_during_lz_and_writer(self):
        codec = G00ImageCodec(Cancellation(lambda: True))
        for call in (lambda: codec.decode(type0(), {'variant': TYPE0}),
                     lambda: codec._expand(b'\1X', 1, 1), lambda: codec._literals(b'X', 1)):
            with self.assertRaises(PluginError) as error:
                call()
            self.assertEqual(error.exception.code, 'cancelled')
        calls = 0
        def requested():
            nonlocal calls
            calls += 1
            return calls >= 3
        codec = G00ImageCodec(Cancellation(requested))
        with self.assertRaises(PluginError):
            codec.decode(type0(128, 64, b'A' * (128 * 64 * 3)), {'variant': TYPE0})
        self.assertEqual(calls, 3)

    def test_deterministic_mutation_fuzz_is_bounded_and_errors_are_typed(self):
        randomizer = random.Random(7102)
        for variant, raw in ((TYPE0, type0()), (TYPE2, type2())):
            for _ in range(120):
                changed = bytearray(raw)
                for _ in range(randomizer.randrange(1, 4)):
                    at = randomizer.randrange(len(changed))
                    changed[at] ^= randomizer.randrange(1, 256)
                try:
                    doc = self.decode(bytes(changed), variant)
                except GameAssetError:
                    continue
                self.assertEqual(self.encode(doc, {}, variant), bytes(changed))

    def test_cancellation_callbacks_cannot_retarget_native_bytes_or_selected_pixels(self):
        for variant, raw in ((TYPE0, type0()), (TYPE2, type2())):
            original = self.decode(raw, variant)
            width, height, pixels = decode_png_rgba(original.frames[0].png)
            changed = encode_rgba_png(width, height, bytes([pixels[0] ^ 7]) + pixels[1:])
            for target in (original.frames[0].png, changed):
                expected = self.encode(original, {'canvas': target}, variant)
                for at in range(1, 33):
                    document = self.decode(raw, variant)
                    calls = 0

                    def retarget():
                        nonlocal calls
                        calls += 1
                        if calls == at:
                            object.__setattr__(document, 'raw', b'X' * len(raw))
                        return False

                    codec = G00ImageCodec(Cancellation(retarget))
                    try:
                        result = codec.encode(document, {'canvas': target}, {'variant': variant})
                    except GameAssetError as error:
                        self.assertEqual(error.code, 'snapshot')
                    else:
                        self.assertEqual(result, expected)
            selected = {'canvas': original.frames[0].png}

            def change_request():
                selected['canvas'] = changed
                return False

            codec = G00ImageCodec(Cancellation(change_request))
            self.assertEqual(codec.encode(original, selected, {'variant': variant}), raw)


if __name__ == '__main__':
    unittest.main()
