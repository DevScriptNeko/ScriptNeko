# SPDX-License-Identifier: GPL-3.0-only
"""Portable owned legacy DDS strict BC3 image and ordinary host regression tests."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO, FileIO
import json
from pathlib import Path
import struct
import tempfile
import unittest

from plugins.vn_mages_container.dds_bc3 import DdsBC3PaletteCodec, CID, VARIANT
from plugins.vn_mages_container.dds_bc3_recompress import DdsBC3RecompressCodec
from plugins.vn_mages_container.archive import MpkArchiveCodec, VARIANT as MPK
from scriptneko.sdk import (GameAssetError, GameProfile, GameSource, GameAssetRule, CodecRef,
    NativePackageContext, decode_png_rgba, encode_rgba_png)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import _matches_recompressed_bc3, create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode

CONFIG = {'variant': VARIANT}
OWNED_COVERAGE = {'actual_FileIO_ordinary_MPK_host_and_delta': False}


def mpk(entries):
    # Owned current MPK2 descriptor: uint32 count and 2048-aligned raw extents.
    output = bytearray(64 + 256 * len(entries))
    struct.pack_into('<4sHHI', output, 0, b'MPK\0', 0, 2, len(entries))
    output[12:64] = b'Owned MPK opaque header'.ljust(52, b'O')
    for ordinal, (identity, name, payload) in enumerate(entries):
        output.extend(b'P' * ((-len(output)) % 2048))
        offset = len(output)
        output.extend(payload)
        record = 64 + ordinal * 256
        struct.pack_into('<IIQQQ', output, record, 0, identity, offset, len(payload), len(payload))
        field = name.encode('ascii') + b'\0'
        assert 1 < len(field) <= 224
        output[record + 32:record + 256] = field.ljust(224, b'\xa5')
    return bytes(output) + b'Owned opaque archive trailer'


def mpk_members(raw):
    count = struct.unpack_from('<I', raw, 8)[0]
    assert 0 < count <= 16
    result = []
    for ordinal in range(count):
        record = 64 + ordinal * 256
        flag, identity, offset, size, original = struct.unpack_from('<IIQQQ', raw, record)
        assert flag == 0 and original == size and offset % 2048 == 0 and size <= len(raw) - offset
        name = raw[record + 32:record + 256].split(b'\0', 1)[0].decode('ascii')
        result.append((identity, name, offset, size, raw[offset:offset + size]))
    return result


def block():
    return b'\xff\0' + b'\0' * 6 + struct.pack('<HHI', 0xF800, 0x07E0, 0)


def fixture(width=4, height=4):
    body = block() * (((width + 3) // 4) * ((height + 3) // 4))
    words = [0] * 31
    words[0:7] = [124, 0x81007, height, width, len(body), 0, 0]
    words[18:21] = [32, 4, int.from_bytes(b'DXT5', 'little')]
    words[26] = 0x1000
    return b'DDS ' + struct.pack('<31I', *words) + body


def edit(frame):
    width, height, rgba = decode_png_rgba(frame.png)
    pixels = b'\0\xff\0\xff' + rgba[4:]
    return encode_rgba_png(width, height, pixels), pixels


class DdsBC3Tests(unittest.TestCase):
    def test_noop_equal_and_semantic_equal_preserve_complete_native(self):
        codec, raw = DdsBC3PaletteCodec(), fixture(5, 7)
        document = codec.decode(raw, CONFIG)
        self.assertEqual(codec.encode(document, {}, CONFIG), raw)
        frame = document.frames[0]
        self.assertEqual(codec.encode(document, {frame.frame_id: frame.png}, CONFIG), raw)
        width, height, rgba = decode_png_rgba(frame.png)
        self.assertEqual(codec.encode(document, {frame.frame_id: encode_rgba_png(width, height, rgba)}, CONFIG), raw)

    def test_positive_exact_palette_edit_reparse_and_header_preservation(self):
        codec, raw = DdsBC3PaletteCodec(), fixture(5, 7)
        document = codec.decode(raw, CONFIG)
        target, expected = edit(document.frames[0])
        changed = codec.encode(document, {document.frames[0].frame_id: target}, CONFIG)
        self.assertEqual(changed[:128], raw[:128])
        self.assertNotEqual(changed, raw)
        self.assertEqual(changed[144:], raw[144:])
        fresh = codec.decode(changed, CONFIG)
        self.assertEqual(decode_png_rgba(fresh.frames[0].png)[2], expected)

    def test_recompression_and_host_guard_keep_unchanged_blocks_exact(self):
        codec, raw = DdsBC3RecompressCodec(), fixture(8, 4)
        config = {'variant': codec.variant}
        document = codec.decode(raw, config)
        frame, = document.frames
        width, height, original = decode_png_rgba(frame.png)
        target = bytearray(original)
        for row in range(4):
            target[row*32:row*32+16] = bytes((230, 203, 162, 128)) * 4
        target = bytes(target)
        replacement = encode_rgba_png(width, height, target)
        with self.assertRaises(GameAssetError) as cm:
            old = DdsBC3PaletteCodec()
            old.encode(old.decode(raw, CONFIG), {frame.frame_id: replacement}, CONFIG)
        self.assertEqual(cm.exception.code, 'representability')

        changed = codec.encode(document, {frame.frame_id: replacement}, config)
        self.assertEqual(changed[:128], raw[:128])
        self.assertEqual(changed[144:], raw[144:])
        actual = decode_png_rgba(codec.decode(changed, config).frames[0].png)[2]
        self.assertNotEqual(actual, target)
        self.assertTrue(_matches_recompressed_bc3(original, target, actual, width, height, None))
        self.assertFalse(_matches_recompressed_bc3(original, target, original, width, height, None))
        collateral = bytearray(actual)
        collateral[16] ^= 1
        self.assertFalse(_matches_recompressed_bc3(original, target, bytes(collateral), width, height, None))

    def test_tiles_are_native_views_and_only_selected_native_block_changes(self):
        codec, raw = DdsBC3PaletteCodec(), fixture(2052, 1)
        document = codec.decode(raw, CONFIG)
        self.assertEqual([(f.frame_id, f.width, f.height) for f in document.frames], [('base-x0000-y0000', 2048, 1), ('base-x2048-y0000', 4, 1)])
        target, expected = edit(document.frames[1])
        changed = codec.encode(document, {document.frames[1].frame_id: target}, CONFIG)
        self.assertEqual(changed[:128 + 512 * 16], raw[:128 + 512 * 16])
        fresh = codec.decode(changed, CONFIG)
        self.assertEqual(fresh.frames[0].png, document.frames[0].png)
        self.assertEqual(decode_png_rgba(fresh.frames[1].png)[2], expected)

    def test_nonrepresentable_and_wrong_geometry_refuse(self):
        codec = DdsBC3PaletteCodec()
        document = codec.decode(fixture(), CONFIG)
        frame = document.frames[0]
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, {frame.frame_id: encode_rgba_png(4, 4, b'\x01\x02\x03\xff' * 16)}, CONFIG)
        self.assertEqual(raised.exception.code, 'representability')
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, {frame.frame_id: encode_rgba_png(1, 1, b'\xff\0\0\xff')}, CONFIG)
        self.assertEqual(raised.exception.code, 'geometry')

    def test_unknown_frame_and_foreign_codec_refuse(self):
        codec = DdsBC3PaletteCodec()
        document = codec.decode(fixture(), CONFIG)
        with self.assertRaises(GameAssetError):
            codec.encode(document, {'foreign': document.frames[0].png}, CONFIG)
        object.__setattr__(document, 'codec_id', 'owned:foreign')
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, {}, CONFIG)
        self.assertEqual(raised.exception.code, 'snapshot')

    def test_missing_or_forged_snapshot_slots_are_normalized(self):
        codec = DdsBC3PaletteCodec()
        for field in ('header', 'width', 'views'):
            document = codec.decode(fixture(), CONFIG)
            object.__delattr__(document.state, field)
            with self.assertRaises(GameAssetError) as raised:
                codec.encode(document, {}, CONFIG)
            self.assertEqual(raised.exception.code, 'snapshot')
        document = codec.decode(fixture(), CONFIG)
        object.__delattr__(document.frames[0].state, 'x')
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, {}, CONFIG)
        self.assertEqual(raised.exception.code, 'snapshot')

    def test_frame_png_geometry_and_private_state_forgeries_refuse(self):
        codec = DdsBC3PaletteCodec()
        for mutation in ('png', 'geometry', 'view', 'api'):
            document = codec.decode(fixture(), CONFIG)
            if mutation == 'png':
                object.__setattr__(document.frames[0], 'png', encode_rgba_png(4, 4, b'\0\0\0\xff' * 16))
            elif mutation == 'geometry':
                object.__setattr__(document.frames[0], 'width', 1)
            elif mutation == 'view':
                object.__setattr__(document.frames[0].state, 'x', 1)
            else:
                object.__setattr__(document, 'api_version', True)
            with self.assertRaises(GameAssetError):
                codec.encode(document, {}, CONFIG)

    def test_config_callback_cannot_redirect_original_native(self):
        codec, raw = DdsBC3PaletteCodec(), fixture()
        document = codec.decode(raw, CONFIG)
        foreign = bytearray(raw)
        foreign[-1] = 255
        class Mutate(Mapping):
            def __len__(self):
                return 1
            def __iter__(self):
                return iter(('variant',))
            def __getitem__(self, _key):
                object.__setattr__(document, 'raw', bytes(foreign))
                return VARIANT
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, {}, Mutate())
        self.assertEqual(raised.exception.code, 'snapshot')

    def test_target_callback_cannot_redirect_native_view(self):
        codec, raw = DdsBC3PaletteCodec(), fixture(2052, 1)
        document = codec.decode(raw, CONFIG)
        target, expected = edit(document.frames[1])
        key = document.frames[1].frame_id
        class Mutate(Mapping):
            def __len__(self):
                return 1
            def __iter__(self):
                return iter((key,))
            def __getitem__(self, _key):
                object.__setattr__(document.frames[1].state, 'x', 0)
                return target
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, Mutate(), CONFIG)
        self.assertEqual(raised.exception.code, 'snapshot')

    def test_malformed_mapping_lengths_items_and_duplicates_refuse(self):
        codec = DdsBC3PaletteCodec()
        document = codec.decode(fixture(), CONFIG)
        frame = document.frames[0]
        class Bad(Mapping):
            def __len__(self):
                raise OverflowError('Owned malformed length')
            def __iter__(self):
                return iter(())
            def __getitem__(self, _key):
                raise KeyError
        with self.assertRaises(GameAssetError):
            codec.encode(document, Bad(), CONFIG)
        class Duplicate(dict):
            def items(self):
                return iter(((frame.frame_id, frame.png), (frame.frame_id, frame.png)))
        with self.assertRaises(GameAssetError):
            codec.encode(document, Duplicate({frame.frame_id: frame.png}), CONFIG)

    def test_mapping_key_work_is_bounded_before_hashing(self):
        codec = DdsBC3PaletteCodec()
        document = codec.decode(fixture(), CONFIG)
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, {'x' * 129: document.frames[0].png}, CONFIG)
        self.assertEqual(raised.exception.code, 'mapping')
        with self.assertRaises(GameAssetError) as raised:
            codec.decode(fixture(), {'x' * 129: VARIANT})
        self.assertEqual(raised.exception.code, 'config')

    def test_no_dx10_dxt1_mips_cube_volume_reserved_or_trailer_fallback(self):
        codec = DdsBC3PaletteCodec()
        raw = fixture()
        for word, value in ((0, 123), (1, 0x8100F), (5, 1), (6, 2), (7, 1), (18, 31),
                (19, 0x41), (20, int.from_bytes(b'DXT1', 'little')), (20, int.from_bytes(b'DX10', 'little')),
                (21, 32), (26, 0x1008), (27, 0x200), (27, 0x200000), (30, 1)):
            changed = bytearray(raw)
            struct.pack_into('<I', changed, 4 + word * 4, value)
            with self.subTest(word=word, value=value):
                with self.assertRaises(GameAssetError):
                    codec.decode(bytes(changed), CONFIG)
        for changed in (raw[:-1], raw + b'X', b'not DDS', bytearray(raw)):
            with self.assertRaises(GameAssetError):
                codec.decode(changed, CONFIG)
        for config in ({}, {'variant': 'raw'}, {'variant': VARIANT, 'extra': 'x'}):
            with self.assertRaises(GameAssetError):
                codec.decode(raw, config)

    def test_actual_fileio_mpk_native_host_fresh_delta_and_opaque_preservation(self):
        OWNED_COVERAGE['actual_FileIO_ordinary_MPK_host_and_delta'] = False
        image = fixture(5, 7)
        native = mpk([(7, 'OWNED.DDS', image), (19, 'unknown.bin', b'Owned opaque resource\0'), (23, 'untouched.dds', fixture())])
        archive, codec = MpkArchiveCodec(), DdsBC3PaletteCodec()
        assets, formats = GameAssetRegistry(), FormatRegistry()
        assets.register_archive_codec(archive)
        assets.register_image_codec(codec)
        rules = (GameAssetRule('OWNED.DDS', 'image', CodecRef(CID, '1.0.0', CONFIG)),)
        def profile(raw):
            return GameProfile('owned:bc3-host', '1.0.0', 'Owned BC3 host', 'Synthetic', 'Generated',
                (GameSource('owned.mpk', CodecRef(archive.codec_id, '1.0.0', {'variant': MPK}), rules, sha256(raw).hexdigest()),))
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-bc3-') as temporary:
            root = Path(temporary)
            self.assertEqual(root.resolve(), root.absolute())
            original = root / 'owned.mpk'
            original.write_bytes(native)
            with original.open('rb', buffering=0) as source:
                self.assertIs(type(source), FileIO)
                workspace = create_workspace({'owned.mpk': source}, profile(native), root / 'workspace', assets, formats,
                    context=NativePackageContext('und', 'und'), reserve_bytes=0)
            identity = (workspace.root / 'workspace.json').read_bytes()
            self.assertEqual(len(workspace.manifest['assets']), 1)
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.mpk').read_bytes(), native)
            frame = workspace.manifest['assets'][0]['frames'][0]
            width, height, rgba = decode_png_rgba((workspace.root / frame['image_path']).read_bytes())
            target = encode_rgba_png(width, height, b'\0\xff\0\xff' + rgba[4:])
            edited = export_workspace(workspace.root, root / 'edited', assets, formats,
                image_replacements={frame['image_path']: target}, reserve_bytes=0)
            output = edited.root / 'owned.mpk'
            built = output.read_bytes()
            before, after = mpk_members(native), mpk_members(built)
            self.assertEqual([(row[0], row[1], row[4]) for row in before[1:]], [(row[0], row[1], row[4]) for row in after[1:]])
            self.assertEqual(after[0][4][:128], image[:128])
            with output.open('rb', buffering=0) as source:
                fresh = create_workspace({'owned.mpk': source}, profile(built), root / 'fresh', assets, formats,
                    context=NativePackageContext('und', 'und'), reserve_bytes=0)
            fresh_frame = fresh.manifest['assets'][0]['frames'][0]
            self.assertEqual(decode_png_rgba((fresh.root / fresh_frame['image_path']).read_bytes()), decode_png_rgba(target))
            self.assertEqual((workspace.root / 'workspace.json').read_bytes(), identity)
            self.assertEqual(original.read_bytes(), native)
            for source in workspace.manifest['sources']:
                self.assertEqual(sha256((workspace.root / source['original_path']).read_bytes()).hexdigest(), sha256(native).hexdigest())
            delta, applied = root / 'owned.delta', root / 'applied.mpk'
            with original.open('rb', buffering=0) as a, output.open('rb', buffering=0) as b, delta.open('w+b', buffering=0) as patch:
                encode(a, b, patch, original_size=len(native), output_size=len(built))
            with original.open('rb', buffering=0) as a, delta.open('rb', buffering=0) as patch, applied.open('w+b', buffering=0) as sink:
                decode(a, patch, sink, original_size=len(native), output_size=len(built))
            self.assertEqual(applied.read_bytes(), built)
            self.assertEqual(json.loads(identity)['workspace_id'], workspace.manifest['workspace_id'])
        OWNED_COVERAGE['actual_FileIO_ordinary_MPK_host_and_delta'] = True


if __name__ == '__main__':
    unittest.main()


class DdsPostCallbackSnapshotTests(unittest.TestCase):
    def test_late_cancellation_mutation_refuses_empty_equal_and_changed(self):
        class Counter:
            def __init__(self):
                self.calls = 0
            def check(self):
                self.calls += 1
        for operation in ('empty', 'equal', 'changed'):
            codec, raw = DdsBC3PaletteCodec(), fixture()
            document = codec.decode(raw, CONFIG)
            counter = Counter()
            codec.cancellation = counter
            codec.decode(raw, CONFIG)
            canonical_calls = counter.calls
            class Mutate:
                def __init__(self):
                    self.calls = 0
                    self.triggered = False
                def check(self):
                    self.calls += 1
                    when = canonical_calls + 2 if operation == 'changed' else canonical_calls
                    if self.calls == when:
                        self.triggered = True
                        object.__delattr__(document.frames[0].state, 'x')
            mutate = Mutate()
            codec.cancellation = mutate
            replacements = {} if operation == 'empty' else {document.frames[0].frame_id:
                document.frames[0].png if operation == 'equal' else edit(document.frames[0])[0]}
            with self.subTest(operation=operation):
                with self.assertRaises(GameAssetError) as raised:
                    codec.encode(document, replacements, CONFIG)
                self.assertTrue(mutate.triggered)
                self.assertEqual(raised.exception.code, 'snapshot')

    def test_equal_target_mapping_mutation_is_rejected_before_return(self):
        codec = DdsBC3PaletteCodec()
        document = codec.decode(fixture(), CONFIG)
        frame = document.frames[0]
        class Mutate(dict):
            def items(self):
                object.__setattr__(document, 'api_version', True)
                return super().items()
        with self.assertRaises(GameAssetError) as raised:
            codec.encode(document, Mutate({frame.frame_id: frame.png}), CONFIG)
        self.assertEqual(raised.exception.code, 'snapshot')
