# SPDX-License-Identifier: GPL-3.0-only
import struct
import unittest

from plugins.vn_renpy_container.compiled import CompiledRpycLiterals, FRAMED_VARIANT, RPC2_VARIANT
from plugins.vn_renpy_container.compiled_graph import parse_framed
from scriptneko.sdk import Cancellation, FormatError
from tests.test_rewrite_rpyc import fixture


def word(value):
    data = value.encode('utf8')
    return bytes([140, len(data)]) + data


def frame(raw):
    return b'\x95' + struct.pack('<Q', len(raw)) + raw


def say(value):
    cls = word('renpy.ast') + word('Say') + b'\x93'
    return cls + b')\x81N}(' + word('who') + word('star') + word('what') + word(value) + b'u\x86b'


class FramedTests(unittest.TestCase):
    def test_multi_frame(self):
        meta = b'}(' + word('version') + b'J' + struct.pack('<i', 5003000) + word('key') + word('unlocked') + b'u'
        raw = b'\x80\x05' + frame(meta + b'](' + say('one')) + frame(say('two') + b'e\x86.')
        data = fixture([], variant=FRAMED_VARIANT, inner=raw)
        codec = CompiledRpycLiterals()
        cfg = {'variant': FRAMED_VARIANT}
        with self.assertRaises(FormatError):
            codec.parse(data, {'variant': RPC2_VARIANT})
        doc = codec.parse(data, cfg)
        self.assertEqual(len(doc.units), 2)
        self.assertEqual(codec.render(doc, {}, cfg), data)
        values = ['A' * 300, 'żółć']
        result = codec.render(doc, dict(zip([u.key for u in doc.units], values)), cfg)
        self.assertEqual([u.source for u in codec.parse(result, cfg).units], values)

    def test_invalid_framing(self):
        for body in (frame(b'\x8c') + b'\x01x.', frame(frame(b'N.')), b'\x95' + b'\xff'*8 + b'N.',
                     frame(b'\x93.'), frame(b'\x94.'), frame(b'\x8f(Ne.')):
            with self.assertRaises(FormatError):
                parse_framed(b'\x80\x05' + body, Cancellation())

