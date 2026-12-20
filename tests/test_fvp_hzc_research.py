"""Generated fixtures only; no game assets or executables."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from plugins.vn_fvp_plain.hzc import HzcCodec, VARIANT
from scriptneko.sdk import (GameAssetError, decode_png_rgba, encode_rgba_png,
                            SingleFileArchiveCodec, profile_from_dict, NativePackageContext)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace


def fixture(kind=1, count=3):
    width, height = 3, 2
    channels = 3 if kind == 0 else 4 if kind in (1, 2) else 1
    pixels = bytes(n % 2 if kind == 4 else (n * 17) % 256 for n in range(width * height * channels * count))
    header = bytearray(range(44))
    header[:4] = b'hzc1'
    struct.pack_into('<II', header, 4, len(pixels), 32)
    header[12:16] = b'NVSG'
    header[16:18] = b'\0\1'
    struct.pack_into('<HHH', header, 18, kind, width, height)
    header[28:32] = b'\0' * 4
    struct.pack_into('<I', header, 32, count)
    header[36:44] = b'\0' * 8
    return bytes(header) + zlib.compress(pixels), pixels


class HzcResearchTests(unittest.TestCase):
    def setUp(self):
        self.codec = HzcCodec()
        self.config = {'variant': VARIANT}

    def test_noop_and_frame_pixel_roundtrip_preserves_header_and_unedited_frames(self):
        for kind in (0, 1, 2):
            raw, pixels = fixture(kind)
            doc = self.codec.decode(raw, self.config)
            self.assertEqual(len(doc.frames), 3)
            self.assertEqual(self.codec.encode(doc, {}, self.config), raw)
            first = doc.frames[1]
            w, h, rgba = decode_png_rgba(first.png)
            target = bytearray(rgba)
            target[:4] = b'\x10\x20\x30\xff'
            built = self.codec.encode(doc, {first.frame_id: encode_rgba_png(w, h, bytes(target))}, self.config)
            self.assertEqual(built[:44], raw[:44])
            rebuilt = zlib.decompress(built[44:])
            stride = len(pixels) // 3
            self.assertEqual(rebuilt[:stride], pixels[:stride])
            self.assertEqual(rebuilt[stride * 2:], pixels[stride * 2:])
            fresh = self.codec.decode(built, self.config)
            self.assertEqual(decode_png_rgba(fresh.frames[1].png)[2], bytes(target))

    def test_equal_frame_is_byte_identical(self):
        raw, _ = fixture()
        doc = self.codec.decode(raw, self.config)
        self.assertEqual(self.codec.encode(doc, {doc.frames[0].frame_id: doc.frames[0].png}, self.config), raw)

    def test_bgr24_rejects_transparency(self):
        raw, _ = fixture(kind=0)
        doc = self.codec.decode(raw, self.config)
        frame = doc.frames[0]
        w, h, rgba = decode_png_rgba(frame.png)
        target = bytearray(rgba)
        target[3] = 0
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, bytes(target))}, self.config)

    def test_gray_and_binary_palette_preserve_indices_and_reject_unrepresentable_colors(self):
        for kind in (3, 4):
            raw, pixels = fixture(kind=kind)
            doc = self.codec.decode(raw, self.config)
            self.assertEqual(self.codec.encode(doc, {}, self.config), raw)
            frame = doc.frames[1]
            w, h, rgba = decode_png_rgba(frame.png)
            target = bytearray(rgba)
            target[:4] = b'\xff\xff\xff\xff'
            built = self.codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, bytes(target))}, self.config)
            self.assertEqual(built[:44], raw[:44])
            self.assertEqual(decode_png_rgba(self.codec.decode(built, self.config).frames[1].png)[2], bytes(target))
            bad = bytearray(rgba)
            bad[:4] = b'\x0c\x0d\x0e\xff'
            with self.assertRaises(GameAssetError):
                self.codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, bytes(bad))}, self.config)
            if kind == 4:
                bad[:4] = b'\x80\x80\x80\xff'
                with self.assertRaises(GameAssetError):
                    self.codec.encode(doc, {frame.frame_id: encode_rgba_png(w, h, bytes(bad))}, self.config)
                nonbinary = raw[:44] + zlib.compress(bytes([2]) + pixels[1:])
                with self.assertRaises(GameAssetError): self.codec.decode(nonbinary, self.config)

    def test_linked_tlg_and_trailing_bytes_are_rejected(self):
        raw, _ = fixture()
        for modified in (raw[:44] + b'dunknown', raw[:44] + b'TLGunknown', raw + b'junk'):
            with self.assertRaises(GameAssetError): self.codec.decode(modified, self.config)

    def test_changed_snapshot_and_unknown_frame_rejected(self):
        raw, _ = fixture()
        doc = self.codec.decode(raw, self.config)
        with self.assertRaises(GameAssetError): self.codec.encode(replace(doc, frames=doc.frames[:1]), {}, self.config)
        with self.assertRaises(GameAssetError): self.codec.encode(doc, {'absent': doc.frames[0].png}, self.config)

    def test_invalid_shape_or_configuration_rejected(self):
        raw, _ = fixture()
        doc = self.codec.decode(raw, self.config)
        with self.assertRaises(GameAssetError): self.codec.decode(raw, {'variant': 'unknown'})
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(1, 1, b'\x00\x00\x00\xff')}, self.config)
        damaged = bytearray(raw)
        struct.pack_into('<I', damaged, 32, 0xffffffff)
        with self.assertRaises(GameAssetError): self.codec.decode(bytes(damaged), self.config)
        for offset in (16, 28, 36):
            damaged = bytearray(raw)
            damaged[offset] ^= 1
            with self.assertRaises(GameAssetError): self.codec.decode(bytes(damaged), self.config)

    def test_unbounded_or_mutating_mappings_are_rejected(self):
        raw, _ = fixture()
        doc = self.codec.decode(raw, self.config)
        class Endless(dict):
            def items(self):
                i = 0
                while True:
                    yield (str(i), b'x')
                    i += 1
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, Endless(), self.config)
        with self.assertRaises(GameAssetError):
            self.codec.decode(raw, Endless())
        class Mutating(dict):
            def items(self):
                object.__setattr__(doc, 'raw', b'altered')
                yield (doc.frames[0].frame_id, doc.frames[0].png)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, Mutating(), self.config)

    def test_configuration_callback_cannot_modify_document(self):
        raw, _ = fixture()
        doc = self.codec.decode(raw, self.config)
        class MutatingConfig(dict):
            def items(self):
                object.__setattr__(doc, 'raw', b'altered')
                yield ('variant', VARIANT)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {}, MutatingConfig())

    def test_owned_multiframe_host_import_noop_edit_and_reimport(self):
        raw, _ = fixture(kind=2)
        registry = GameAssetRegistry()
        registry.register_archive_codec(SingleFileArchiveCodec('owned:loose'))
        registry.register_image_codec(self.codec)
        def profile(digest):
            return profile_from_dict({'profile_id': 'owned_fvp:host', 'version': '1.0.0', 'name': 'Owned HZC',
                'engine': 'Owned fixture', 'edition': 'Synthetic only', 'sources': [{'name': 'owned.hzc',
                'sha256': digest, 'archive': {'codec_id': 'owned:loose', 'version': '1.0.0',
                'config': {'member_name': 'owned.hzc'}}, 'rules': [{'pattern': 'owned.hzc', 'kind': 'image',
                'codec': {'codec_id': self.codec.codec_id, 'version': '1.0.0', 'config': self.config}}]}]})
        with tempfile.TemporaryDirectory(prefix='owned-fvp-host-') as tmp:
            root = Path(tmp)
            source = root / 'owned.hzc'
            source.write_bytes(raw)
            with source.open('rb') as stream:
                work = create_workspace({'owned.hzc': stream}, profile(sha256(raw).hexdigest()), root / 'work',
                    registry, FormatRegistry(), context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            frames = work.manifest['assets'][0]['frames']
            self.assertEqual(len(frames), 3)
            noop = export_workspace(work.root, root / 'noop', registry, FormatRegistry(), reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.hzc').read_bytes(), raw)
            w, h, rgba = decode_png_rgba((work.root / frames[-1]['image_path']).read_bytes())
            changed = bytearray(rgba)
            changed[:4] = b'\x01\x02\x03\xff'
            built = export_workspace(work.root, root / 'built', registry, FormatRegistry(),
                image_replacements={frames[-1]['image_path']: encode_rgba_png(w, h, bytes(changed))}, reserve_bytes=0)
            target = (built.root / 'owned.hzc').read_bytes()
            self.assertEqual(target[:44], raw[:44])
            with (built.root / 'owned.hzc').open('rb') as stream:
                fresh = create_workspace({'owned.hzc': stream}, profile(sha256(target).hexdigest()), root / 'fresh',
                    registry, FormatRegistry(), context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            frames2 = fresh.manifest['assets'][0]['frames']
            self.assertEqual(len(frames2), 3)
            self.assertEqual(decode_png_rgba((fresh.root / frames2[-1]['image_path']).read_bytes())[2], bytes(changed))
            self.assertEqual(source.read_bytes(), raw)


if __name__ == '__main__':
    unittest.main()
