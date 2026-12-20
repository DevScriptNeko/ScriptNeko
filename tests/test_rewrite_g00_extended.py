"""Owned generated palette/region fixtures; no game assets or upstream tests."""
from dataclasses import replace
import random
import struct
import unittest
from unittest.mock import patch

from plugins.vn_reallive.image_g00_extended import (
    G00ExtendedImageCodec, TYPE1, TYPE1_FLUSH, TYPE2, TYPE2_FLUSH, TYPE2_LINKED, TYPE2_SPARSE, TYPE2_SPARSE_STRICT,
)
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError, decode_png_rgba, encode_rgba_png
from scriptneko.sdk.testing import exercise


def literal(body):
    return b''.join(bytes([(1 << len(body[at:at + 8])) - 1]) + body[at:at + 8] for at in range(0, len(body), 8))


def indexed(width=3, height=2, palette=None, indexes=None, body=None):
    palette = palette if palette is not None else [b'\x10\x20\x30\xff', b'\x40\x50\x60\x80', b'\x10\x20\x30\xff']
    indexes = indexes if indexes is not None else bytes(index % len(palette) for index in range(width * height))
    body = struct.pack('<H', len(palette)) + b''.join(palette) + indexes if body is None else body
    packed = literal(body)
    return struct.pack('<BHHII', 1, width, height, len(packed) + 8, len(body)) + packed


def part(x=0, y=0, width=2, height=1, bgra=None):
    header = bytearray(b'P' * 92)
    struct.pack_into('<HHHHH', header, 0, x, y, 37, width, height)
    return bytes(header) + (bytes((index * 13 + 11) % 256 for index in range(width * height * 4)) if bgra is None else bgra)


def regions(width=5, height=4, entries=None, body=None):
    entries = entries if entries is not None else [
        ((1, 1, 4, 3, 12, -8), [part()]),
        ((1, 1, 4, 3, -17, 29), [part(bgra=b'\x90\x80\x70\x60' * 2)]),
    ]
    if body is None:
        count = len(entries)
        directory = bytearray(struct.pack('<I', count) + bytes(count * 8))
        blocks = bytearray(b'GAPS')
        for ordinal, (_, parts) in enumerate(entries):
            block = struct.pack('<HH', 1, len(parts)) + b'H' * 112 + b''.join(parts)
            struct.pack_into('<Ii', directory, 4 + ordinal * 8, len(directory) + len(blocks), len(block))
            blocks += block + b'GAP!'
        body = bytes(directory + blocks + b'TAIL')
    packed = literal(body)
    return struct.pack('<BHHI', 2, width, height, len(entries)) + b''.join(struct.pack('<6i', *region) for region, _ in entries) + struct.pack('<II', len(packed) + 8, len(body)) + packed


def packed_tail(raw, tail):
    at = 9 + struct.unpack_from('<I', raw, 5)[0] * 24 if raw[0] == 2 else 5
    value = bytearray(raw + tail)
    struct.pack_into('<I', value, at, len(value) - at)
    return bytes(value)


def linked():
    entries = [((1, 1, 4, 3, 7, -9), [part()]), ((1, 1, 4, 3, 7, -9), [part(bgra=b'\x91' * 8)])]
    first = struct.pack('<HH', 1, 1) + b'H' * 112 + entries[0][1][0]
    orphan = struct.pack('<HH', 1, 1) + b'H' * 112 + entries[1][1][0]
    # The unindexed second block is opaque retained data, not another storage
    # target. Both signed entries reference the exact first positive block.
    body = struct.pack('<IIiIi', 2, 24, len(first), 24, -len(first)) + b'GAPS' + first + b'GAP!' + orphan + b'TAIL'
    return regions(entries=entries, body=body)


def sparse():
    entries = [((0, 0, 4, 3, 23, -17), []), ((1, 1, 4, 3, 7, -9), [part()]),
               ((1, 1, 4, 3, 7, -9), []), ((0, 0, 4, 3, -10, 12), [])]
    block = struct.pack('<HH', 1, 1) + b'H' * 112 + part()
    # Empty records can point at the index end, within retained gaps/storage,
    # or exactly at body end; none is a block to dereference or invented pixels.
    start, end = 4 + len(entries) * 8, 4 + len(entries) * 8 + 4 + len(block) + 4
    directory = struct.pack('<I', 4) + b''.join(struct.pack('<Ii', *value) for value in
        ((start, 0), (start + 4, len(block)), (start + 4, -len(block)), (end, 0)))
    return regions(entries=entries, body=directory + b'GAPS' + block + b'TAIL')


def strict_sparse(empty_at=20):
    entries = [((0, 0, 4, 3, 23, -17), []), ((1, 1, 4, 3, 7, -9), [part()])]
    block = struct.pack('<HH', 1, 1) + b'H' * 112 + entries[1][1][0]
    # 20 directory bytes, four gap bytes and a 216-byte block end on a full literal group.
    directory = struct.pack('<IIiIi', 2, empty_at, 0, 24, len(block))
    return regions(entries=entries, body=directory + b'GAPS' + block)


class ExtendedG00Tests(unittest.TestCase):
    def setUp(self):
        self.codec = G00ExtendedImageCodec()

    def read(self, raw, variant):
        return self.codec.decode(raw, {'variant': variant})

    def write(self, doc, replacements, variant):
        return self.codec.encode(doc, replacements, {'variant': variant})

    def test_palette_physical_bgra_alpha_and_exact_alias_indexes(self):
        raw = indexed()
        doc = self.read(raw, TYPE1)
        pixels = decode_png_rgba(doc.frames[0].png)[2]
        self.assertEqual(pixels, b'\x30\x20\x10\xff\x60\x50\x40\x80\x30\x20\x10\xff' * 2)
        self.assertEqual(self.write(doc, {}, TYPE1), raw)
        self.assertEqual(self.write(doc, {'palette': doc.frames[0].png}, TYPE1), raw)
        changed = b'\x60\x50\x40\x80' + pixels[4:]
        native = self.write(doc, {'palette': encode_rgba_png(3, 2, changed)}, TYPE1)
        after = self.read(native, TYPE1)
        self.assertEqual(decode_png_rgba(after.frames[0].png)[2], changed)
        self.assertEqual(after.state.native.body[:14], doc.state.native.body[:14])
        self.assertEqual(after.state.native.body[15:], doc.state.native.body[15:])
        self.assertEqual(after.state.native.body[14], 1)

    def test_palette_rejects_new_colors_resizing_bad_count_and_out_of_range_index(self):
        doc = self.read(indexed(), TYPE1)
        for png in (encode_rgba_png(3, 2, b'\1\2\3\4' * 6), encode_rgba_png(1, 1, b'\0' * 4)):
            with self.assertRaises(GameAssetError):
                self.write(doc, {'palette': png}, TYPE1)
        for body in (b'\0\0' + b'\0' * 6, struct.pack('<H', 257) + b'\0' * (257 * 4 + 6),
                     b'\1\0' + b'\0' * 4 + b'\1' * 6, b'\1\0' + b'\0' * 11):
            with self.assertRaises(GameAssetError):
                self.read(indexed(body=body), TYPE1)

    def test_region_local_frames_keep_overlap_origin_order_and_metadata(self):
        raw = regions()
        doc = self.read(raw, TYPE2)
        self.assertEqual([frame.frame_id for frame in doc.frames], ['region-0000', 'region-0001'])
        self.assertEqual([(frame.width, frame.height) for frame in doc.frames], [(2, 1), (2, 1)])
        self.assertEqual(doc.frames[0].state, (0, (1, 1, 4, 3, 12, -8), (1, 1, 2, 1), 0, 0))
        self.assertEqual(decode_png_rgba(doc.frames[1].png)[2], b'\x70\x80\x90\x60' * 2)
        original = decode_png_rgba(doc.frames[0].png)[2]
        pixels = bytes([original[0] ^ 11]) + original[1:]
        native = self.write(doc, {'region-0000': encode_rgba_png(2, 1, pixels)}, TYPE2)
        after = self.read(native, TYPE2)
        self.assertEqual(decode_png_rgba(after.frames[0].png)[2], pixels)
        self.assertEqual(after.frames[1], doc.frames[1])
        self.assertEqual(after.frames[1].state, doc.frames[1].state)
        self.assertEqual(native[:57], raw[:57])
        at = doc.state.native.planes[0].parts[0].pixels_at
        self.assertEqual(after.state.native.body[:at], doc.state.native.body[:at])
        self.assertEqual(after.state.native.body[at + 8:], doc.state.native.body[at + 8:])
        self.assertEqual(self.write(doc, {}, TYPE2), raw)
        self.assertEqual(self.write(doc, {frame.frame_id: frame.png for frame in doc.frames}, TYPE2), raw)

    def test_sparse_region_holes_are_unpaintable_and_parts_stay_at_native_offsets(self):
        raw = regions(entries=[((0, 0, 4, 3, 9, 7), [part(1, 1, 1, 1), part(3, 2, 1, 1)])])
        doc = self.read(raw, TYPE2)
        self.assertEqual(doc.frames[0].state[2], (1, 1, 3, 2))
        pixels = bytearray(decode_png_rgba(doc.frames[0].png)[2])
        pixels[0] ^= 37
        changed = self.write(doc, {'region-0000': encode_rgba_png(3, 2, bytes(pixels))}, TYPE2)
        self.assertEqual(decode_png_rgba(self.read(changed, TYPE2).frames[0].png)[2], bytes(pixels))
        pixels[4] = 7
        with self.assertRaises(GameAssetError) as error:
            self.write(doc, {'region-0000': encode_rgba_png(3, 2, bytes(pixels))}, TYPE2)
        self.assertEqual(error.exception.code, 'geometry')

    def test_empty_region_has_no_invented_frame_and_retains_ordinal(self):
        raw = regions(entries=[((0, 0, 4, 3, 9, 7), []), ((1, 1, 4, 3, 9, 7), [part()])])
        doc = self.read(raw, TYPE2)
        self.assertEqual([frame.frame_id for frame in doc.frames], ['region-0001'])
        self.assertEqual(self.write(doc, {}, TYPE2), raw)
        with self.assertRaises(GameAssetError):
            self.read(regions(entries=[((0, 0, 4, 3, 9, 7), [])]), TYPE2)

    def test_tiled_views_preserve_identity_and_only_selected_tile_changes(self):
        raw = indexed()
        with patch('plugins.vn_reallive.image_g00_extended.MAX_FRAME_PIXELS', 3), patch('plugins.vn_reallive.image_g00_extended.TILE', 1):
            doc = self.read(raw, TYPE1)
            self.assertEqual(len(doc.frames), 6)
            self.assertEqual(doc.frames[4].frame_id, 'palette-tile-001-001')
            source = decode_png_rgba(doc.frames[0].png)[2]
            target = encode_rgba_png(1, 1, b'\x60\x50\x40\x80')
            self.assertNotEqual(decode_png_rgba(target)[2], source)
            after = self.read(self.write(doc, {doc.frames[0].frame_id: target}, TYPE1), TYPE1)
            self.assertEqual(decode_png_rgba(after.frames[0].png)[2], decode_png_rgba(target)[2])
            self.assertEqual(after.frames[1:], doc.frames[1:])

    def test_native_long_axis_is_tiled_without_relaxing_sdk_frame_limits(self):
        raw = indexed(1, 8193)
        doc = self.read(raw, TYPE1)
        self.assertEqual(len(doc.frames), 5)
        self.assertEqual([(frame.width, frame.height) for frame in doc.frames], [(1, 2048)] * 4 + [(1, 1)])
        self.assertEqual(sum(frame.width * frame.height for frame in doc.frames), 8193)
        self.assertEqual(self.write(doc, {}, TYPE1), raw)
        self.assertEqual(self.write(doc, {frame.frame_id: frame.png for frame in doc.frames}, TYPE1), raw)
        target = bytearray(decode_png_rgba(doc.frames[0].png)[2])
        target[:4] = doc.state.native.palette[1]
        output = self.write(doc, {doc.frames[0].frame_id: encode_rgba_png(1, 2048, bytes(target))}, TYPE1)
        self.assertEqual(struct.unpack_from('<HH', output, 1), (1, 8193))
        self.assertEqual(decode_png_rgba(self.read(output, TYPE1).frames[0].png)[2], bytes(target))
        cropped = self.read(regions(width=5, height=10000, entries=[((1, 9999, 4, 9999, 0, 0), [part()])]), TYPE2)
        self.assertEqual((cropped.frames[0].width, cropped.frames[0].height), (2, 1))
        self.assertEqual(cropped.frames[0].state[2], (1, 9999, 2, 1))
        for width, height in ((32768, 1), (1, 32768), (32767, 32767)):
            with self.assertRaises(GameAssetError):
                self.read(struct.pack('<BHHII', 1, width, height, 8, 1), TYPE1)

    def test_negative_alias_physical_overlap_unknown_blocks_and_clipping_are_refused(self):
        native = self.codec._parse(regions(), TYPE2)
        first_offset, first_length = struct.unpack_from('<Ii', native.body, 4)
        for field, value in ((8, -first_length), (12, first_offset), (16, 0), (0, 1)):
            body = bytearray(native.body)
            struct.pack_into('<i', body, field, value)
            with self.subTest(field=field), self.assertRaises(GameAssetError):
                self.read(regions(body=bytes(body)), TYPE2)
        body = bytearray(native.body)
        struct.pack_into('<H', body, first_offset, 2)
        with self.assertRaises(GameAssetError):
            self.read(regions(body=bytes(body)), TYPE2)
        cases = [regions(entries=[((-1, 0, 4, 3, 0, 0), [part()])]),
                 regions(entries=[((0, 0, 5, 3, 0, 0), [part()])]),
                 regions(entries=[((0, 0, 4, 3, 0, 0), [part(4, 3, 2, 1)])]),
                 regions(entries=[((0, 0, 4, 3, 0, 0), [part(), part()])])]
        for raw in cases:
            with self.assertRaises(GameAssetError):
                self.read(raw, TYPE2)

    def test_canonical_snapshot_checks_all_private_and_public_derived_fields(self):
        doc = self.read(regions(), TYPE2)
        private = doc.state
        invalid = [replace(doc, state=replace(private, variant=TYPE1)),
            replace(doc, state=replace(private, native=replace(private.native, descriptor=True))),
            replace(doc, state=replace(private, native=replace(private.native, body=private.native.body + b'X'))),
            replace(doc, frames=(replace(doc.frames[0], state=(True,) + doc.frames[0].state[1:]),) + doc.frames[1:]),
            replace(doc, frames=(replace(doc.frames[0], png=encode_rgba_png(2, 1, b'\0' * 8)),) + doc.frames[1:]),
            replace(doc, frames=doc.frames[::-1])]
        for altered in invalid:
            with self.subTest(altered=type(altered.state).__name__), self.assertRaises(GameAssetError) as error:
                self.write(altered, {}, TYPE2)
            self.assertEqual(error.exception.code, 'snapshot')
        for config in ({}, {'variant': []}, {'variant': TYPE1, 'extra': 0}, {'variant': TYPE1}):
            with self.assertRaises(GameAssetError):
                self.codec.encode(doc, {}, config)

    def test_public_sdk_harness_for_palette_and_regions(self):
        context = PluginContext('vn_reallive')
        context.register_image_codec(self.codec)
        for raw, variant in ((indexed(), TYPE1), (regions(), TYPE2)):
            doc = self.read(raw, variant)
            frame = doc.frames[0]
            target = doc.state.native.palette[1] + decode_png_rgba(frame.png)[2][4:] if variant == TYPE1 else b'\5\6\7\10' + decode_png_rgba(frame.png)[2][4:]
            output = exercise(context, images=[(self.codec.codec_id, raw, {'variant': variant},
                {frame.frame_id: encode_rgba_png(frame.width, frame.height, target)})])[0]
            self.assertNotEqual(output, raw)

    def test_explicit_flush_empty_flag_has_primary_eight_token_framing(self):
        body = self.codec._parse(regions(), TYPE2).body
        aligned = body + b'Z' * ((-len(body)) % 8)
        raw = packed_tail(regions(body=aligned), b'\0')
        with self.assertRaises(GameAssetError):
            self.read(raw, TYPE2)
        doc = self.read(raw, TYPE2_FLUSH)
        self.assertEqual(doc.state.native.encoded_tail, b'\0')
        self.assertEqual(self.write(doc, {}, TYPE2_FLUSH), raw)
        self.assertEqual(self.write(doc, {frame.frame_id: frame.png for frame in doc.frames}, TYPE2_FLUSH), raw)
        pixels = b'\1\2\3\4' + decode_png_rgba(doc.frames[0].png)[2][4:]
        changed = self.write(doc, {doc.frames[0].frame_id: encode_rgba_png(2, 1, pixels)}, TYPE2_FLUSH)
        after = self.read(changed, TYPE2_FLUSH)
        self.assertEqual(after.state.native.encoded_tail, b'\0')
        self.assertEqual(decode_png_rgba(after.frames[0].png)[2], pixels)
        self.assertEqual(after.state.native.body[-len(aligned) + len(body):], aligned[len(body):])
        # A partial final literal group has no extra empty control byte.
        partial = self.read(regions(body=aligned + b'Q'), TYPE2_FLUSH)
        changed_partial = self.write(partial, {partial.frames[0].frame_id: encode_rgba_png(2, 1, pixels)}, TYPE2_FLUSH)
        self.assertEqual(self.read(changed_partial, TYPE2_FLUSH).state.native.encoded_tail, b'')
        for malformed in (packed_tail(regions(body=aligned), b'\1'),
                          packed_tail(regions(body=aligned), b'\0\0'),
                          packed_tail(regions(body=aligned + b'Q'), b'\0')):
            with self.assertRaises(GameAssetError):
                self.read(malformed, TYPE2_FLUSH)
        with self.assertRaises(GameAssetError):
            self.write(replace(doc, state=replace(doc.state, native=replace(doc.state.native, encoded_tail=b''))), {}, TYPE2_FLUSH)

    def test_indexed_flush_is_explicit_and_preserves_palette_indexes_and_native_prefix(self):
        palette = [b'\x10\x20\x30\xff', b'\x40\x50\x60\x80']
        raw = packed_tail(indexed(palette=palette), b'\0')
        with self.assertRaises(GameAssetError):
            self.read(raw, TYPE1)
        doc = self.read(raw, TYPE1_FLUSH)
        self.assertEqual(doc.frames[0].frame_id, 'palette')
        self.assertEqual(doc.state.native.encoded_tail, b'\0')
        self.assertEqual(self.write(doc, {}, TYPE1_FLUSH), raw)
        self.assertEqual(self.write(doc, {'palette': doc.frames[0].png}, TYPE1_FLUSH), raw)
        original = decode_png_rgba(doc.frames[0].png)[2]
        pixels = doc.state.native.palette[1] + original[4:]
        target = encode_rgba_png(3, 2, pixels)
        changed = self.write(doc, {'palette': target}, TYPE1_FLUSH)
        after = self.read(changed, TYPE1_FLUSH)
        self.assertEqual(changed[:5], raw[:5])
        self.assertEqual(after.state.native.body[:10], doc.state.native.body[:10])
        self.assertEqual(after.state.native.body[11:], doc.state.native.body[11:])
        self.assertEqual(after.state.native.encoded_tail, b'\0')
        self.assertEqual(decode_png_rgba(after.frames[0].png)[2], pixels)
        context = PluginContext('vn_reallive')
        context.register_image_codec(self.codec)
        self.assertEqual(exercise(context, images=[(self.codec.codec_id, raw, {'variant': TYPE1_FLUSH}, {'palette': target})])[0], changed)

    def test_indexed_flush_rejects_other_tails_and_partial_group_zero(self):
        full = indexed(palette=[b'\0' * 4, b'\xff' * 4])
        partial = indexed(1, 1, palette=[b'\0' * 4, b'\xff' * 4])
        for raw in (packed_tail(full, b'\1'), packed_tail(full, b'\0\0'), packed_tail(partial, b'\0'), regions()):
            with self.assertRaises(GameAssetError):
                self.read(raw, TYPE1_FLUSH)
        doc = self.read(partial, TYPE1_FLUSH)
        changed = self.write(doc, {'palette': encode_rgba_png(1, 1, b'\xff' * 4)}, TYPE1_FLUSH)
        self.assertEqual(self.read(changed, TYPE1_FLUSH).state.native.encoded_tail, b'')
        self.assertEqual(self.read(changed, TYPE1_FLUSH).state.native.body[:10], doc.state.native.body[:10])

    def test_indexed_flush_snapshot_binds_variant_tail_palette_and_frames(self):
        doc = self.read(packed_tail(indexed(palette=[b'\0' * 4, b'\xff' * 4]), b'\0'), TYPE1_FLUSH)
        for native in (replace(doc.state.native, encoded_tail=b''), replace(doc.state.native, variant=TYPE1),
                       replace(doc.state.native, palette=doc.state.native.palette[::-1])):
            with self.assertRaises(GameAssetError) as error:
                self.write(replace(doc, state=replace(doc.state, native=native)), {}, TYPE1_FLUSH)
            self.assertEqual(error.exception.code, 'snapshot')
        with self.assertRaises(GameAssetError) as error:
            self.write(replace(doc, frames=(replace(doc.frames[0], frame_id='region-0000'),)), {}, TYPE1_FLUSH)
        self.assertEqual(error.exception.code, 'snapshot')

    def test_linked_aliases_are_separate_frames_with_consistent_shared_storage(self):
        raw = linked()
        for variant in (TYPE2, TYPE2_FLUSH):
            with self.assertRaises(GameAssetError):
                self.read(raw, variant)
        doc = self.read(raw, TYPE2_LINKED)
        self.assertEqual([frame.frame_id for frame in doc.frames], ['region-0000', 'region-0001-alias-0000'])
        self.assertEqual(doc.state.native.planes[1].alias_of, 0)
        self.assertEqual(decode_png_rgba(doc.frames[0].png), decode_png_rgba(doc.frames[1].png))
        self.assertEqual(self.write(doc, {}, TYPE2_LINKED), raw)
        self.assertEqual(self.write(doc, {f.frame_id: f.png for f in doc.frames}, TYPE2_LINKED), raw)
        pixels = b'\2\4\6\10' + decode_png_rgba(doc.frames[0].png)[2][4:]
        png = encode_rgba_png(2, 1, pixels)
        for changes in ({doc.frames[0].frame_id: png}, {doc.frames[1].frame_id: png},
                        {doc.frames[0].frame_id: png, doc.frames[1].frame_id: doc.frames[1].png}):
            with self.assertRaises(GameAssetError) as error:
                self.write(doc, changes, TYPE2_LINKED)
            self.assertEqual(error.exception.code, 'alias')
        changes = {frame.frame_id: png for frame in doc.frames}
        output = self.write(doc, changes, TYPE2_LINKED)
        after = self.read(output, TYPE2_LINKED)
        self.assertTrue(all(decode_png_rgba(frame.png)[2] == pixels for frame in after.frames))
        self.assertEqual(after.state.native.body[:232], doc.state.native.body[:232])
        self.assertEqual(after.state.native.body[240:], doc.state.native.body[240:])
        self.assertEqual(output[:57], raw[:57])
        context = PluginContext('vn_reallive')
        context.register_image_codec(self.codec)
        self.assertEqual(exercise(context, images=[(self.codec.codec_id, raw, {'variant': TYPE2_LINKED}, changes)])[0], output)

    def test_linked_alias_metadata_and_snapshot_binding_are_exact(self):
        raw = linked()
        doc = self.read(raw, TYPE2_LINKED)
        body = doc.state.native.body
        for offset, length in ((25, -216), (24, -215), (24, 0), (24, 216)):
            malformed = bytearray(body)
            struct.pack_into('<Ii', malformed, 12, offset, length)
            with self.assertRaises(GameAssetError):
                self.read(regions(entries=[((1, 1, 4, 3, 7, -9), []), ((1, 1, 4, 3, 7, -9), [])], body=bytes(malformed)), TYPE2_LINKED)
        malformed = bytearray(raw)
        struct.pack_into('<i', malformed, 9 + 24 + 16, 8)
        with self.assertRaises(GameAssetError):
            self.read(bytes(malformed), TYPE2_LINKED)
        planes = doc.state.native.planes
        forged = replace(doc, state=replace(doc.state, native=replace(doc.state.native,
            planes=(planes[0], replace(planes[1], alias_of=-1)))))
        with self.assertRaises(GameAssetError) as error:
            self.write(forged, {}, TYPE2_LINKED)
        self.assertEqual(error.exception.code, 'snapshot')

    def test_linked_tiled_aliases_keep_shared_pixels_and_ids(self):
        raw = linked()
        with patch('plugins.vn_reallive.image_g00_extended.MAX_FRAME_PIXELS', 1), patch('plugins.vn_reallive.image_g00_extended.TILE', 1):
            doc = self.read(raw, TYPE2_LINKED)
            self.assertEqual(len(doc.frames), 4)
            self.assertEqual(doc.frames[2].frame_id, 'region-0001-alias-0000-tile-000-000')
            target = encode_rgba_png(1, 1, b'\1\2\3\4')
            changes = {doc.frames[index].frame_id: target for index in (0, 2)}
            after = self.read(self.write(doc, changes, TYPE2_LINKED), TYPE2_LINKED)
            self.assertEqual(decode_png_rgba(after.frames[0].png), decode_png_rgba(target))
            self.assertEqual(decode_png_rgba(after.frames[2].png), decode_png_rgba(target))
            self.assertEqual(after.frames[1], doc.frames[1])
            self.assertEqual(after.frames[3], doc.frames[3])

    def test_sparse_zero_records_keep_metadata_and_ordinals_without_invented_pixels(self):
        raw = sparse()
        for variant in (TYPE2, TYPE2_FLUSH, TYPE2_LINKED):
            with self.assertRaises(GameAssetError):
                self.read(raw, variant)
        doc = self.read(raw, TYPE2_SPARSE)
        self.assertEqual([frame.frame_id for frame in doc.frames], ['region-0001', 'region-0002-alias-0001'])
        self.assertEqual([plane.ordinal for plane in doc.state.native.planes], [0, 1, 2, 3])
        self.assertEqual(doc.state.native.planes[0].parts, ())
        self.assertEqual(doc.state.native.planes[3].rgba, b'')
        self.assertEqual(self.write(doc, {}, TYPE2_SPARSE), raw)
        self.assertEqual(self.write(doc, {frame.frame_id: frame.png for frame in doc.frames}, TYPE2_SPARSE), raw)
        pixels = b'\2\4\6\10' + decode_png_rgba(doc.frames[0].png)[2][4:]
        png = encode_rgba_png(2, 1, pixels)
        changed = self.write(doc, {frame.frame_id: png for frame in doc.frames}, TYPE2_SPARSE)
        after = self.read(changed, TYPE2_SPARSE)
        self.assertEqual(changed[:doc.state.native.descriptor], raw[:doc.state.native.descriptor])
        at = doc.state.native.planes[1].parts[0].pixels_at
        self.assertEqual(after.state.native.body[:at], doc.state.native.body[:at])
        self.assertEqual(after.state.native.body[at + 8:], doc.state.native.body[at + 8:])
        self.assertTrue(all(decode_png_rgba(frame.png)[2] == pixels for frame in after.frames))
        with self.assertRaises(GameAssetError) as error:
            self.write(doc, {doc.frames[0].frame_id: png}, TYPE2_SPARSE)
        self.assertEqual(error.exception.code, 'alias')

    def test_strict_sparse_preserves_empty_region_and_writes_no_extra_flag(self):
        raw = strict_sparse()
        doc = self.read(raw, TYPE2_SPARSE_STRICT)
        self.assertEqual(len(doc.state.native.body), 240)
        self.assertEqual([frame.frame_id for frame in doc.frames], ['region-0001'])
        self.assertEqual(doc.state.native.planes[0].parts, ())
        frame = doc.frames[0]
        self.assertEqual(self.write(doc, {}, TYPE2_SPARSE_STRICT), raw)
        self.assertEqual(self.write(doc, {frame.frame_id: frame.png}, TYPE2_SPARSE_STRICT), raw)
        pixels = b'\1\2\3\4' * 2
        changed = self.write(doc, {frame.frame_id: encode_rgba_png(2, 1, pixels)}, TYPE2_SPARSE_STRICT)
        after = self.read(changed, TYPE2_SPARSE_STRICT)
        self.assertEqual(after.state.native.body[:-8], doc.state.native.body[:-8])
        self.assertEqual(decode_png_rgba(after.frames[0].png)[2], pixels)
        self.assertEqual(self.read(changed, TYPE2_SPARSE).state.native.encoded_tail, b'')

    def test_strict_sparse_rejects_flush_flag_aliases_and_invalid_empty_offsets(self):
        flushed = packed_tail(strict_sparse(), b'\0')
        self.assertEqual(self.read(flushed, TYPE2_SPARSE).state.native.encoded_tail, b'\0')
        for raw in (flushed, linked(), sparse(), strict_sparse(19), strict_sparse(241)):
            with self.assertRaises(GameAssetError):
                self.read(raw, TYPE2_SPARSE_STRICT)

    def test_sparse_empty_offsets_and_nonempty_storage_bounds_remain_strict(self):
        raw = sparse()
        native = self.codec._parse(raw, TYPE2_SPARSE)
        index_end = 4 + len(native.planes) * 8
        for offset in (0, index_end - 1, len(native.body) + 1, 0xffffffff):
            body = bytearray(native.body)
            struct.pack_into('<I', body, 4, offset)
            with self.subTest(offset=offset), self.assertRaises(GameAssetError) as error:
                self.read(regions(entries=[(plane.region, []) for plane in native.planes], body=bytes(body)), TYPE2_SPARSE)
            self.assertEqual(error.exception.code, 'bounds')
        for offset, length in ((index_end - 1, 216), (len(native.body) - 115, 116),
                               (index_end + 5, 216), (index_end + 4, 216)):
            body = bytearray(native.body)
            struct.pack_into('<Ii', body, 4 + 3 * 8, offset, length)
            with self.subTest(offset=offset, length=length), self.assertRaises(GameAssetError):
                self.read(regions(entries=[(plane.region, []) for plane in native.planes], body=bytes(body)), TYPE2_SPARSE)
        body = struct.pack('<IIi', 1, 12, 0)
        with self.assertRaises(GameAssetError) as error:
            self.read(regions(entries=[((0, 0, 4, 3, 0, 0), [])], body=body), TYPE2_SPARSE)
        self.assertEqual(error.exception.code, 'empty')

    def test_sparse_snapshot_cannot_retarget_empty_directory_or_region(self):
        doc = self.read(sparse(), TYPE2_SPARSE)
        native = doc.state.native
        altered_body = bytearray(native.body)
        struct.pack_into('<I', altered_body, 4, len(native.body))
        for forged_native in (replace(native, body=bytes(altered_body)),
                replace(native, planes=(replace(native.planes[0], region=(0, 0, 4, 3, 0, 0)),) + native.planes[1:]),
                replace(native, planes=(replace(native.planes[0], alias_of=1),) + native.planes[1:])):
            with self.assertRaises(GameAssetError) as error:
                self.write(replace(doc, state=replace(doc.state, native=forged_native)), {}, TYPE2_SPARSE)
            self.assertEqual(error.exception.code, 'snapshot')

    def test_budgets_and_truncations_are_checked_before_large_allocations(self):
        for raw in (b'', indexed()[:12], indexed()[:-1], indexed() + b'X',
                    struct.pack('<BHHII', 1, 8192, 8192, 8, 128 * 1024**2 + 1),
                    struct.pack('<BHHI', 2, 5, 4, 4097) + b'\0' * 8):
            with self.assertRaises(GameAssetError):
                self.read(raw, TYPE2 if raw[:1] == b'\2' else TYPE1)
        with patch('plugins.vn_reallive.image_g00_extended.MAX_TOTAL_PIXELS', 3):
            with self.assertRaises(GameAssetError):
                self.read(regions(), TYPE2)
        with patch('plugins.vn_reallive.image_g00_extended.MAX_FRAMES', 1):
            with self.assertRaises(GameAssetError):
                self.read(regions(), TYPE2)

    def test_cancellation_preserves_public_sdk_codes(self):
        codec = G00ExtendedImageCodec(Cancellation(lambda: True))
        with self.assertRaises(PluginError) as error:
            codec.decode(indexed(), {'variant': TYPE1})
        self.assertEqual(error.exception.code, 'cancelled')

    def test_callbacks_cannot_retarget_raw_or_replacement_mapping_after_validation(self):
        raw = indexed()
        doc = self.read(raw, TYPE1)
        target = encode_rgba_png(3, 2, doc.state.native.palette[1] + decode_png_rgba(doc.frames[0].png)[2][4:])
        expected = self.write(doc, {'palette': target}, TYPE1)
        class Counter:
            calls = 0
            def check(self):
                self.calls += 1
        count = Counter()
        G00ExtendedImageCodec(count).encode(doc, {}, {'variant': TYPE1})
        noop_checks = count.calls
        count = Counter()
        G00ExtendedImageCodec(count).encode(doc, {'palette': target}, {'variant': TYPE1})
        changed_checks = count.calls
        class Retarget:
            calls = 0
            def __init__(self, document, when, mapping=None):
                self.document, self.when, self.mapping = document, when, mapping
            def check(self):
                self.calls += 1
                if self.calls == self.when:
                    object.__setattr__(self.document, 'raw', b'X' * len(raw))
                    if self.mapping is not None:
                        self.mapping['palette'] = b'broken'
        altered = self.read(raw, TYPE1)
        with self.assertRaises(GameAssetError) as error:
            G00ExtendedImageCodec(Retarget(altered, noop_checks)).encode(altered, {}, {'variant': TYPE1})
        self.assertEqual(error.exception.code, 'snapshot')
        altered, replacements = self.read(raw, TYPE1), {'palette': target}
        result = G00ExtendedImageCodec(Retarget(altered, changed_checks - 1, replacements)).encode(altered, replacements, {'variant': TYPE1})
        self.assertEqual(result, expected)
        self.assertEqual(self.read(result, TYPE1).state.native.width, 3)
        class Cancel:
            def check(self):
                raise GameAssetError('cancelled', 'Owned checker')
        codec = G00ExtendedImageCodec(Cancel())
        with self.assertRaises(GameAssetError) as error:
            codec.decode(regions(), {'variant': TYPE2})
        self.assertEqual(error.exception.code, 'cancelled')

    def test_deterministic_bounded_mutation_fuzz(self):
        randomizer = random.Random(1729)
        for raw, variant in ((indexed(), TYPE1), (regions(), TYPE2)):
            for _ in range(90):
                value = bytearray(raw)
                value[randomizer.randrange(len(value))] ^= randomizer.randrange(1, 256)
                try:
                    doc = self.read(bytes(value), variant)
                except GameAssetError:
                    continue
                self.assertEqual(self.write(doc, {}, variant), bytes(value))


if __name__ == '__main__':
    unittest.main()
