# SPDX-License-Identifier: GPL-3.0-only
from struct import pack
from unittest import TestCase

from plugins.vn_unity_container.mermaid_speakers import bindings
from plugins.vn_unity_container.mermaid_text import MermaidHazyText, VARIANT, project, split
from plugins.vn_unity_container.simple_textasset import decode
from scriptneko.sdk import FormatError


def field(value):
    data = pack('<I', len(value)) + value
    return data + bytes(-len(data) % 4)


class HazyTextTests(TestCase):
    def setUp(self):
        self.codec = MermaidHazyText()
        self.config = {'variant': VARIANT}

    def test_duplicate_rows_and_native_actor_survive_growth(self):
        text = ('scene_0001,Hello <b>world</b>\r\nscene_0001,Hello <b>world</b>\r\n'
                'scene_0002,Read-only one\r\nscene_0002,Read-only two\r\nopaque,value\r\n')
        raw = field(b'Hazy_Script_EN') + field(b'\xef\xbb\xbf' + text.encode())
        doc = self.codec.parse(project(raw, {'scene_0001': 'Ari'}), self.config)
        self.assertEqual(len(doc.units), 1)
        self.assertEqual(self.codec.render(doc, {}, self.config), doc.raw)
        result = self.codec.render(doc, {'scene_0001': 'Longer <b>translation</b>'}, self.config)
        native, roles = split(result)
        fresh = decode(native, max_script=4 * 1024**2)
        self.assertEqual(fresh.text.count('Longer <b>translation</b>'), 2)
        self.assertIn('scene_0002,Read-only one\r\nscene_0002,Read-only two\r\n', fresh.text)
        self.assertEqual(roles, {'scene_0001': 'Ari'})
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'scene_0001': 'Lost controls'}, self.config)

    def test_speaker_scope_clears_at_native_label_or_branch(self):
        prefix = ('1.adv.talker(id=owned,name="Original",txtid=native_name)\n'
                  '2.ui.openAdvText(WindowMessage:owned|txtid=scene_0001)\n')
        following = ('3.lbl.Branch\n4.ui.openAdvText(WindowMessage:owned|txtid=scene_0002)\n')
        self.assertEqual(bindings([prefix + following], {'native_name': 'Ari'}), {'scene_0001': 'Ari'})
        self.assertEqual(bindings([prefix, '1.ui.openAdvText(WindowMessage:owned|txtid=scene_0001)'], {}), {})
