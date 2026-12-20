"""Owned Steam TEX fixtures: no original game pixels or foreign implementation."""
from dataclasses import replace
import random
import struct
import unittest

from plugins.vn_aquaplus_container.texture import (FIXED_VARIANT, MAX_PIXELS, RGBA_FORMAT,
    SIGNATURE, VARIANT, SteamTextureCodec)
from scriptneko.sdk import (Cancellation, GameAssetError, ImageDocument,
                            PluginContext, PluginError, decode_png_rgba, encode_rgba_png)
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}
FIXED_CONFIG = {'variant': FIXED_VARIANT}


def parts_tail(width, height):
    # Owned metadata from the explicitly qualified layout, not a game fixture.
    parts = b'Parts       ' + struct.pack('<II', 52, 1)
    coordinates = struct.pack('<8f', 0, 0, width, height, 0, 0, 1, 1)
    animation = b'Anime       ' + struct.pack('<II', 20, 0)
    return parts + coordinates + bytes(4) + animation + bytes(12)


def packed_tokens(tokens, unused=0):
    """Fixture grammar, specified as literal ints or (distance, length) pairs."""
    flags, data, pixels = [], bytearray(), bytearray()
    for start in range(0, len(tokens), 8):
        flag = 0
        group = tokens[start:start + 8]
        for bit, token in enumerate(group):
            if isinstance(token, tuple):
                distance, count = token
                flag |= 128 >> bit
                data += bytes((distance, count - 3))
                for _ in range(count):
                    pixels.append(pixels[-distance])
            else:
                data.append(token)
                pixels.append(token)
        if len(group) < 8:
            flag |= unused & ((1 << (8 - len(group))) - 1)
        flags.append(flag)
    return struct.pack('<4sIII', b'LZ77', len(pixels), len(tokens), 16 + len(flags)) + bytes(flags) + data, bytes(pixels)


def texture(width=3, height=2, rgba=None, packed=None, tail=b'', descriptor=RGBA_FORMAT):
    rgba = rgba if rgba is not None else bytes(i % 256 for i in range(width * height * 4))
    if packed is None:
        packed, _ = packed_tokens(list(rgba))
    end = 32 + len(packed)
    return (SIGNATURE + struct.pack('<I', end) + descriptor + struct.pack('<IHH', len(packed), width, height)
            + packed + b'\0' * (-end % 8) + tail)


def reference_expansion(native):
    """Slow byte-at-a-time reader with independently computed opcode positions."""
    stored = struct.unpack_from('<I', native, 24)[0]
    stream = native[32:32 + stored]
    _, expected, operations, data_at = struct.unpack_from('<4sIII', stream)
    output, cursor = [], data_at
    for operation in range(operations):
        is_reference = stream[16 + operation // 8] & (1 << (7 - operation % 8))
        if is_reference:
            distance, count = stream[cursor], stream[cursor + 1] + 3
            cursor += 2
            for _ in range(count):
                output.append(output[len(output) - distance])
        else:
            output.append(stream[cursor])
            cursor += 1
    if cursor != len(stream) or len(output) != expected:
        raise AssertionError('independent fixture decoder extent mismatch')
    return bytes(output)


class SteamTextureTests(unittest.TestCase):
    def setUp(self):
        self.codec = SteamTextureCodec()

    def decode(self, raw):
        return self.codec.decode(raw, CONFIG)

    def encode(self, document, replacements):
        return self.codec.encode(document, replacements, CONFIG)

    def assert_refused(self, raw):
        with self.assertRaises(GameAssetError):
            self.decode(raw)

    def test_rgba_channel_order_and_alpha_are_literal(self):
        rgba = b'\x11\x22\x33\0\x44\x55\x66\x80'
        doc = self.decode(texture(2, 1, rgba))
        self.assertEqual(decode_png_rgba(doc.frames[0].png), (2, 1, rgba))
        self.assertEqual(doc.codec_id, 'vn_aquaplus_container:tex')

    def test_empty_equal_noop_and_changed_literal_roundtrip(self):
        raw = texture()
        doc = self.decode(raw)
        self.assertEqual(self.encode(doc, {}), raw)
        self.assertEqual(self.encode(doc, {'canvas': doc.frames[0].png}), raw)
        rgba = b'\1\2\3\0' * 6
        result = self.encode(doc, {'canvas': encode_rgba_png(3, 2, rgba)})
        self.assertNotEqual(result, raw)
        self.assertEqual(reference_expansion(result), rgba)
        self.assertEqual(decode_png_rgba(self.decode(result).frames[0].png)[2], rgba)
        self.assertEqual(result[:12], raw[:12])
        self.assertEqual(result[16:24], raw[16:24])
        self.assertEqual(result[28:32], raw[28:32])

    def test_raw_rgba_source_and_literal_writer(self):
        rgba = bytes(range(16))
        raw = texture(2, 2, rgba, packed=rgba)
        doc = self.decode(raw)
        self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], rgba)
        changed = self.encode(doc, {'canvas': encode_rgba_png(2, 2, rgba[::-1])})
        self.assertEqual(changed[32:36], b'LZ77')
        self.assertEqual(reference_expansion(changed), rgba[::-1])

    def test_overlapping_reference_and_max_distance_length(self):
        for tokens in ([65, (1, 255)], list(range(255)) + [(255, 253)]):
            packed, rgba = packed_tokens(tokens)
            self.assertEqual(len(rgba) % 4, 0)
            doc = self.decode(texture(len(rgba) // 4, 1, packed=packed))
            self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], rgba)

    def test_many_owned_mixed_streams_against_independent_decoder(self):
        rng = random.Random(70532)
        for case in range(64):
            tokens, count = [], 0
            while count < 512:
                if count and rng.randrange(3):
                    length = min(rng.randrange(3, 80), 512 - count)
                    if length >= 3:
                        tokens.append((rng.randint(1, min(count, 255)), length))
                        count += length
                        continue
                tokens.append(rng.randrange(256))
                count += 1
            packed, rgba = packed_tokens(tokens, unused=127)
            raw = texture(128, 1, packed=packed)
            self.assertEqual(reference_expansion(raw), rgba, case)
            self.assertEqual(self.codec._parse(raw).rgba, rgba, case)

    def test_zero_and_before_start_backreferences_refused(self):
        for packed in (struct.pack('<4sIII', b'LZ77', 4, 2, 17) + b'\x40A\0\0',
                       struct.pack('<4sIII', b'LZ77', 4, 2, 17) + b'\x40A\2\0'):
            self.assert_refused(texture(1, 1, packed=packed))

    def test_wrapped_reference_lengths_are_explicitly_unsupported(self):
        for value in (253, 254, 255):
            packed = struct.pack('<4sIII', b'LZ77', 4, 2, 17) + b'\x40A\1' + bytes([value])
            self.assert_refused(texture(1, 1, packed=packed))

    def test_truncated_tokens_flags_trailing_and_operation_counts(self):
        good, _ = packed_tokens(list(range(16)))
        for packed in (good[:-1], good + b'X', good[:16], good[:17],
                       good[:8] + struct.pack('<I', 0) + good[12:],
                       good[:8] + struct.pack('<I', 15) + good[12:],
                       good[:12] + struct.pack('<I', 17) + good[16:],
                       good[:4] + struct.pack('<I', 15) + good[8:]):
            self.assert_refused(texture(2, 2, packed=packed))

    def test_output_underflow_and_overflow(self):
        for packed in (struct.pack('<4sIII', b'LZ77', 4, 2, 17) + b'\x40A\1\1',
                       struct.pack('<4sIII', b'LZ77', 4, 2, 17) + b'\x40A\1\0' + b'X',
                       struct.pack('<4sIII', b'LZ77', 4, 4, 17) + b'\x20AB\2\0C'):
            self.assert_refused(texture(1, 1, packed=packed))

    def test_header_lengths_magic_descriptor_and_limits(self):
        raw = texture()
        for at, value in ((12, 31), (12, len(raw) + 1), (24, 0)):
            changed = bytearray(raw)
            struct.pack_into('<I', changed, at, value)
            self.assert_refused(bytes(changed))
        self.assert_refused(b'X' + raw[1:])
        self.assert_refused(texture(descriptor=b'\0' * 8))
        self.assert_refused(texture(0, 1, rgba=b''))
        changed = bytearray(raw)
        struct.pack_into('<HH', changed, 28, 8192, 8192)
        self.assertGreater(8192 * 8192, MAX_PIXELS)
        self.assert_refused(bytes(changed))

    def test_opaque_tail_and_nonzero_padding_allow_only_verbatim_noops(self):
        for raw in (texture(tail=b'OWNED-OPAQUE-SECTION'), texture(1, 1)[:-1] + b'X'):
            doc = self.decode(raw)
            self.assertEqual(self.encode(doc, {}), raw)
            self.assertEqual(self.encode(doc, {'canvas': doc.frames[0].png}), raw)
            frame = doc.frames[0]
            with self.assertRaises(GameAssetError):
                self.encode(doc, {'canvas': encode_rgba_png(frame.width, frame.height, b'\xff' * frame.width * frame.height * 4)})

    def test_snapshot_scalar_hidden_state_and_raw_tampering(self):
        raw = texture()
        doc = self.decode(raw)
        for forged in (replace(doc, raw=raw[:-1] + b'X'), replace(doc, state=replace(doc.state, width=3.0)),
                       replace(doc, state=replace(doc.state, variant='other')),
                       replace(doc, frames=(replace(doc.frames[0], state={'changed_safe': True}),)),
                       replace(doc, frames=(replace(doc.frames[0], png=encode_rgba_png(3, 2, b'\xff' * 24)),))):
            with self.assertRaises(GameAssetError):
                self.encode(forged, {})
        forged = self.decode(raw)
        object.__setattr__(forged, 'api_version', 1.0)
        with self.assertRaises(GameAssetError):
            self.encode(forged, {})

    def test_snapshot_cannot_forge_tail_write_permission(self):
        raw = texture(tail=b'OPAQUE')
        doc = self.decode(raw)
        with self.assertRaises(GameAssetError):
            self.encode(doc, {'canvas': encode_rgba_png(3, 2, b'\xff' * 24)})
        self.assertFalse(hasattr(doc.state, 'changed_safe'))

    def test_config_target_types_and_dimensions(self):
        raw = texture()
        doc = self.decode(raw)
        for config in ({}, {'variant': []}, {'variant': VARIANT, 'key': 0}, {'variant': 'guess'}):
            with self.assertRaises(GameAssetError):
                self.codec.decode(raw, config)
        for selected in ({'other': doc.frames[0].png}, {'canvas': bytearray(doc.frames[0].png)},
                         {'canvas': b'bad'}, {'canvas': encode_rgba_png(1, 1, b'\0' * 4)}):
            with self.assertRaises(GameAssetError):
                self.encode(doc, selected)

    def test_public_sdk_document_and_changed_growth_are_bounded(self):
        packed, rgba = packed_tokens([0, (1, 255)])
        raw = texture(64, 1, packed=packed)
        doc = self.decode(raw)
        self.assertIs(type(doc), ImageDocument)
        changed = bytes((value * 73 + 11) % 256 for value in range(len(rgba)))
        result = self.encode(doc, {'canvas': encode_rgba_png(64, 1, changed)})
        self.assertGreater(len(result), len(raw))
        self.assertEqual(reference_expansion(result), changed)
        self.assertEqual(len(result) % 8, 0)

    def test_cancellation_propagates_without_stream_reclassification(self):
        cancellation = Cancellation(lambda: True)
        codec = SteamTextureCodec(cancellation)
        with self.assertRaises(PluginError) as caught:
            codec.decode(texture(), CONFIG)
        self.assertEqual(caught.exception.code, 'cancelled')
        doc = self.decode(texture())
        with self.assertRaises(PluginError):
            codec.encode(doc, {}, CONFIG)

    def test_fixed_tokens_changes_only_literal_values_with_full_backward_equalities(self):
        packed, rgba = packed_tokens([1, 2, 3, 4, (4, 252)])
        raw = texture(64, 1, packed=packed, tail=parts_tail(64, 1))
        doc = self.codec.decode(raw, FIXED_CONFIG)
        target = bytes(value ^ 93 for value in rgba)
        result = self.codec.encode(doc, {'canvas': encode_rgba_png(64, 1, target)}, FIXED_CONFIG)
        self.assertEqual(len(result), len(raw))
        changed_positions = {i for i, (a, b) in enumerate(zip(raw, result)) if a != b}
        self.assertEqual(changed_positions, {49, 50, 51, 52})
        self.assertEqual(result[53:], raw[53:])
        self.assertEqual(result[:49], raw[:49])
        self.assertEqual(reference_expansion(result), target)
        self.assertEqual(decode_png_rgba(self.codec.decode(result, FIXED_CONFIG).frames[0].png)[2], target)
        self.assertEqual(self.codec.encode(doc, {}, FIXED_CONFIG), raw)
        self.assertEqual(self.codec.encode(doc, {'canvas': doc.frames[0].png}, FIXED_CONFIG), raw)

    def test_fixed_tokens_conflicting_alias_demand_is_refused(self):
        packed, rgba = packed_tokens([0, (1, 255)])
        raw = texture(64, 1, packed=packed, tail=parts_tail(64, 1))
        doc = self.codec.decode(raw, FIXED_CONFIG)
        target = b'\xff' + rgba[1:]
        with self.assertRaises(GameAssetError) as caught:
            self.codec.encode(doc, {'canvas': encode_rgba_png(64, 1, target)}, FIXED_CONFIG)
        self.assertEqual(caught.exception.code, 'representability')
        # A constant target satisfies every alias class, even though no source
        # literal originally contained this value.
        constant = b'\x77' * len(rgba)
        result = self.codec.encode(doc, {'canvas': encode_rgba_png(64, 1, constant)}, FIXED_CONFIG)
        self.assertEqual(reference_expansion(result), constant)

    def test_fixed_raw_canvas_preserves_tail_at_exact_native_offset(self):
        rgba = bytes(range(24))
        raw = texture(3, 2, packed=rgba, tail=parts_tail(3, 2))
        doc = self.codec.decode(raw, FIXED_CONFIG)
        result = self.codec.encode(doc, {'canvas': encode_rgba_png(3, 2, rgba[::-1])}, FIXED_CONFIG)
        self.assertEqual(result[:32], raw[:32])
        self.assertEqual(result[32:56], rgba[::-1])
        self.assertEqual(result[56:], raw[56:])
        self.assertEqual(len(result), len(raw))

    def test_fixed_variant_requires_exact_metadata_shape_and_snapshot_binding(self):
        raw = texture(tail=parts_tail(3, 2))
        doc = self.codec.decode(raw, FIXED_CONFIG)
        for modified in (raw[:-1] + b'X', texture(tail=parts_tail(3, 3)), texture(),
                         texture(tail=parts_tail(3, 2) + b'X')):
            with self.assertRaises(GameAssetError):
                self.codec.decode(modified, FIXED_CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {}, CONFIG)
        base = self.decode(raw)
        with self.assertRaises(GameAssetError):
            self.encode(base, {'canvas': encode_rgba_png(3, 2, b'\xff' * 24)})
        with self.assertRaises(GameAssetError):
            self.codec.encode(replace(doc, state=replace(doc.state, variant=VARIANT)), {}, FIXED_CONFIG)

    def test_fixed_many_owned_mixed_streams_reference_and_exact_preservation(self):
        rng = random.Random(5172)
        for case in range(32):
            tokens = list(rng.randbytes(16))
            total = 16
            while total < 256:
                amount = min(rng.randrange(3, 25), 256 - total)
                if amount >= 3:
                    tokens.append((rng.randrange(1, min(total, 255) + 1), amount))
                else:
                    tokens.extend(rng.randbytes(amount))
                total += amount
            packed, rgba = packed_tokens(tokens)
            raw = texture(64, 1, packed=packed, tail=parts_tail(64, 1))
            doc = self.codec.decode(raw, FIXED_CONFIG)
            target = bytes((value * 73 + 17) % 256 for value in rgba)
            result = self.codec.encode(doc, {'canvas': encode_rgba_png(64, 1, target)}, FIXED_CONFIG)
            self.assertEqual(reference_expansion(result), target, case)
            end = struct.unpack_from('<I', raw, 12)[0]
            self.assertEqual(result[:48], raw[:48], case)
            self.assertEqual(result[end:], raw[end:], case)
            self.assertEqual(len(result), len(raw), case)

    def test_public_registered_sdk_harness_accepts_both_explicit_variants(self):
        from plugins.vn_aquaplus_container.plugin import setup
        context = PluginContext('vn_aquaplus_container')
        setup(context)
        self.assertFalse(context.game_profiles)
        for config, raw in ((CONFIG, texture()), (FIXED_CONFIG, texture(tail=parts_tail(3, 2)))):
            target = encode_rgba_png(3, 2, b'\x33' * 24)
            result = exercise(context, images=[('vn_aquaplus_container:tex', raw, config, {'canvas': target})])[0]
            self.assertEqual(decode_png_rgba(self.codec.decode(result, config).frames[0].png)[2], b'\x33' * 24)


if __name__ == '__main__':
    unittest.main()
