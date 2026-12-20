# SPDX-License-Identifier: GPL-3.0-only
"""Tests use invented glyphs and synthetic slot contents only."""
from hashlib import sha256
import struct
import unittest
from unittest.mock import patch

from plugins.vn_yuno_clear import zz_native as native
from scriptneko.sdk import FormatError

GLYPH = b'\x80\x00'
STOP = b'\x03\xff'
CONFIG = {'variant': 'sc3-explicit-charset-speakers-v1', 'charset': 'AB',
          'duplicate_policy': 'last-code-v1', 'pua_policy': 'opaque-native-code-v1'}


def fixture():
    zz = native.zz
    raw = bytearray(zz.SIZE)
    raw[:12] = struct.pack('<4sII', b'SC3\0', zz.TABLE, zz.END)
    pos = zz.END
    for i in range(635):
        row = GLYPH
        if i in native.HELD:
            tag = b'\x14\0\0' if i == 104 else b'\x1b\0'
            row = (GLYPH if i in (104, 433) else b'') + tag + GLYPH
            row += (b'\x07\x14' + GLYPH) * {403: 2, 418: 1, 511: 1}.get(i, 0)
        row += STOP
        struct.pack_into('<I', raw, zz.TABLE+4*i, pos)
        raw[pos:pos+len(row)] = row
        pos += len(row)
    return bytes(raw)


class NativeZZTests(unittest.TestCase):
    def setUp(self):
        zz = native.zz
        raw = self.raw = fixture()
        self.codec = native.NativeZZ()
        self.enterContext(patch.object(zz, 'BODY', sha256(raw[:zz.TABLE]+raw[zz.END:]).hexdigest()))
        self.enterContext(patch.object(native, 'TABLE_DIGEST', sha256(raw[zz.TABLE:zz.END]).hexdigest()))

    def test_native_double_edit(self):
        raw = self.raw
        for target in ('BBB', 'BA'):
            document = self.codec.parse(raw, CONFIG)
            self.assertEqual(len(document.units), 641)
            self.assertEqual(self.codec.render(document, {}, CONFIG), raw)
            after = self.codec.render(document, {u.key: target for u in document.units}, CONFIG)
            native.validate_change(raw, after)
            self.assertEqual(raw[native.zz.END:], after[native.zz.END:len(raw)])
            self.assertEqual({u.source for u in self.codec.parse(after, CONFIG).units}, {target})
            raw = after

    def test_control_integrity(self):
        doc = self.codec.parse(self.raw, CONFIG)
        key = next(u.key for u in doc.units if u.key.startswith('sc3:403:'))
        with self.assertRaises(FormatError):
            self.codec.render(doc, {key: ''}, CONFIG)
        new = self.codec.render(doc, {key: 'B'}, CONFIG)
        for offset in (native.zz.TABLE, native.zz.END, len(self.raw), len(self.raw)+4, len(new)-1):
            broken = bytearray(new)
            broken[offset] ^= 1
            with self.assertRaises(FormatError):
                native.validate_change(self.raw, bytes(broken))
        with self.assertRaises(FormatError):
            native.validate_change(self.raw, new + b'\0')
