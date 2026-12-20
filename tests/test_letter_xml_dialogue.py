import struct
import unittest

from plugins.vn_unity_container.letter_xml_dialogue import LetterXmlDialogue, VARIANT
from plugins.vn_unity_container.simple_textasset import decode
from scriptneko.sdk import FormatError


def native(text):
    name = b'Scene'
    data = text.encode('utf8')
    return (struct.pack('<I', len(name)) + name + bytes(3)
            + struct.pack('<I', len(data)) + data + bytes((-len(data)) % 4))


class LetterXmlDialogueTests(unittest.TestCase):
    def setUp(self):
        self.codec = LetterXmlDialogue()
        self.config = {'variant': VARIANT}

    def test_round_trip_preserves_other_attributes_and_xml_bytes(self):
        scenario = (
            '\ufeff<?xml version="1.0"?>\r\n<VNStageData><items>'
            '<VNItem id="1" name="Émilie" vntext=\'Hello &amp; goodbye\' idx="4" />'
            '<VNItem id="39" vntext="Keep this untouched."/>'
            '</items></VNStageData>'
        )
        raw = native(scenario)
        document = self.codec.parse(raw, self.config)
        unit, = document.units
        self.assertEqual((unit.source, unit.speaker), ('Hello & goodbye', 'Émilie'))
        self.assertEqual(self.codec.render(document, {}, self.config), raw)
        target = 'I said "yes" & it\'s true'
        edited = self.codec.render(document, {unit.key: target}, self.config)
        parsed, = self.codec.parse(edited, self.config).units
        self.assertEqual((parsed.key, parsed.source, parsed.speaker), (unit.key, target, unit.speaker))
        body = decode(edited)
        self.assertEqual(body.bom + body.text.encode('utf8'), scenario.replace(
            'Hello &amp; goodbye', 'I said &quot;yes&quot; &amp; it&apos;s true').encode('utf8'))

    def test_rejects_declarations_and_unqualified_targets(self):
        xml = '<VNStageData><items><VNItem id="1" name="A" vntext="B"/></items></VNStageData>'
        with self.assertRaises(FormatError):
            self.codec.parse(native('<!DOCTYPE VNStageData [<!ENTITY s "test">]>' + xml), self.config)
        document = self.codec.parse(native(xml), self.config)
        with self.assertRaises(FormatError):
            self.codec.render(document, {document.units[0].key: '<control>'}, self.config)
