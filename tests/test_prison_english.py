# SPDX-License-Identifier: GPL-3.0-only
"""Original protocol fixtures. The data graph is never executed."""
from dataclasses import replace
import struct
import unittest

from scriptneko.sdk import FormatError, GameAssetError, encode_rgba_png
from tests.profile_paths import use_staged_plugins
from tests.test_rewrite_rpyc import text, record, fixture, sequence

use_staged_plugins()
from plugins.vn_prison import english as eng
from plugins.vn_prison.bitmap import Bitmap


def statement(command, line, left, right, language='english'):
    stmt = record('UserStatement', [
        ('line', text(line)), ('code_block', b'N'), ('block', b']'), ('subparses', b']'),
        ('parsed', text(command) + b'\x85' + left + right + b'\x86\x86')])
    return record('Translate', [('language', text(language)), ('block', sequence([stmt]))])


def say(expr='"Good [name]"', line=None, language='english'):
    args = b'(' + text(expr) + text('fixture.rpy') + b'K\x01K\x03t'
    obj = b'crenpy.ast\nPyExpr\n' + args + b'\x81'
    return statement('s', line or ('s Guide：' + expr), text('Guide：'), obj, language)


def choice():
    args = sequence([sequence([text('0'), text('"West"')]),
                     sequence([text('1'), text('"East"')])])
    obj = b'ccollections\nOrderedDict\n' + args + b'\x85R'
    return statement('select', 'select 0:"West" 1:"East"', b']', obj)


def frame(records, **kwargs):
    return fixture(records, variant=eng.FRAME, **kwargs)


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.fmt = eng.English()

    def test_speakers_and_choices(self):
        raw = frame([say(), choice()])
        doc = self.fmt.parse(raw, eng.CFG)
        self.assertEqual([(u.source, u.speaker) for u in doc.units],
                         [('Good [name]', 'Guide'), ('West', None), ('East', None)])
        self.assertEqual(self.fmt.render(doc, {}, eng.CFG), raw)
        values = ['"Witaj" [name]\nŁódź', "Port d'été", "Wschód"]
        changes = {u.key: v for u, v in zip(doc.units, values)}
        after = self.fmt.render(doc, changes, eng.CFG)
        fresh = self.fmt.parse(after, eng.CFG)
        self.assertEqual([u.source for u in fresh.units], values)
        self.assertEqual([u.speaker for u in fresh.units], ['Guide', None, None])
        before, final = [eng.wire._frame(v, eng.FRAME) for v in (raw, after)]
        self.assertEqual(before.inactive, final.inactive)
        self.assertEqual(before.trailer, final.trailer)
        self.assertIn(text('s Guide："\\"Witaj\\" [name]\\nŁódź"'), final.payload)
        self.assertIn(text('select 0:"Port d\\\'été" 1:"Wschód"'), final.payload)

    def test_rejects_nonliteral_expression_wrong_locale_or_disagreement(self):
        for rec in (say('"a" + fn() + "b"'), say(line='s Different'), say(language='other')):
            with self.assertRaises(FormatError):
                self.fmt.parse(frame([rec]), eng.CFG)
        with self.assertRaises(FormatError):
            self.fmt.parse(frame([say()], key='test-other'), eng.CFG)

    def test_rejects_unexpected_controls_and_unknown_keys(self):
        doc = self.fmt.parse(frame([say(), choice()]), eng.CFG)
        for key, value in [(doc.units[0].key, 'Lost name'), (doc.units[0].key, 'New [name][extra]'),
                           (doc.units[0].key, 'Back\\slash [name]'), (doc.units[2].key, 'bad\nline'),
                           ('missing', 'x')]:
            with self.assertRaises(FormatError):
                self.fmt.render(doc, {key: value}, eng.CFG)
        with self.assertRaises(FormatError):
            self.fmt.render(replace(doc, units=doc.units[1:]), {}, eng.CFG)


class IndexedImageTests(unittest.TestCase):
    def test_palette_and_trailing_bytes_survive(self):
        size = 1280 * 720 + 2
        palette = b''.join(bytes([i, i, i, 0]) for i in range(256))
        header = b'BM' + struct.pack('<IIIIiiHHIIiiII', 1078 + size, 0, 1078, 40,
                                     1280, 720, 1, 8, 0, size, 2834, 2834, 0, 0)
        raw = header + palette + bytes(size)
        fmt = Bitmap()
        cfg = {'format': 'bmp'}
        doc = fmt.decode(raw, cfg)
        self.assertEqual(fmt.encode(doc, {}, cfg), raw)
        native = fmt.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(1280, 720, b'\xff' * 1280 * 720 * 4)}, cfg)
        self.assertEqual(native[:1078], raw[:1078])
        self.assertEqual(native[1078:], b'\xff' * (size - 2) + b'\0\0')
        for bad in (raw[:-1], raw[:-1]+b'!', raw[:34]+bytes(4)+raw[38:]):
            with self.assertRaises(GameAssetError):
                fmt.decode(bad, cfg)
