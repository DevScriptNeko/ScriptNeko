"""Owned generated CZ images and token streams; no native/game fixtures."""
from dataclasses import replace
from hashlib import sha256
import random
import struct
import unittest
from unittest.mock import patch

from plugins.vn_luca.cz import CzImageCodec
from scriptneko.sdk import GameAssetError, PluginContext, decode_png_rgba, encode_rgba_png
from scriptneko.sdk.testing import exercise


def literal_chunks(body, chunk_size=23):
    chunks = [body[at:at + chunk_size] for at in range(0, len(body), chunk_size)]
    return (struct.pack('<I', len(chunks)) + b''.join(struct.pack('<II', len(chunk), len(chunk)) for chunk in chunks)
            + b''.join(struct.pack('<H', byte) for chunk in chunks for byte in chunk))


def token_chunk(codes, raw_size):
    return struct.pack('<III', 1, len(codes), raw_size) + struct.pack('<' + 'H' * len(codes), *codes)


def naive_filter(body, width, height, channels):
    # Independent byte-at-a-time fixture generation, including wraparound.
    stride = width * channels
    out = bytearray(body)
    for row in range(height):
        if row % ((height + 2) // 3):
            for column in range(stride):
                at = row * stride + column
                out[at] = (body[at] - body[at - stride]) % 256
    return bytes(out)


def fixture(kind=0, width=3, height=8, depth=32, rgba=None, indices=None, palette=None, header_length=28):
    header = bytearray(b'OWNED!' * ((header_length + 5) // 6))[:header_length]
    header[:4] = b'CZ' + str(kind).encode() + b'\0'
    struct.pack_into('<IHHH', header, 4, header_length, width, height, depth)
    header[14] = 4
    if depth == 8:
        palette = palette if palette is not None else b''.join(bytes((i, i ^ 85, 255 - i, i)) for i in range(256))
        body = indices if indices is not None else bytes((i * 13) % 256 for i in range(width * height))
        rgba = b''.join(palette[index * 4:index * 4 + 4] for index in body)
    else:
        palette = b''
        rgba = rgba if rgba is not None else bytes((i * 17 + 231) % 256 for i in range(width * height * 4))
        body = rgba
    if kind == 3:
        body = naive_filter(body, width, height, depth // 8)
    elif kind == 4:
        rgb = b''.join(rgba[i:i + 3] for i in range(0, len(rgba), 4))
        body = naive_filter(rgb, width, height, 3) + naive_filter(rgba[3::4], width, height, 1)
    return bytes(header) + palette + (body if kind == 0 else literal_chunks(body)), rgba


class CzTests(unittest.TestCase):
    def setUp(self):
        self.codec = CzImageCodec()

    @staticmethod
    def config(kind):
        return {'variant': f'cz{kind}-v1'}

    def test_all_four_rgba_and_three_indexed_variants(self):
        for kind in (0, 1, 3, 4):
            for depth in (8, 32):
                if (kind, depth) == (4, 8):
                    continue
                with self.subTest(kind=kind, depth=depth):
                    raw, pixels = fixture(kind, depth=depth)
                    doc = self.codec.decode(raw, self.config(kind))
                    self.assertEqual(decode_png_rgba(doc.frames[0].png), (3, 8, pixels))
                    self.assertEqual(self.codec.encode(doc, {}, self.config(kind)), raw)
                    self.assertEqual(self.codec.encode(doc, {'canvas': doc.frames[0].png}, self.config(kind)), raw)

    def test_changed_native_roundtrip_header_alpha_and_palette(self):
        for kind in (0, 1, 3, 4):
            for depth in (8, 32):
                if (kind, depth) == (4, 8):
                    continue
                raw, pixels = fixture(kind, depth=depth, header_length=64 if kind == 0 else 36)
                doc = self.codec.decode(raw, self.config(kind))
                changed = bytes((7, 9, 11, 0)) + pixels[4:]
                result = self.codec.encode(doc, {'canvas': encode_rgba_png(3, 8, changed)}, self.config(kind))
                self.assertEqual(result[:struct.unpack_from('<I', raw, 4)[0]], raw[:struct.unpack_from('<I', raw, 4)[0]])
                self.assertEqual(decode_png_rgba(self.codec.decode(result, self.config(kind)).frames[0].png)[2], changed)
                self.assertEqual(self.codec.encode(self.codec.decode(result, self.config(kind)), {}, self.config(kind)), result)

    def test_token_phrases_special_next_and_dictionary_reset(self):
        self.assertEqual(self.codec._expand(token_chunk([65, 66, 257, 259, 90], 8), 8), b'ABABABAZ')
        self.assertEqual(self.codec._expand(token_chunk([65, 257, 90], 4), 4), b'AAAZ')
        packed = struct.pack('<I4I4H', 2, 2, 3, 2, 3, 65, 257, 66, 257)
        self.assertEqual(self.codec._expand(packed, 6), b'AAABBB')

    def test_dictionary_capacity_and_later_literal_tokens(self):
        # The next-code counter saturates at65536; later16-bit tokens still
        # refer to the existing table. No extra slot/write is allowed.
        codes = struct.pack('<HH', 65, 257) + b'A\0' * 65535 + struct.pack('<H', 65535)
        packed = struct.pack('<III', 1, 65538, 65540) + codes
        self.assertEqual(self.codec._expand(packed, 65540), b'A' * 65540)

    def test_real_phrase_fixture_as_rgba_image(self):
        raw, _ = fixture(1, width=2, height=1)
        raw = raw[:28] + token_chunk([65, 66, 257, 259, 90], 8)
        doc = self.codec.decode(raw, self.config(1))
        self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], b'ABABABAZ')
        self.assertEqual(self.codec.encode(doc, {}, self.config(1)), raw)

    def test_predictor_matches_independent_byte_filter_at_odd_strides(self):
        rng = random.Random(38177)
        for width in (1, 2, 3, 31):
            for height in (1, 2, 4, 7, 10):
                for channels in (1, 3, 4):
                    raw = rng.randbytes(width * height * channels)
                    packed = naive_filter(raw, width, height, channels)
                    self.assertEqual(self.codec._predict(raw, width, height, channels, inverse=True), packed)
                    self.assertEqual(self.codec._predict(packed, width, height, channels), raw)

    def test_compression_chunk_fields_tokens_and_trailing_are_strict(self):
        invalid = [b'', struct.pack('<I', 0), token_chunk([256], 1), token_chunk([257], 1),
                   token_chunk([65, 258], 3), token_chunk([65, 257], 2), token_chunk([65, 66], 3),
                   token_chunk([65], 2), token_chunk([65], 1) + b'X',
                   struct.pack('<IIIH', 1, 1, 0, 65), struct.pack('<IIIH', 1, 2, 1, 65)]
        for packed in invalid:
            with self.subTest(length=len(packed)):
                with self.assertRaises(GameAssetError):
                    self.codec._expand(packed, 3 if len(packed) >= 12 else 1)
        for packed, size in ((token_chunk([65, 257], 2), 2), (token_chunk([65, 66], 3), 3)):
            with self.assertRaises(GameAssetError):
                self.codec._expand(packed, size)

    def test_literal_writer_multichunk_with_exact_counts(self):
        body = bytes(range(251)) * 17
        with patch('plugins.vn_luca.cz.LITERAL_CHUNK', 511):
            packed = self.codec._pack(body)
        self.assertEqual(struct.unpack_from('<I', packed)[0], 9)
        self.assertEqual(self.codec._expand(packed, len(body)), body)

    def test_duplicate_palette_indices_same_pixels_keep_exact_raw(self):
        palette = b'\1\2\3\4' * 256
        raw, pixels = fixture(1, width=2, height=1, depth=8, indices=b'\7\x91', palette=palette)
        doc = self.codec.decode(raw, self.config(1))
        self.assertEqual(self.codec.encode(doc, {'canvas': encode_rgba_png(2, 1, pixels)}, self.config(1)), raw)

    def test_palette_exact_representability_and_new_color(self):
        raw, pixels = fixture(0, width=257, height=1, depth=8)
        doc = self.codec.decode(raw, self.config(0))
        # Original first256 indexes already use256 distinct RGBA colors.
        invalid = pixels[:1024] + b'\1\2\3\4'
        with self.assertRaises(GameAssetError) as error:
            self.codec.encode(doc, {'canvas': encode_rgba_png(257, 1, invalid)}, self.config(0))
        self.assertEqual(error.exception.code, 'nonrepresentable')
        replacement = b'\7\11\13\0' * 257
        result = self.codec.encode(doc, {'canvas': encode_rgba_png(257, 1, replacement)}, self.config(0))
        self.assertEqual(self.codec._parse(result, 'cz0-v1').rgba, replacement)

    def test_tag248_explicit_palette_indexed_roundtrip_and_frozen_palette(self):
        palette = b''.join(bytes((255, 255, 255, i)) for i in range(256))
        for kind in (0, 1):
            variant = f'cz{kind}-indexed8-tag248-v1'
            config = {'variant': variant}
            raw, pixels = fixture(kind, depth=8, palette=palette, header_length=64 if kind == 0 else 28)
            raw = raw[:12] + struct.pack('<H', 248) + raw[14:]
            doc = self.codec.decode(raw, config)
            self.assertEqual(self.codec._parse(raw, variant).depth_tag, 248)
            self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], pixels)
            self.assertEqual(self.codec.encode(doc, {}, config), raw)
            self.assertEqual(self.codec.encode(doc, {'canvas': doc.frames[0].png}, config), raw)
            changed = b'\xff\xff\xff\x80' + pixels[4:]
            result = self.codec.encode(doc, {'canvas': encode_rgba_png(3, 8, changed)}, config)
            header_length = struct.unpack_from('<I', raw, 4)[0]
            self.assertEqual(result[:header_length + 1024], raw[:header_length + 1024])
            self.assertEqual(self.codec._parse(result, variant).rgba, changed)
            with self.assertRaises(GameAssetError) as error:
                self.codec.encode(doc, {'canvas': encode_rgba_png(3, 8, b'\7\11\13\x80' + pixels[4:])}, config)
            self.assertEqual(error.exception.code, 'nonrepresentable')
            with self.assertRaises(GameAssetError):
                self.codec.decode(raw, self.config(kind))

    def test_tag248_requires_own_tag_header_and_constant_rgb_palette(self):
        variant = {'variant': 'cz0-indexed8-tag248-v1'}
        palette = b''.join(bytes((i, i, i, i)) for i in range(256))
        raw, _ = fixture(0, depth=8, palette=palette, header_length=64)
        for invalid in (raw, raw[:12] + struct.pack('<H', 248) + raw[14:]):
            with self.assertRaises(GameAssetError):
                self.codec.decode(invalid, variant)
        raw, _ = fixture(0, depth=8, palette=b'\xff\xff\xff\xff' * 256)
        with self.assertRaises(GameAssetError):
            self.codec.decode(raw[:12] + struct.pack('<H', 248) + raw[14:], variant)

    def test_tag248_nonlinear_alpha_aliases_and_missing_alpha(self):
        palette = b''.join(bytes((0, 0, 0, i * i // 255)) for i in range(256))
        available = set(palette[3::4])
        missing = next(alpha for alpha in range(256) if alpha not in available)
        for kind in (0, 1):
            config = {'variant': f'cz{kind}-indexed8-tag248-v1'}
            raw, pixels = fixture(kind, width=3, height=1, depth=8, palette=palette,
                                  indices=b'\0\1\xff', header_length=64 if kind == 0 else 28)
            raw = raw[:12] + struct.pack('<H', 248) + raw[14:]
            doc = self.codec.decode(raw, config)
            self.assertEqual(self.codec.encode(doc, {'canvas': doc.frames[0].png}, config), raw)
            target = b'\0\0\0\xff' + pixels[4:]
            result = self.codec.encode(doc, {'canvas': encode_rgba_png(3, 1, target)}, config)
            header_length = struct.unpack_from('<I', raw, 4)[0]
            self.assertEqual(result[:header_length + 1024], raw[:header_length + 1024])
            self.assertEqual(self.codec._parse(result, config['variant']).rgba, target)
            with self.assertRaises(GameAssetError) as error:
                self.codec.encode(doc, {'canvas': encode_rgba_png(3, 1, bytes((0, 0, 0, missing)) + pixels[4:])}, config)
            self.assertEqual(error.exception.code, 'nonrepresentable')

    def test_parallel_decode_has_no_shared_native_buffers(self):
        from concurrent.futures import ThreadPoolExecutor
        inputs = [fixture(kind) for kind in (0, 1, 3, 4)] * 4
        kinds = [0, 1, 3, 4] * 4
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda item: self.codec.decode(item[0][0], self.config(item[1])), zip(inputs, kinds)))
        for doc, (_, pixels) in zip(results, inputs):
            self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], pixels)

    def test_cz0_family_explicit_union_with_snapshot_family_binding(self):
        config = {'variant': 'cz0-summer-rb-v1'}
        for depth in (8, 32, 248):
            palette = b''.join(bytes((255, 255, 255, i)) for i in range(256)) if depth == 248 else None
            raw, pixels = fixture(0, depth=8 if depth == 248 else depth, palette=palette, header_length=64)
            if depth == 248:
                raw = raw[:12] + struct.pack('<H', 248) + raw[14:]
            doc = self.codec.decode(raw, config)
            self.assertEqual(doc.state.variant, 'cz0-summer-rb-v1')
            self.assertEqual(self.codec.encode(doc, {}, config), raw)
            self.assertEqual(decode_png_rgba(doc.frames[0].png)[2], pixels)
            target = b'\xff\xff\xff\x80' + pixels[4:] if depth == 248 else b'\7\11\13\0' + pixels[4:]
            result = self.codec.encode(doc, {'canvas': encode_rgba_png(3, 8, target)}, config)
            self.assertEqual(self.codec._parse(result, 'cz0-summer-rb-v1').rgba, target)
            self.assertEqual(result[:64], raw[:64])
            if depth == 248:
                self.assertEqual(result[:1088], raw[:1088])
            forged = replace(doc, state=replace(doc.state, variant='cz0-v1'))
            with self.assertRaises(GameAssetError):
                self.codec.encode(forged, {}, config)

    def test_cz0_family_rejects_other_magic_and_unconfirmed_depths(self):
        config = {'variant': 'cz0-summer-rb-v1'}
        for kind in (1, 3, 4):
            with self.assertRaises(GameAssetError):
                self.codec.decode(fixture(kind)[0], config)
        raw, _ = fixture(0)
        for depth in (0, 4, 24, 247, 249, 256):
            with self.assertRaises(GameAssetError):
                self.codec.decode(raw[:12] + struct.pack('<H', depth) + raw[14:], config)

    def test_tiled_views_preserve_native_size_and_unedited_pixels(self):
        for width, height in ((9001, 1), (1, 9001)):
            raw, pixels = fixture(0, width=width, height=height)
            doc = self.codec.decode(raw, self.config(0))
            self.assertEqual(len(doc.frames), 5)
            frame = doc.frames[-1]
            changed = bytearray(decode_png_rgba(frame.png)[2])
            changed[-4:] = b'\3\5\7\11'
            result = self.codec.encode(doc, {frame.frame_id: encode_rgba_png(frame.width, frame.height, bytes(changed))}, self.config(0))
            self.assertEqual(result[:28], raw[:28])
            self.assertEqual(self.codec._parse(result, 'cz0-v1').rgba, pixels[:-4] + b'\3\5\7\11')

    def test_config_unknown_depth_unknown_header_and_magic_refused(self):
        raw, _ = fixture()
        for config in ({}, {'variant': []}, {'variant': 'cz2-v1'}, {'variant': 'cz0-v1', 'auto': True}):
            with self.assertRaises(GameAssetError):
                self.codec.decode(raw, config)
        for depth in (0, 4, 24, 248, 256):
            invalid = raw[:12] + struct.pack('<H', depth) + raw[14:]
            with self.assertRaises(GameAssetError):
                self.codec.decode(invalid, self.config(0))
        for invalid in (b'', raw[:14], b'CZ2\0' + raw[4:], b'CZ0X' + raw[4:],
                        raw[:4] + struct.pack('<I', 27) + raw[8:], raw + b'X'):
            with self.assertRaises(GameAssetError):
                self.codec.decode(invalid, self.config(0))

    def test_snapshot_forgery_canonical_reparse_and_strict_types(self):
        raw, _ = fixture(1)
        doc = self.codec.decode(raw, self.config(1))
        fake_png = encode_rgba_png(3, 8, b'\0' * 96)
        bad_frame = replace(doc.frames[0], png=fake_png)
        invalid = [replace(doc, state=replace(doc.state, layout=(('canvas', False, 0, 3, 8),))),
                   replace(doc, state=replace(doc.state, raw_digest=bytearray(doc.state.raw_digest))),
                   replace(doc, frames=(replace(doc.frames[0], state={'forged': True}),)),
                   replace(doc, frames=(bad_frame,), state=replace(doc.state, frame_digests=(sha256(fake_png).digest(),))),
                   replace(doc, raw=raw[:-1] + bytes([raw[-1] ^ 1]))]
        for forged in invalid:
            with self.assertRaises(GameAssetError):
                self.codec.encode(forged, {}, self.config(1))

    def test_replacement_contract_and_dimension_refusal(self):
        raw, _ = fixture()
        doc = self.codec.decode(raw, self.config(0))
        for changes in ({'other': doc.frames[0].png}, {'canvas': b'bad'}, {'canvas': bytearray(doc.frames[0].png)},
                        {'canvas': encode_rgba_png(1, 1, b'\0' * 4)}, {False: doc.frames[0].png}):
            with self.assertRaises(GameAssetError):
                self.codec.encode(doc, changes, self.config(0))

    def test_limits_before_allocations_and_during_writer(self):
        raw, _ = fixture()
        with patch('plugins.vn_luca.cz.MAX_PIXELS', 8):
            with self.assertRaises(GameAssetError):
                self.codec.decode(raw, self.config(0))
        with patch('plugins.vn_luca.cz.MAX_BYTES', 20):
            with self.assertRaises(GameAssetError):
                self.codec._pack(b'X' * 20)
        with self.assertRaises(GameAssetError):
            self.codec._expand(token_chunk([65], 4000000000), 4000000000)

    def test_64_million_pixel_boundary_without_large_allocation(self):
        # A raw body intentionally absent: accepted geometry must stop at its
        # length check, while an over-budget canvas must stop earlier.
        for width, expected_code in ((8000, 'bounds'), (8001, 'limit')):
            raw = b'CZ0\0' + struct.pack('<IHHH', 28, width, 8000, 32) + b'\4' + b'OWNEDHDRDATA!'
            with self.assertRaises(GameAssetError) as error:
                self.codec.decode(raw, self.config(0))
            self.assertEqual(error.exception.code, expected_code)

    def test_cancellation_diagnostic_preserved_at_entry_and_mid_token_stream(self):
        class Checker:
            calls = 0
            def check(self):
                self.calls += 1
                if self.calls >= 3:
                    raise GameAssetError('cancelled', 'Owned cancellation')
        checker = Checker()
        codec = CzImageCodec(checker)
        raw, _ = fixture(1)
        with self.assertRaises(GameAssetError) as error:
            codec.decode(raw, self.config(1))
        self.assertEqual(error.exception.code, 'cancelled')
        checker.calls = 0
        with self.assertRaises(GameAssetError) as error:
            codec._expand(token_chunk([65, 257], 3), 3)
        self.assertEqual(error.exception.code, 'cancelled')

    def test_public_sdk_harness(self):
        context = PluginContext('vn_luca')
        context.register_image_codec(self.codec)
        raw, pixels = fixture(4)
        png = encode_rgba_png(3, 8, b'\1\3\5\7' + pixels[4:])
        output = exercise(context, images=[('vn_luca:cz', raw, self.config(4), {'canvas': png})])[0]
        self.assertEqual(decode_png_rgba(self.codec.decode(output, self.config(4)).frames[0].png)[2], b'\1\3\5\7' + pixels[4:])

    def test_seeded_mutation_fuzz_typed_errors_or_exact_noop(self):
        rng = random.Random(8261)
        for kind in (0, 1, 3, 4):
            raw, _ = fixture(kind)
            for _ in range(60):
                changed = bytearray(raw)
                changed[rng.randrange(len(changed))] ^= rng.randrange(1, 256)
                try:
                    doc = self.codec.decode(bytes(changed), self.config(kind))
                except GameAssetError:
                    continue
                self.assertEqual(self.codec.encode(doc, {}, self.config(kind)), bytes(changed))


if __name__ == '__main__':
    unittest.main()
