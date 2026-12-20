# SPDX-License-Identifier: GPL-3.0-only
"""No game files or Steam installation required."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from struct import pack
from hashlib import sha256
from plugins.vn_natsume import text
from plugins.vn_natsume.plugin import Catalog, wire
from scriptneko.sdk import FormatError


def value(s):
    data = s.encode()
    return pack("<I", len(data)) + data + bytes(-len(data) % 4)


def example():
    return (
        bytes(12)
        + pack("<I", 1)
        + bytes(12)
        + value(text.PAGE)
        + value("ja")
        + pack("<iqii", 1, 27, 0, 2)
        + pack("<q", 17)
        + value("A {0}")
        + bytes(4)
        + pack("<q", 18)
        + value("Other")
        + bytes(4)
        + pack("<ii", 2, 0)
    )


class TestNatsume(TestCase):
    def setUp(self):
        self.raw = example()
        self.codec = text.Text()
        t = text.table(self.raw, verify=False)
        self.enterContext(
            patch.dict(
                text.SHAPES, {text.PAGE: sha256(text.masked(self.raw, t)).hexdigest()}
            )
        )
        self.enterContext(patch.dict(text.SPEAKERS, {17: 25}))
        self.enterContext(patch.dict(text.LABELS, {25: "Actor"}))
        self.doc = self.codec.parse(self.raw, text.CFG)

    def test_roundtrip(self):
        self.assertEqual(self.codec.render(self.doc, {}, text.CFG), self.raw)
        raw = self.codec.render(
            self.doc, {self.doc.units[0].key: "Witaj {0}"}, text.CFG
        )
        new = self.codec.parse(raw, text.CFG)
        self.assertEqual(
            [(i.source, i.speaker) for i in new.units],
            [("Witaj {0}", "Actor"), ("Other", None)],
        )

    def test_denies_foreign_data(self):
        with self.assertRaises(FormatError):
            self.codec.parse(self.raw[:-1], text.CFG)
        with self.assertRaises(FormatError):
            self.codec.parse(self.raw.replace(pack("<q", 17), pack("<q", 19)), text.CFG)
        for val in ["no token", "{1}", "{0}\x00", "{0}<b>", "{0}\\n"]:
            with self.assertRaises(FormatError):
                self.codec.render(self.doc, {self.doc.units[0].key: val}, text.CFG)

    def test_bc_levels_preserve_row_order_across_partial_final_band(self):
        from PIL import Image
        from scriptneko.sdk import decode_bc3_rgba
        from plugins.vn_unity_container.bc1 import decode_bc1
        for codec, method, label, size in ((decode_bc1, 1, 'DXT1', 8), (decode_bc3_rgba, 3, 'DXT5', 16)):
            with self.subTest(label=label):
                width, height = 13, 259
                raw = bytes((n * 17 + n // 23) % 256 for n in range(4 * 65 * size))
                with Image.frombytes('RGBA', (width, height), raw, 'bcn', (method, label)) as image:
                    decoded = codec(raw, width, height)
                    self.assertIs(type(decoded), bytes)
                    self.assertEqual(decoded, image.tobytes())

    def test_bound(self):
        self.assertEqual(Catalog.max_bytes, 32 * 1024**2)
        self.assertEqual(wire.Catalog.max_bytes, 16 * 1024**2)
