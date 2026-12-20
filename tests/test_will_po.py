# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from json import dumps
from struct import pack
from unittest import TestCase

from plugins.vn_unity_container.will_po import WillPo, VARIANT, PROJECTION
from plugins.vn_unity_container.simple_textasset import decode
from scriptneko.sdk import FormatError


def native(text):
    result = b''
    for field in (b'strings.po', b'\xef\xbb\xbf'+text.encode()):
        result += pack('<I', len(field)) + field
        result += bytes(-len(result) % 4)
    return result


def entry(key, value):
    return f'msgctxt "{key}"\r\nmsgid "opaque source"\r\nmsgstr "{value}"\r\n\r\n'


class WillPoTests(TestCase):
    def setUp(self):
        self.codec = WillPo()
        self.config = {'variant': VARIANT}
        self.text = ('msgid ""\r\nmsgstr ""\r\n"Owned synthetic header\\n"\r\n\r\n'
                     + entry('STRINGS.DIALOG.CONTENT.OWNED', 'A "quoted" [wait]line\\nNext')
                     + entry('STRINGS.FONT.SIZE', '16')
                     + entry('STRINGS.BASICDATA.CONFIG.SPEED', '0.2')
                     + entry('STRINGS.UI.OWNED', 'Click here'))
        self.raw = native(self.text)

    def test_inner_quotes_and_technical_values_are_preserved(self):
        doc = self.codec.parse(self.raw, self.config)
        self.assertEqual(len(doc.units), 2)
        self.assertEqual(doc.units[0].source, 'A "quoted" [wait]line\nNext')
        self.assertEqual(self.codec.render(doc, {}, self.config), self.raw)
        self.assertEqual(self.codec.render(doc, {doc.units[0].key: doc.units[0].source}, self.config), self.raw)

    def test_growing_target_preserves_opaque_fields_and_native_bom(self):
        doc = self.codec.parse(self.raw, self.config)
        text = 'A longer "owned" [wait]target\nNext'
        changed = self.codec.render(doc, {doc.units[0].key: text}, self.config)
        after = self.codec.parse(changed, self.config)
        self.assertEqual(after.units[0].source, text)
        self.assertEqual(after.units[1], doc.units[1])
        self.assertEqual(decode(changed).bom, b'\xef\xbb\xbf')
        self.assertIn(entry('STRINGS.FONT.SIZE', '16'), decode(changed).text)
        self.assertIn(entry('STRINGS.BASICDATA.CONFIG.SPEED', '0.2'), decode(changed).text)

    def test_contextual_speaker_projection_is_immutable(self):
        metadata = dumps({'STRINGS.DIALOG.CONTENT.OWNED': 'owned_actor'}).encode()
        prefix = PROJECTION + pack('<I', len(metadata)) + metadata
        doc = self.codec.parse(prefix+self.raw, self.config)
        self.assertEqual(doc.units[0].speaker, 'owned_actor')
        changed = self.codec.render(doc, {doc.units[0].key: 'Another [wait]line'}, self.config)
        self.assertTrue(changed.startswith(prefix))
        with self.assertRaises(FormatError):
            self.codec.render(replace(doc, units=(replace(doc.units[0], speaker='other'),*doc.units[1:])), {}, self.config)

    def test_inline_control_changes_and_unknown_contexts_are_rejected(self):
        doc = self.codec.parse(self.raw, self.config)
        for target in ('Lost native control', '[wait]Injected [new]control', '\0'):
            with self.assertRaises(FormatError):
                self.codec.render(doc, {doc.units[0].key: target}, self.config)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'unknown': 'No'}, self.config)

    def test_malformed_original_continuation_is_opaque(self):
        malformed = entry('STRINGS.DIALOG.CONTENT.BROKEN', 'First').replace('\r\n\r\n', '\r\n"missing closing quote\r\n\r\n')
        raw = native(malformed + entry('STRINGS.UI.OWNED', 'Known'))
        doc = self.codec.parse(raw, self.config)
        self.assertEqual([u.key for u in doc.units], ['STRINGS.UI.OWNED'])
        changed = self.codec.render(doc, {'STRINGS.UI.OWNED': 'Edited'}, self.config)
        self.assertIn(malformed, decode(changed).text)

    def test_duplicate_contexts_unknown_escape_and_absent_role_are_rejected(self):
        duplicate = native(entry('STRINGS.UI.OWNED','a')+entry('STRINGS.UI.OWNED','b'))
        with self.assertRaises(FormatError):
            self.codec.parse(duplicate, self.config)
        with self.assertRaises(FormatError):
            self.codec.parse(native(entry('STRINGS.UI.OWNED','unknown\\x')), self.config)
        metadata = dumps({'STRINGS.UI.ABSENT': 'owned'}).encode()
        with self.assertRaises(FormatError):
            self.codec.parse(PROJECTION+pack('<I',len(metadata))+metadata+self.raw,self.config)
