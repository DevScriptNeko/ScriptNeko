"""Synthetic PNAP framing, alpha, safe edits and hostile snapshot checks."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_advhd_plain.pnap import PnapImageCodec, VARIANT, _to_native, _to_straight
from plugins.vn_advhd_plain.archive import (CONFIG as PLAIN_CONFIG, PNAP_VARIANT,
                                            WillV2ArchiveCodec, WillV2PnapArchiveCodec)
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GameProfile, GameSource,
                            NativePackageContext, decode_png_rgba, encode_rgba_png)
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from tests.test_rewrite_advhd_plain import fixture

CONFIG = {'variant': VARIANT}


def owned_pnap():
    one = encode_rgba_png(2, 2, bytes((20, 40, 60, 128, 0, 0, 0, 0,
                                      255, 128, 64, 255, 40, 60, 80, 100)))
    two = encode_rgba_png(1, 1, bytes((3, 2, 1, 255)))
    descriptors = [
        (0, 7, 0, 0, 2, 2, 0, 0, 0x3ff00000, len(one)),
        (1, 0xffffffff, 0, 0, 0, 0, 0, 0, 0, 0),
        (0, 5, 1, 2, 1, 1, 0, 0, 0x3ff00000, len(two)),
    ]
    head = struct.pack('<4sIIII', b'PNAP', 12 + 44 * len(descriptors), 10, 10, len(descriptors))
    return head + b''.join(struct.pack('<10I', *entry) for entry in descriptors) + one + two


class PnapImageCodecTests(unittest.TestCase):
    def setUp(self):
        self.codec = PnapImageCodec()
        self.raw = owned_pnap()

    def test_unchanged_and_equal_views_retain_exact_native_bytes(self):
        doc = self.codec.decode(self.raw, CONFIG)
        self.assertEqual([frame.frame_id for frame in doc.frames], ['layer-0000', 'layer-0002'])
        self.assertEqual(self.codec.encode(doc, {}, CONFIG), self.raw)
        self.assertEqual(self.codec.encode(doc, {doc.frames[0].frame_id: doc.frames[0].png}, CONFIG), self.raw)
        _, _, pixels = decode_png_rgba(doc.frames[0].png)
        self.assertEqual(pixels[4:8], b'\x00\x00\x00\x00')
        self.assertEqual(pixels[8:12], bytes((255, 128, 64, 255)))

    def test_every_native_alpha_channel_value_roundtrips_exactly(self):
        native = bytes(value for alpha in range(256) for component in range(256)
                       for value in (min(component, alpha), min(component, alpha), min(component, alpha), alpha))
        straight = _to_straight(native, 256, 256)
        self.assertEqual(_to_native(straight, 256, 256), native)

    def test_edited_layer_retains_opaque_descriptors_and_other_png(self):
        doc = self.codec.decode(self.raw, CONFIG)
        frame = doc.frames[0]
        width, height, pixels = decode_png_rgba(frame.png)
        changed = bytearray(pixels)
        changed[8:12] = bytes((1, 2, 3, 255))
        result = self.codec.encode(doc, {frame.frame_id: encode_rgba_png(width, height, bytes(changed))}, CONFIG)
        self.assertEqual(result[:56], self.raw[:56])
        self.assertEqual(result[60:140], self.raw[60:140])
        other_size = struct.unpack_from('<I', self.raw, 20 + 2 * 40 + 36)[0]
        self.assertEqual(result[-other_size:], self.raw[-other_size:])
        fresh = self.codec.decode(result, CONFIG)
        self.assertEqual(decode_png_rgba(fresh.frames[0].png)[2], bytes(changed))
        self.assertEqual(fresh.frames[1].png, doc.frames[1].png)

    def test_rejects_lossy_transparency_and_foreign_canvas(self):
        doc = self.codec.decode(self.raw, CONFIG)
        frame = doc.frames[0]
        _, _, pixels = decode_png_rgba(frame.png)
        changed = bytearray(pixels)
        changed[4:8] = bytes((1, 0, 0, 0))
        with self.assertRaises(GameAssetError) as error:
            self.codec.encode(doc, {frame.frame_id: encode_rgba_png(2, 2, bytes(changed))}, CONFIG)
        self.assertEqual(error.exception.code, 'nonrepresentable')
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {frame.frame_id: encode_rgba_png(1, 1, b'\0\0\0\xff')}, CONFIG)

    def test_unknown_unsafe_png_metadata_must_not_be_dropped(self):
        native = bytearray(self.raw)
        first_png = 20 + 40 * 3
        first_size = struct.unpack_from('<I', native, 56)[0]
        chunk_type, payload = b'npAA', b'opaque'
        chunk = struct.pack('>I', len(payload)) + chunk_type + payload + struct.pack('>I', zlib.crc32(chunk_type + payload) & 0xffffffff)
        iend = first_png + first_size - 12
        native[iend:iend] = chunk
        struct.pack_into('<I', native, 56, first_size + len(chunk))
        doc = self.codec.decode(bytes(native), CONFIG)
        _, _, pixels = decode_png_rgba(doc.frames[0].png)
        target = bytearray(pixels)
        target[8:12] = b'\x01\x02\x03\xff'
        with self.assertRaises(GameAssetError) as error:
            self.codec.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(2, 2, bytes(target))}, CONFIG)
        self.assertEqual(error.exception.code, 'nonrepresentable')

    def test_qualified_png_background_metadata_is_preserved_on_edit(self):
        native = bytearray(self.raw)
        first_png = 20 + 40 * 3
        first_size = struct.unpack_from('<I', native, 56)[0]
        kind, payload = b'bKGD', b'\x00\xff\x00\xff\x00\xff'
        chunk = struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind + payload) & 0xffffffff)
        native[first_png + 33:first_png + 33] = chunk
        struct.pack_into('<I', native, 56, first_size + len(chunk))
        doc = self.codec.decode(bytes(native), CONFIG)
        _, _, pixels = decode_png_rgba(doc.frames[0].png)
        target = bytearray(pixels)
        target[8:12] = b'\x01\x02\x03\xff'
        result = self.codec.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(2, 2, bytes(target))}, CONFIG)
        self.assertIn(chunk, result)
        self.assertEqual(decode_png_rgba(self.codec.decode(result, CONFIG).frames[0].png)[2], bytes(target))

    def test_invalid_bounds_corrupt_png_and_snapshot_are_rejected(self):
        damaged = []
        for offset, data in ((0, b'NOPE'), (4, b'\xff\xff\xff\xff'),
                             (16, b'\xff\xff\xff\xff'), (20, b'\x01\x00\x00\x00'),
                             (56, b'\xff\xff\xff\xff')):
            value = bytearray(self.raw)
            value[offset:offset + len(data)] = data
            damaged.append(bytes(value))
        damaged.append(self.raw[:-1])
        broken_png = bytearray(self.raw)
        broken_png[150] ^= 1
        damaged.append(bytes(broken_png))
        for native in damaged:
            with self.subTest(prefix=native[:20]), self.assertRaises(GameAssetError):
                self.codec.decode(native, CONFIG)
        doc = self.codec.decode(self.raw, CONFIG)
        corrupt = replace(doc, frames=(replace(doc.frames[0], state=None), doc.frames[1]))
        with self.assertRaises(GameAssetError):
            self.codec.encode(corrupt, {}, CONFIG)

    def test_unknown_config_and_foreign_frame_rejected(self):
        with self.assertRaises(GameAssetError):
            self.codec.decode(self.raw, {'variant': 'other'})
        doc = self.codec.decode(self.raw, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.encode(doc, {'layer-0001': doc.frames[0].png}, CONFIG)

    def test_native_archive_noop_edit_and_opaque_script_preservation(self):
        original = fixture([('owned.pna', self.raw), ('opaque.ws2', b'owned opaque scenario'),
                            ('plain.png', encode_rgba_png(1, 1, b'\x00\x00\x00\xff'))])
        native = BytesIO(original)
        transport = WillV2PnapArchiveCodec()
        variant = {'variant': PNAP_VARIANT}
        selected = transport.inspect(native, variant)
        self.assertEqual([item.name for item in selected.members], ['owned.pna', 'plain.png'])
        plain = WillV2ArchiveCodec()
        plain_index = plain.inspect(BytesIO(original), PLAIN_CONFIG)
        self.assertEqual([item.name for item in plain_index.members], ['plain.png'])
        with self.assertRaises(GameAssetError):
            plain.read_member(BytesIO(original), selected, selected.members[0].key, BytesIO(), PLAIN_CONFIG)
        with self.assertRaises(GameAssetError):
            transport.rebuild(BytesIO(original), selected, {'member-000001': BytesIO(b'changed script')}, BytesIO(), variant)
        changed_source = bytearray(original)
        changed_source[-1] ^= 1
        with self.assertRaises(GameAssetError):
            transport.rebuild(BytesIO(bytes(changed_source)), selected, {}, BytesIO(), variant)
        source = BytesIO()
        transport.read_member(native, selected, selected.members[0].key, source, variant)
        self.assertEqual(source.getvalue(), self.raw)
        doc = self.codec.decode(source.getvalue(), CONFIG)
        width, height, pixels = decode_png_rgba(doc.frames[0].png)
        changed = bytearray(pixels)
        changed[8:12] = bytes((1, 2, 3, 255))
        edited = self.codec.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(width, height, bytes(changed))}, CONFIG)
        output = BytesIO()
        transport.rebuild(native, selected, {selected.members[0].key: BytesIO(edited)}, output, variant)
        built = output.getvalue()
        self.assertIn(b'owned opaque scenario', built)
        fresh = transport.inspect(BytesIO(built), variant)
        readback = BytesIO()
        transport.read_member(BytesIO(built), fresh, fresh.members[0].key, readback, variant)
        decoded = self.codec.decode(readback.getvalue(), CONFIG)
        self.assertEqual(decode_png_rgba(decoded.frames[0].png)[2], bytes(changed))
        noop = BytesIO()
        transport.rebuild(BytesIO(original), selected, {}, noop, variant)
        self.assertEqual(noop.getvalue(), original)

    def test_owned_host_import_edit_export_reimport_and_delta(self):
        raw = fixture([('owned.pna', self.raw), ('opaque.ws2', b'owned opaque scenario')])
        assets, formats = GameAssetRegistry(), FormatRegistry()
        assets.register_archive_codec(WillV2PnapArchiveCodec())
        assets.register_image_codec(self.codec)
        def profile(digest):
            return GameProfile('owned:pnap', '1.0.0', 'Owned PNAP', 'WillV2', 'synthetic',
                (GameSource('owned.arc', CodecRef('vn_advhd_plain:will-v2-pnap', '1.0.0', {'variant': PNAP_VARIANT}),
                    (GameAssetRule('owned.pna', 'image', CodecRef(self.codec.codec_id, '1.0.0', CONFIG)),), digest),))
        with tempfile.TemporaryDirectory(prefix='owned-pnap-host-') as temporary, \
                patch('socket.create_connection', side_effect=AssertionError('No network')), \
                patch('requests.sessions.Session.request', side_effect=AssertionError('No providers')):
            root = Path(temporary).resolve()
            self.assertTrue(root.is_relative_to(Path(tempfile.gettempdir()).resolve()))
            workspace = create_workspace({'owned.arc': BytesIO(raw)}, profile(sha256(raw).hexdigest()), root / 'work',
                                         assets, formats, context=NativePackageContext('und', 'und'), reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 1)
            self.assertEqual(len(workspace.manifest['assets'][0]['frames']), 2)
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.arc').read_bytes(), raw)
            frame = workspace.manifest['assets'][0]['frames'][0]
            width, height, pixels = decode_png_rgba((workspace.root / frame['image_path']).read_bytes())
            target = bytearray(pixels)
            target[8:12] = b'\x01\x02\x03\xff'
            changed = export_workspace(workspace.root, root / 'edited', assets, formats,
                image_replacements={frame['image_path']: encode_rgba_png(width, height, bytes(target))}, reserve_bytes=0)
            built = (changed.root / 'owned.arc').read_bytes()
            self.assertIn(b'owned opaque scenario', built)
            fresh = create_workspace({'owned.arc': BytesIO(built)}, profile(sha256(built).hexdigest()), root / 'fresh',
                                     assets, formats, context=NativePackageContext('und', 'und'), reserve_bytes=0)
            new_frame = fresh.manifest['assets'][0]['frames'][0]
            self.assertEqual(decode_png_rgba((fresh.root / new_frame['image_path']).read_bytes())[2], bytes(target))
            delta, restored = BytesIO(), BytesIO()
            encode(BytesIO(raw), BytesIO(built), delta, original_size=len(raw), output_size=len(built))
            decode(BytesIO(raw), BytesIO(delta.getvalue()), restored, original_size=len(raw), output_size=len(built))
            self.assertEqual(restored.getvalue(), built)


if __name__ == '__main__':
    unittest.main()
