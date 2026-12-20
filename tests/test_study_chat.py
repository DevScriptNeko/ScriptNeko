# SPDX-License-Identifier: GPL-3.0-only
"""Redistributable synthetic chat fixtures. No game files required."""
import unittest
from scriptneko.sdk import FormatError
from plugins.vn_entis_plain.xscript import VARIANT
from plugins.vn_study_messages.plugin import Chat

CFG={'variant':VARIANT,'language':'EN'}
OPEN='<open_line_msg @l="17" fade="45" title_EN="Room &amp; Hall" title_JA="JA" title_ZHTW="TW" type="0"/>'
LABEL='<line_img @l="18" image="sample" myself="0" name_EN="River" name_JA="JP" name_ZHTW="TC"/>'
MENU='<menu goto="test" text="default" text_EN="Start" text_JA="Japanese" text_ZHTW="Chinese"/>'

def fixture(*rows):
    return '\r\n'.join(('<?xml version="1.0" encoding="utf-8"?>','<xscript>',*rows,'</xscript>')).encode('utf8')

class ChatCases(unittest.TestCase):
    def test_roundtrip(self):
        codec=Chat()
        raw=fixture(OPEN,MENU,LABEL)
        doc=codec.parse(raw,CFG)
        self.assertEqual([u.key for u in doc.units],['chat-title-0001','msg-000001','chat-name-0002'])
        self.assertEqual(codec.render(doc,{},CFG),raw)
        changed=codec.render(doc,{'chat-title-0001':'Nowy <test>', 'chat-name-0002':'Łódź'},CFG)
        self.assertIn(b'Nowy&#32;&lt;test&gt;',changed)
        self.assertIn(b'image="sample" myself="0"',changed)
        self.assertEqual([u.source for u in codec.parse(changed,CFG).units],['Nowy <test>','Start','Łódź'])
        for lang in ('JA','ZHTW'):
            cfg=dict(CFG,language=lang)
            self.assertEqual(codec.parse(changed,cfg).units,codec.parse(raw,cfg).units)

    def test_unqualified(self):
        codec=Chat()
        doc=codec.parse(fixture('<!--',OPEN,'-->','<![CDATA[',LABEL,']]>'),CFG)
        self.assertFalse(doc.units)
        with self.assertRaises(FormatError):codec.parse(fixture(OPEN.replace('type=', 'extra="X" type=')),CFG)
        with self.assertRaises(FormatError):codec.render(codec.parse(fixture(LABEL),CFG),{'chat-name-0001':'\\x78'},CFG)
