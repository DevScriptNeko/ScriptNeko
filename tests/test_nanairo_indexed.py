# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic MES and AKB coverage without game files."""
import struct
import unittest
from io import BytesIO

from plugins.vn_nana_named import indexed, layers
from plugins.vn_silky_nana import plugin as base
from scriptneko.adapters.game_library_profile_selection import superseded_selections


def number(code, value):
    return struct.pack('>BI', code, value)


def scenario(a=b'Hi', b=b'There'):
    first = number(25, 0) + b'\x0b%' + a + b'%\0'
    offset = len(first) + 10
    second = number(25, 1) + b'\x0b' + b + b'\0' + number(20, 0)
    return (struct.pack('<5I', 2, 1, 0, offset, offset) + first
            + number(21, offset) + number(26, 0) + second)


def archive(data):
    return struct.pack('<IBB',14,1,65)+struct.pack('>III',len(data),len(data),18)+data


class NanairoTests(unittest.TestCase):
    def test_choice_forward_and_backward_destinations(self):
        codec = indexed.IndexedScenario()
        doc = codec.parse(scenario(), indexed.MES)
        first, second = doc.units
        self.assertEqual((first.source,second.source), ('Hi','There'))
        data = codec.render(doc,{first.key:'A longer line',second.key:'B'},indexed.MES)
        self.assertEqual(data, scenario(b'A longer line',b'B'))
        self.assertEqual(codec.render(codec.parse(data,indexed.MES),
                                      {u.key:u.source for u in doc.units},indexed.MES),scenario())
        for unsafe in ('%', '@', 'a\0b', ' ', 'a'*2049, 'ł'):
            with self.assertRaises(base.FormatError):
                codec.render(doc,{first.key:unsafe},indexed.MES)

    def test_rejects_jumps_inside_text_and_bad_indexes(self):
        codec = indexed.IndexedScenario()
        for bad in (scenario()[:-1], scenario()[:-4]+struct.pack('>I',7),
                    scenario()[:16]+bytes(4)+scenario()[20:], scenario()+b'\x99'):
            with self.assertRaises(base.FormatError):
                codec.parse(bad,indexed.MES)

    def test_rebuild_refuses_control_changes(self):
        codec = layers.IndexedArchive()
        source = BytesIO(archive(scenario()))
        idx = codec.inspect(source,base.ARC)
        changed = scenario(b'Some more text')
        output = BytesIO()
        codec.rebuild(source,idx,{'entry-0000':BytesIO(changed)},output,base.ARC)
        recovered = BytesIO()
        codec.read_member(output,codec.inspect(output,base.ARC),'entry-0000',recovered,base.ARC)
        self.assertEqual(recovered.getvalue(),changed)
        with self.assertRaises(base.GameAssetError):
            codec.rebuild(source,idx,{'entry-0000':BytesIO(changed+b'\0')},BytesIO(),base.ARC)

    def test_fills_and_reserved_plane(self):
        codec = layers.Layer()
        raw = struct.pack('<4sHHIIiiii',b'AKB ',1280,720,0xc00000ff,0xffffffff,0,0,0,0)
        doc = codec.decode(raw,base.AKB)
        uniform = b'\x13\x21\x19\xff'*(1280*720)
        png = base.encode_rgba_png(1280,720,uniform)
        self.assertEqual(codec.encode(doc,{'rect':png},base.AKB), raw[:12]+b'\x19\x21\x13'+raw[15:])
        with self.assertRaises(base.GameAssetError):
            codec.encode(doc,{'rect':base.encode_rgba_png(1280,720,b'\x08'+uniform[1:])},base.AKB)
        pad = bytes(range(256))*3600
        raw = struct.pack('<4sHHIIiiii',b'AKB ',1280,720,0,0,0,0,1280,720)+base.pack(pad*4)
        edited = codec.encode(codec.decode(raw,base.AKB),{'rect':png},base.AKB)
        self.assertEqual(base.unpack(edited[32:],len(pad)*4)[3::4],(pad*4)[3::4])
        self.assertEqual(base.decode_png_rgba(codec.decode(edited,base.AKB).frames[0].png)[2],uniform)

    def test_only_explicit_continuations_keep_the_label(self):
        from unittest.mock import patch
        codec = indexed.IndexedScenario()
        lines = (number(25, 0) + b'\x0bOne%Two\x81\x40Here\0\x1c\0\x0bThree\0'
                 + b'\x01\x0bFour\0')
        raw = struct.pack('<4I', 2, 0, 0, len(lines)) + lines + number(25, 1) + b'\x0bFive\0'
        with patch.object(indexed, 'speaker_of', side_effect=['Label', None]):
            doc = codec.parse(raw, indexed.MES)
        self.assertEqual([(u.source, u.speaker) for u in doc.units],
                         [('One', 'Label'), ('Two', 'Label'), ('Here', 'Label'),
                          ('Three', 'Label'), ('Four', None), ('Five', None)])
        doc = codec.parse(raw, indexed.MES)
        data = codec.render(doc, {doc.units[1].key: 'A new value'}, indexed.MES)
        self.assertIn(b'One%A new value\x81\x40Here\0', data)
        self.assertEqual(len(codec.parse(data, indexed.MES).units), 6)

    def test_legacy_fallback(self):
        pins = frozenset({('script.arc','a'),('layer.arc','b')})
        a = ('profile_nanairo_en:steam-751450-english-art','1.0.0','',pins)
        b = ('profile_nanairo_named:steam-751450-indexed-en','1.1.0','',pins)
        self.assertEqual(superseded_selections({'a':a,'b':b},{}),{'a'})
        self.assertFalse(superseded_selections({'a':a},{}))
        self.assertFalse(superseded_selections({'a':a,'b':(*b[:2],'elsewhere',pins)},{}))
        self.assertFalse(superseded_selections({'a':a,'b':(*b[:3],frozenset())},{}))
