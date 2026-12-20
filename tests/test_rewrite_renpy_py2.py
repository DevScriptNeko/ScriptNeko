"""Owned protocol2/raster fixtures; no game data or serialization execution."""
from dataclasses import replace
from io import BytesIO
import pickletools
import struct
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_renpy_container.archive import (
    HEADER_SIZE, PY2_VARIANT, RPA3ArchiveCodec, RPA3Python2ArchiveCodec, VARIANT,
)
from plugins.vn_renpy_container.data_vm import DataVM, MAX_MEMO, encode_index
from plugins.vn_renpy_container.raster import RenpyRasterCodec
from scriptneko.sdk import (
    GameAssetError, PluginContext, decode_png_rgba, encode_rgba_png,
)
from scriptneko.sdk.testing import exercise
from test_rewrite_renpy_container import fixture, index_data

CONFIG = {'variant': PY2_VARIANT}


def sparse_fixture():
    # Owned independent fixture encoder from the pre-existing container tests;
    # its root memo starts at 1, as permitted by protocol2, and is never loaded.
    at = HEADER_SIZE + len(b'Owned padding.')
    data = index_data([('own.png', at, 3)]).replace(b'\x80\x02}(', b'\x80\x02}q\x01(', 1)
    return fixture([('own.png', b'abc')], data=data)


class RenpyPython2Tests(unittest.TestCase):
    def setUp(self):
        self.codec = RPA3Python2ArchiveCodec()

    def exported(self, raw, replacements):
        source, output = BytesIO(raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {key: BytesIO(value) for key, value in replacements.items()}, output, CONFIG)
        return output.getvalue()

    def test_explicit_variants_and_source_protocols_are_separate(self):
        for wrong in ({'variant': VARIANT}, {}, {'variant': PY2_VARIANT, 'extra': True}):
            with self.subTest(wrong=wrong), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture()), wrong)
        with self.assertRaises(GameAssetError):
            RPA3ArchiveCodec().inspect(BytesIO(fixture()), CONFIG)
        for protocol in (3, 4, 5):
            with self.subTest(protocol=protocol), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture(protocol=protocol)), CONFIG)

    def test_non_dense_protocol2_input_does_not_relax_base_codec(self):
        raw = sparse_fixture()
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(index.state.protocol, 2)
        self.assertEqual(index.members[0].name, 'own.png')
        with self.assertRaises(GameAssetError):
            RPA3ArchiveCodec().inspect(BytesIO(raw), {'variant': VARIANT})
        self.assertEqual(self.exported(raw, {}), raw)
        self.assertEqual(self.exported(raw, {'member-000000': b'abc'}), raw)

    def test_changed_output_stays_protocol2_and_preserves_unselected_bytes(self):
        raw = fixture([('own/a.png', b'owned a'), ('own/b.jpg', b'owned b')])
        result = self.exported(raw, {'member-000000': b'owned replacement longer than source'})
        self.assertEqual(result[HEADER_SIZE:len(raw)], raw[HEADER_SIZE:])
        at = int(result[8:24], 16)
        emitted = zlib.decompress(result[at:])
        self.assertEqual(emitted[:2], b'\x80\x02')
        # CPython's independent opcode descriptors establish maximum protocol2.
        # No pickle loader, constructors or object calls are used.
        opcodes = list(pickletools.genops(emitted))
        self.assertLessEqual(max(op.proto for op, _, _ in opcodes), 2)
        self.assertIn('SHORT_BINSTRING', {op.name for op, _, _ in opcodes})
        self.assertNotIn('SHORT_BINBYTES', {op.name for op, _, _ in opcodes})
        stream = BytesIO(result)
        index = self.codec.inspect(stream, CONFIG)
        self.assertEqual(index.state.protocol, 2)
        for member, expected in zip(index.members, (b'owned replacement longer than source', b'owned b')):
            output = BytesIO()
            self.codec.read_member(stream, index, member.key, output, CONFIG)
            self.assertEqual(output.getvalue(), expected)

    def test_owned_unicode_and_uint64_index_representation(self):
        for key in (0, 0xffffffff):
            entries = [('owned/\u03bb.png', 0x80000000, 0xffffffffffffffff)]
            encoded = encode_index(entries, key, protocol=2)
            data, protocol = DataVM(encoded, sparse_py2_memo=True).run()
            self.assertEqual(protocol, 2)
            self.assertEqual(data['owned/\u03bb.png'][0][:2], (0x80000000 ^ key, 0xffffffffffffffff ^ key))
            self.assertEqual(data['owned/\u03bb.png'][0][2], '')
            self.assertLessEqual(max(op.proto for op, _, _ in pickletools.genops(encoded)), 2)
        for protocol in (True, 3, 5, -1):
            with self.subTest(protocol=protocol), self.assertRaises(GameAssetError):
                encode_index([], 0, protocol=protocol)

    def test_sparse_memo_is_numeric_and_cardinality_bounded(self):
        raw = b'\x80\x02}r' + struct.pack('<I', MAX_MEMO - 1) + b'.'
        self.assertEqual(DataVM(raw, sparse_py2_memo=True).run(), ({}, 2))
        for position in (MAX_MEMO, 0xffffffff):
            raw = b'\x80\x02}r' + struct.pack('<I', position) + b'.'
            with self.assertRaises(GameAssetError):
                DataVM(raw, sparse_py2_memo=True).run()
        with patch('plugins.vn_renpy_container.data_vm.MAX_MEMO', 1), self.assertRaises(GameAssetError):
            DataVM(b'\x80\x02}q\x00q\x01.', sparse_py2_memo=True).run()
        with self.assertRaises(GameAssetError):
            DataVM(b'\x80\x03}.', sparse_py2_memo=True).run()
        with self.assertRaises(GameAssetError):
            DataVM(b'\x80\x02}.', sparse_py2_memo=1)

    def test_sparse_scalar_references_allowed_unsafe_memo_and_opcodes_refused(self):
        raw = b'\x80\x02}X\x01\0\0\0k]K\x07q\xfeh\xfe\x86as.'
        self.assertEqual(DataVM(raw, sparse_py2_memo=True).run(), ({'k': [(7, 7)]}, 2))
        bad = [
            b'\x80\x02}q\x01q\x01.',  # memo overwrite
            b'\x80\x02}h\x01.',  # undefined reference
            b'\x80\x02}q\x01h\x01.',  # container alias
            b'\x80\x02}q\x01j\x01\0\0\0.',  # long container alias
            b'\x80\x02}cowned\ncallable\n.',
            b'\x80\x02}R.', b'\x80\x02}b.', b'\x80\x02}\x81.',
        ]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(GameAssetError):
                DataVM(raw, sparse_py2_memo=True).run()

    def test_public_sdk_harness_empty_growth_and_native_snapshot_guards(self):
        context = PluginContext('vn_renpy_container')
        context.register_archive_codec(self.codec)
        raw = sparse_fixture()
        for value in (b'', b'owned much longer value'):
            output = exercise(context, archives=[(self.codec.codec_id, raw, CONFIG, {'member-000000': value})])[0]
            self.assertEqual(output, self.exported(raw, {'member-000000': value}))
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        altered = replace(index, state=replace(index.state, public_key=index.state.public_key ^ 1))
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, altered, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')


class RenpyRasterTests(unittest.TestCase):
    def setUp(self):
        self.codec = RenpyRasterCodec()

    def test_standard_png_pixels_and_alpha_noop_and_changed_roundtrip(self):
        config = {'format': 'png'}
        original = encode_rgba_png(2, 1, b'\x10\x20\x30\xff\x40\x50\x60\x80')
        document = self.codec.decode(original, config)
        self.assertEqual(self.codec.encode(document, {}, config), original)
        frame = document.frames[0]
        self.assertEqual(self.codec.encode(document, {frame.frame_id: frame.png}, config), original)
        pixels = b'\x77\x22\x33\xff\x40\x50\x60\x80'
        replacement = encode_rgba_png(2, 1, pixels)
        result = self.codec.encode(document, {frame.frame_id: replacement}, config)
        self.assertEqual(decode_png_rgba(result), (2, 1, pixels))
        self.assertNotEqual(result, original)

    def test_unknown_formats_or_native_mismatch_are_refused(self):
        raw = encode_rgba_png(1, 1, b'\xff\0\0\xff')
        for config in ({}, {'format': 'PNG'}, {'format': 'bmp'}, {'format': 'png', 'extra': 1}):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.decode(raw, config)
        with self.assertRaises(GameAssetError):
            self.codec.decode(raw, {'format': 'jpeg'})
        with self.assertRaises(GameAssetError):
            self.codec.decode(raw, {'format': 'webp'})

    def test_webp_lossless_noop_and_edit_preserve_exact_pixels(self):
        from PIL import Image, features
        if not features.check('webp'):
            self.skipTest('Pillow lacks WebP support')
        original_pixels = b'\x10\x20\x30\xff\x40\x50\x60\x80'
        with Image.frombytes('RGBA', (2, 1), original_pixels) as image:
            stream = BytesIO()
            image.save(stream, format='WEBP', lossless=True, exact=True)
        original = stream.getvalue()
        config = {'format': 'webp'}
        document = self.codec.decode(original, config)
        self.assertEqual(self.codec.encode(document, {}, config), original)
        frame = document.frames[0]
        pixels = b'\x77\x22\x33\xff\x40\x50\x60\x80'
        replacement = encode_rgba_png(2, 1, pixels)
        result = self.codec.encode(document, {frame.frame_id: replacement}, config)
        self.assertEqual(decode_png_rgba(self.codec.decode(result, config).frames[0].png), (2, 1, pixels))


if __name__ == '__main__':
    unittest.main()
