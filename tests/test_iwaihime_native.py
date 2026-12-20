# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic Iwaihime stream and texture regression cases."""

from io import BytesIO
import struct
import unittest

from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png
from plugins.vn_cri_iwaihime import crilayla, dialogue, lzss, scenario_package as sp, texture


def language_fixture():
    header = bytearray(64)
    parts = [header]
    offset = 64
    strings = (b'[Test character]', b'Name remains immutable')
    for i, count in enumerate(dialogue.TABLE_COUNTS):
        struct.pack_into('<I', header, 16 * i, offset)
        directory, text = bytearray(count * 4), bytearray()
        for row in range(count):
            struct.pack_into('<I', directory, row * 4, len(directory) + len(text))
            value = strings[row] if i == 0 and row < len(strings) else b'Message'
            text.extend(value + b'\x00')
        padding = bytes((-offset - len(directory) - len(text)) % 16)
        parts.extend((directory, text, padding))
        offset += len(directory) + len(text) + len(padding)
    struct.pack_into('<I', header, 48, offset)
    parts.append(bytes(63) + b'\x01\xff\xff\xff\xff' + bytes(12))
    return lzss.pack(b''.join(parts))


def script_fixture():
    prefix = bytearray(240)
    for i in range(15):
        struct.pack_into('<I', prefix, 16 * i, 240 + i * 64)
    speech = (b'\x4f\x0d\x00\x01\x00\x47\x0d\x00' + bytes(4)
              + b'\x44' + bytes(5) + b'\x45\xff\xff\x00\x00\x5c\x00\x00\x00' + dialogue.FINAL)
    return lzss.pack(bytes(prefix) + speech + bytes(15 * 64 - len(speech)))


class IwaihimeSynthetic(unittest.TestCase):
    def test_compression_roundtrip_and_truncated(self):
        raw = bytes(range(256)) + b'0123' * 1000 + b'x' * 1000
        for codec, error in ((lzss, FormatError), (crilayla, GameAssetError)):
            with self.subTest(codec=codec.__name__):
                packed = codec.pack(raw)
                self.assertEqual(codec.unpack(packed), raw)
                self.assertLess(len(packed), len(raw))
                with self.assertRaises(error):
                    codec.unpack(packed[:-1])

    def test_language_snapshot_and_hidden_value(self):
        package, adapter = sp.IwaihimeScenario(), dialogue.IwaihimeMessageTable()
        script, language = script_fixture(), language_fixture()
        original = {n: BytesIO(script if n == sp.SCRIPT else language) for n in sp.SOURCES}
        self.assertEqual(dialogue.script_links(script), ((92, 0),))
        context = NativePackageContext('en', 'pl')
        config = {'variant': sp.VARIANT}
        index = package.inspect(original, config, context=context)
        body = BytesIO()
        package.read_member(original, index, sp.KEY, body, config, context=context)
        native = adapter.parse(body.getvalue(), sp.DOC_CONFIG)
        self.assertEqual([(u.key, u.speaker) for u in native.units], [('message-00092', 'Test character')])
        translated = adapter.render(native, {'message-00092': 'A longer test translation'}, sp.DOC_CONFIG)
        modified = adapter.parse(translated, sp.DOC_CONFIG)
        self.assertEqual(modified.units[0].source, 'A longer test translation')
        outputs = {name: BytesIO() for name in sp.SOURCES}
        package.rebuild(original, index, {sp.KEY: BytesIO(translated)}, outputs, config, context=context)
        self.assertEqual([n for n in sp.SOURCES if original[n].getvalue() != outputs[n].getvalue()], [sp.LANGUAGES[1]])
        prefix, _, _, packed = dialogue.unwrap(native.raw)
        bad = prefix + dialogue.rebuild(dialogue.language(packed), {1: b'Malformed change'})
        self.assertEqual(adapter.parse(bad, sp.DOC_CONFIG).units, native.units)
        with self.assertRaisesRegex(GameAssetError, 'outside the selected source text'):
            package.rebuild(original, index, {sp.KEY: BytesIO(bad)}, outputs, config, context=context)

    def test_native_argb_geometry_and_pixels(self):
        raw = texture.XTX_HEADER.pack(texture.SIGNATURE, 0, 32, 32, 31, 31, 0, 0)
        raw += bytes([64, 10, 20, 30]) * (32 * 32)
        adapter = texture.IwaihimeImage()
        cfg = {'variant': texture.VARIANT}
        frame = adapter.decode(raw, cfg)
        width, height, rgba = decode_png_rgba(frame.frames[0].png)
        self.assertEqual((width, height), (31, 31))
        self.assertEqual(rgba, bytes([10, 20, 30, 64]) * 31**2)
        changed = b'\x77' + rgba[1:]
        out = adapter.encode(frame, {'texture': encode_rgba_png(width, height, changed)}, cfg)
        self.assertEqual(out[:texture.XTX_HEADER.size], raw[:texture.XTX_HEADER.size])
        self.assertEqual(decode_png_rgba(adapter.decode(out, cfg).frames[0].png)[-1], changed)
        with self.assertRaises(GameAssetError):
            adapter.decode(raw[:-1], cfg)


if __name__ == '__main__':
    unittest.main()
