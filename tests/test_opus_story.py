import json
import struct
import unittest

from plugins.vn_unity_container.opus_story import LINES_VARIANT, OpusStoryEnglish, PROJECTION, VARIANT
from plugins.vn_unity_container.simple_textasset import decode
from scriptneko.sdk import FormatError

UID = '3032db7b-8198-41ab-9ddf-48bf7b4d3bee'


def field(body):
    return struct.pack('<I', len(body)) + body + bytes((-len(body)) % 4)


def fixture(*, duplicate=False, english='Hello'):
    fields = {f'{key}_{lang}': '' for key in ('Text', 'Speech') for lang in ('CHS', 'CHT', 'EN', 'JP')}
    fields.update(Text_EN=english, Text_JP='原文')
    row = {'uid': UID, 'fields': fields}
    body = json.dumps([row, row] if duplicate else [row], ensure_ascii=False, indent=2).encode('utf8')
    return field(b'StoryLocalization') + field(body)


class OpusStoryTest(unittest.TestCase):
    config = {'variant': VARIANT}

    def test_native_edit_preserves_other_fields_and_speaker_envelope(self):
        names = json.dumps({UID: 'Actor_Avery'}).encode('utf8')
        envelope = PROJECTION + len(names).to_bytes(4, 'little') + names
        data = envelope + fixture()
        codec = OpusStoryEnglish()
        doc = codec.parse(data, self.config)
        self.assertEqual(doc.units[0].speaker, 'Actor_Avery')
        self.assertEqual(codec.render(doc, {}, self.config), data)
        edited = codec.render(doc, {UID: 'Cześć, "Avery"!'}, self.config)
        self.assertTrue(edited.startswith(envelope))
        new = codec.parse(edited, self.config)
        self.assertEqual((new.units[0].source, new.units[0].speaker), ('Cześć, "Avery"!', 'Actor_Avery'))
        old_body = decode(data[len(envelope):]).text
        new_body = decode(edited[len(envelope):]).text
        self.assertEqual(new_body, old_body.replace('"Hello"', json.dumps('Cześć, "Avery"!', ensure_ascii=False)))

    def test_exact_line_breaks_in_opt_in_variant(self):
        codec = OpusStoryEnglish()
        raw = fixture(english='First\r\nSecond\nThird')
        self.assertEqual(codec.parse(raw, self.config).units, ())
        config = {'variant': LINES_VARIANT}
        self.assertIsNone(codec.validate_config(config))
        doc = codec.parse(raw, config)
        result = codec.render(doc, {UID: 'One\r\nTwo\nThree'}, config)
        self.assertEqual(codec.parse(result, config).units[0].source, 'One\r\nTwo\nThree')
        with self.assertRaises(FormatError):
            codec.render(doc, {UID: 'One\nTwo\nThree'}, config)

    def test_duplicate_rows_and_control_edits_are_refused(self):
        codec = OpusStoryEnglish()
        with self.assertRaises(FormatError):
            codec.parse(fixture(duplicate=True), self.config)
        doc = codec.parse(fixture(), self.config)
        with self.assertRaises(FormatError):
            codec.render(doc, {UID: '<invalid>'}, self.config)
