# SPDX-License-Identifier: GPL-3.0-only
"""Invented BMP/NSA bytes only; no original image fixtures."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
from types import MappingProxyType
import unittest

from PIL import Image
from plugins.vn_ponscripter.counted_tail_bmp import CountedTailBMPCodec, VARIANT
from plugins.vn_ponscripter.nbz_archive import NSANBZArchiveCodec
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from scriptneko.sdk import (GameAssetError, NativePackageContext, RasterImageCodec,
                            profile_from_dict, decode_png_rgba, encode_rgba_png)
from test_rewrite_nsa_nbz import fixture as nsa_fixture

CONFIG = {'variant': VARIANT}


def fixture():
    # Two bottom-up1-pixel rows, each with one deliberately nonzero padding byte.
    pixels = bytes([7, 8, 9, 0xA1, 1, 2, 3, 0xB2])
    tail = b'QZ'
    dib = struct.pack('<IiiHHIIiiII', 40, 1, 2, 1, 24, 0, len(pixels) + 2, 1234, 5678, 0, 0)
    return b'BM' + struct.pack('<IHHI', 54 + len(pixels) + 2, 0, 0, 54) + dib + pixels + tail


class CountedTailBMPTests(unittest.TestCase):
    def setUp(self):
        self.codec = CountedTailBMPCodec()

    def test_native_decode_agrees_with_independent_pillow(self):
        raw = fixture()
        doc = self.codec.decode(raw, CONFIG)
        with Image.open(BytesIO(raw)) as image:
            with image.convert('RGBA') as rgba:
                expected = rgba.tobytes()
        self.assertEqual(decode_png_rgba(doc.frames[0].png), (1, 2, expected))
        self.assertEqual(expected, bytes([3, 2, 1, 255, 9, 8, 7, 255]))
        with self.assertRaises(GameAssetError):
            RasterImageCodec('owned:strict').decode(raw, {'format': 'bmp'})

    def test_noop_equal_and_pixel_edit_preserve_every_nonpixel_byte(self):
        raw = fixture()
        doc = self.codec.decode(raw, CONFIG)
        frame = doc.frames[0]
        self.assertEqual(self.codec.encode(doc, {}, CONFIG), raw)
        self.assertEqual(self.codec.encode(doc, {frame.frame_id: frame.png}, CONFIG), raw)
        w, h, pixels = decode_png_rgba(frame.png)
        changed = bytearray(pixels)
        changed[0] ^= 1
        output = self.codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, bytes(changed))}, CONFIG)
        self.assertEqual(output[:54], raw[:54])
        self.assertEqual(output[-2:], b'QZ')
        self.assertEqual((output[57], output[61]), (0xA1, 0xB2))
        self.assertEqual([i for i, (a, b) in enumerate(zip(raw, output)) if a != b], [60])
        self.assertEqual(decode_png_rgba(self.codec.decode(output, CONFIG).frames[0].png)[2], bytes(changed))

    def test_alpha_geometry_and_unknown_frames_are_refused(self):
        doc = self.codec.decode(fixture(), CONFIG)
        key = doc.frames[0].frame_id
        for replacements in ({key: encode_rgba_png(1, 2, bytes([0, 0, 0, 0] * 2))},
                             {key: encode_rgba_png(2, 1, bytes([0, 0, 0, 255] * 2))},
                             {'foreign': doc.frames[0].png}):
            with self.subTest(keys=tuple(replacements)), self.assertRaises(GameAssetError):
                self.codec.encode(doc, replacements, CONFIG)

    def test_standard_or_other_header_variants_are_not_guessed(self):
        raw = fixture()
        for offset, fmt, value in ((34, '<I', 8), (14, '<I', 108), (22, '<i', -2),
                                   (28, '<H', 32), (30, '<I', 3), (6, '<H', 1), (46, '<I', 1)):
            changed = bytearray(raw)
            struct.pack_into(fmt, changed, offset, value)
            with self.subTest(offset=offset), self.assertRaises(GameAssetError):
                self.codec.decode(bytes(changed), CONFIG)
        for changed in (raw[:-1], raw + b'X'):
            with self.assertRaises(GameAssetError):
                self.codec.decode(changed, CONFIG)

    def test_snapshot_and_mapping_callback_cannot_redirect_raw(self):
        raw = fixture()
        doc = self.codec.decode(raw, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.encode(replace(doc, state=None), {}, CONFIG)

        class Mutating(Mapping):
            def __iter__(self):
                object.__setattr__(doc, 'raw', b'owned-invalid')
                return iter(())
            def __len__(self):
                return 0
            def __getitem__(self, key):
                raise KeyError(key)

        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, Mutating(), CONFIG)

    def test_nested_frame_and_state_mutations_and_bool_geometry_are_refused(self):
        original = self.codec.decode(fixture(), CONFIG)
        object.__setattr__(original.frames[0], 'width', True)
        with self.assertRaises(GameAssetError):
            self.codec.encode(original, {}, CONFIG)
        for target in ('frame', 'state'):
            doc = self.codec.decode(fixture(), CONFIG)

            class Mutating(Mapping):
                def __iter__(self):
                    if target == 'frame':
                        object.__setattr__(doc.frames[0], 'frame_id', 'owned-forged')
                    else:
                        object.__setattr__(doc.state, 'frame_pins', ())
                    return iter(())
                def __len__(self):
                    return 0
                def __getitem__(self, key):
                    raise KeyError(key)

            with self.subTest(target=target), self.assertRaises(GameAssetError):
                self.codec.encode(doc, Mutating(), CONFIG)

    def test_forged_repeated_metadata_graph_is_bounded(self):
        doc = self.codec.decode(fixture(), CONFIG)
        shared = tuple('x' for _ in range(64))
        large = tuple(shared for _ in range(64))
        object.__setattr__(doc.state, 'frame_pins', large)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {}, CONFIG)

    def test_proxy_mapping_cannot_hide_unbounded_keys_or_mutate_captured_raw(self):
        doc = self.codec.decode(fixture(), CONFIG)
        yielded = []

        class ManyKeys(Mapping):
            def __len__(self):
                return 1
            def __iter__(self):
                for n in range(10000):
                    yielded.append(n)
                    yield f'owned-{n}'
            def __getitem__(self, key):
                return 0

        object.__setattr__(doc.frames[0], 'state', MappingProxyType(ManyKeys()))
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {}, CONFIG)
        self.assertLessEqual(len(yielded), 17)
        doc = self.codec.decode(fixture(), CONFIG)
        original = dict(doc.frames[0].state)

        class MutatingState(Mapping):
            def __iter__(self):
                object.__setattr__(doc, 'raw', b'owned-unvalidated')
                return iter(original)
            def __len__(self):
                return len(original)
            def __getitem__(self, key):
                return original[key]

        object.__setattr__(doc.frames[0], 'state', MappingProxyType(MutatingState()))
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {}, CONFIG)

    def test_owned_nbz_actual_host_reimport_and_delta(self):
        raw = fixture()
        archive_raw = nsa_fixture([('owned.bmp', raw, 4, None), ('opaque.bin', b'Owned opaque bytes', 0, None)])
        archives, formats = GameAssetRegistry(), FormatRegistry()
        archive = NSANBZArchiveCodec()
        archives.register_archive_codec(archive)
        archives.register_image_codec(self.codec)

        def profile(data):
            return profile_from_dict({'profile_id': 'owned_bmp:nbz-host', 'version': '1.0.0',
                'name': 'Invented counted-tail BMP inside plain NBZ', 'engine': 'Owned synthetic NSA',
                'edition': 'No game data', 'sources': [{'name': 'owned.nsa', 'sha256': sha256(data).hexdigest(),
                    'archive': {'codec_id': archive.codec_id, 'version': archive.version,
                                'config': {'variant': 'plain-nsa-nbz-bzip2-v1'}},
                    'rules': [{'pattern': 'owned.bmp', 'kind': 'image', 'codec': {
                        'codec_id': self.codec.codec_id, 'version': self.codec.version, 'config': CONFIG}},
                        {'pattern': '*', 'kind': 'passthrough', 'codec': None}]}]})

        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-counted-bmp-') as temporary:
            root = Path(temporary)
            workspace = create_workspace({'owned.nsa': BytesIO(archive_raw)}, profile(archive_raw), root / 'workspace',
                archives, formats, context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            frame = workspace.manifest['assets'][0]['frames'][0]
            w, h, pixels = decode_png_rgba((workspace.root / frame['image_path']).read_bytes())
            changed = bytearray(pixels)
            changed[0] ^= 1
            png = encode_rgba_png(w, h, bytes(changed))
            noop = export_workspace(workspace.root, root / 'noop', archives, formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.nsa').read_bytes(), archive_raw)
            edited = export_workspace(workspace.root, root / 'edited', archives, formats,
                image_replacements={frame['image_path']: png}, reserve_bytes=0)
            native = (edited.root / 'owned.nsa').read_bytes()
            self.assertEqual(native[6 + sum(len(n.encode('cp932')) + 14 for n in ('owned.bmp', 'opaque.bin')):len(archive_raw)],
                             archive_raw[6 + sum(len(n.encode('cp932')) + 14 for n in ('owned.bmp', 'opaque.bin')):])
            fresh = create_workspace({'owned.nsa': BytesIO(native)}, profile(native), root / 'reimport', archives, formats,
                context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            revised = fresh.manifest['assets'][0]['frames'][0]
            self.assertEqual(decode_png_rgba((fresh.root / revised['image_path']).read_bytes())[2], bytes(changed))
            payload, restored = BytesIO(), BytesIO()
            encode(BytesIO(archive_raw), BytesIO(native), payload, original_size=len(archive_raw), output_size=len(native))
            decode(BytesIO(archive_raw), BytesIO(payload.getvalue()), restored, original_size=len(archive_raw), output_size=len(native))
            self.assertEqual(restored.getvalue(), native)


if __name__ == '__main__':
    unittest.main()
