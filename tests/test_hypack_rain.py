# SPDX-License-Identifier: GPL-3.0-only
"""Fictitious SR10 records only. No installation or game assets required."""
from hashlib import sha256
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

from scriptneko.sdk import FormatError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugins/engines'))
try:
    from vn_hypack_local import rain, scene
finally:
    sys.path.pop(0)


def fixture(choices=(7, 8, 9, 0), event=120):
    values = ('[A]', '[B]', 'First', '\t'*4, 'Last', 'Outside', 'West', 'East', 'North')
    table = bytearray()
    for value in values:
        data = value.encode() + b'\0'
        data += bytes(len(data) % 2)
        table.extend(struct.pack('<H', len(data) + 2) + data)
    code = bytearray()
    for i, gap in enumerate((65, 65, 65, 65, 73, 73), 1):
        code.extend(struct.pack('<HIHH', 1, i, 64, gap))
    code.extend(b''.join(struct.pack('<HI', 1, i) for i in choices) + struct.pack('<H', event))
    code.extend(bytes(-len(code) % 16))
    start = 64 + len(code)
    header = struct.pack('<4s15I', b'SR10', start + len(table) + (-len(table) % 16),
                         1, 0, 64, 0, 0, 64, len(code), 1, start, 0, 0, start, len(table), len(values))
    return bytes(header + code + table + bytes(-len(table) % 16))


class RainTest(unittest.TestCase):
    def test_roundtrip(self):
        raw = fixture()
        codec = rain.Rain()
        doc = codec.parse(raw, rain.CFG)
        self.assertEqual(len(doc.units), 8)
        self.assertEqual([u.speaker for u in doc.units], [None, None, 'A & B', 'A & B'] + [None]*4)
        self.assertEqual([u.key for u in doc.units[-3:]], ['choice-0007', 'choice-0008', 'choice-0009'])
        self.assertEqual(codec.render(doc, {}, rain.CFG), raw)
        head = raw[:doc.state]
        pin = sha256(head[:4] + head[8:56] + head[60:] + struct.pack('<HH', 0, 1)).hexdigest()
        with patch.dict(rain.CODES, {pin: '0001'}), patch.object(rain, 'LABELS', ('A', 'B')):
            replacements = {'label-0001': 'Przewodnik', 'line-0005': 'Łódź', 'choice-0008': 'Wschód'}
            result = codec.render(doc, replacements, rain.CFG)
            self.assertIn(b'\t'*4, result)
            changed = codec.parse(result, rain.CFG)
            self.assertEqual(changed.units[3].speaker, 'A & B')
            self.assertEqual(changed.units[3].source, 'Łódź')
            self.assertEqual(changed.units[-2].source, 'Wschód')

    def test_boundaries(self):
        raw = fixture()
        codec = rain.Rain()
        for bad in (raw[:-1], raw + b'!', b'SA10' + raw[4:], fixture(event=81), fixture((7, 0, 9, 0))):
            with self.assertRaises(FormatError):
                codec.parse(bad, rain.CFG)
        with self.assertRaises(FormatError):
            scene.Scene().parse(raw, scene.CFG)
        doc = codec.parse(raw, rain.CFG)
        for changes in ({'line-0004': 'layout'}, {'label-0002': '[bad]'}, {'line-0003': '\n'}, {'line-0003': ''}):
            with self.assertRaises(FormatError):
                codec.render(doc, changes, rain.CFG)
