# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
import unittest
from plugins.vn_renpy_container.class09 import Class09, VARIANT, FRAME
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import text, record, fixture


def line(source):
    code = (b'crenpy.ast\nPyCode\n)\x81(K\x01' + text(source) + b')' + text('exec') + b'K\0tb')
    return record('Python', [('code', code)])


class ClassSpeechTests(unittest.TestCase):
    def setUp(self):
        self.codec = Class09()
        self.cfg = {'variant': VARIANT}
        self.raw = fixture([line('speak( STELLA, "Welcome")')], variant=FRAME)

    def test_roundtrip(self):
        doc = self.codec.parse(self.raw, self.cfg)
        unit, = doc.units
        self.assertEqual(unit.speaker, 'STELLA')
        self.assertEqual(self.codec.render(doc, {}, self.cfg), self.raw)
        value = 'A "quote", a backslash \\ and a newline\nżółw'
        out = self.codec.render(doc, {unit.key: value}, self.cfg)
        self.assertEqual(self.codec.parse(out, self.cfg).units, (replace(unit, source=value),))

    def test_inert_variants(self):
        for source in ['speak(STELLA, "")', 'speak(STELLA, variable)',
                       'other(STELLA, "hello")', 'speak(STELLA, "a"); other()']:
            self.assertFalse(self.codec.parse(fixture([line(source)], variant=FRAME), self.cfg).units)

    def test_no_interpolation_or_rebinding(self):
        doc = self.codec.parse(self.raw, self.cfg)
        unit, = doc.units
        for value in ('[name]', '{jump}', '', '\0'):
            with self.assertRaises(FormatError):
                self.codec.render(doc, {unit.key: value}, self.cfg)
        with self.assertRaises(FormatError):
            self.codec.render(replace(doc, units=(replace(unit, speaker='OTHER'),)), {}, self.cfg)

