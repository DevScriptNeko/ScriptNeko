"""Regression checks for native NORCO speaker and duplicate-table preservation."""
import csv
from io import StringIO
from struct import pack
from unittest import TestCase

from plugins.vn_unity_container.norco_yarn import CONFIG, NorcoYarn
from plugins.vn_unity_container.simple_textasset import decode
from plugins.vn_unity_container.yarn_bundle import pack as bundle, unpack
from scriptneko.sdk import FormatError


def native(name, records):
    out = StringIO(newline='')
    writer = csv.writer(out, lineterminator='\r\n')
    writer.writerow(['id', 'text', 'file', 'node', 'lineNumber'])
    writer.writerows(records)
    result = bytearray()
    for field in (name.encode(), b'\xef\xbb\xbf' + out.getvalue().encode()):
        result.extend(pack('<I', len(field)))
        result.extend(field)
        result.extend(bytes((-len(result)) % 4))
    return bytes(result)


class NorcoYarnTests(TestCase):
    def setUp(self):
        self.codec = NorcoYarn()
        records = [
            ['line:editable', 'Aki: <i>Hello, friend.</i>', 'scene', 'Node', '1'],
            ['line:conflict', 'Aki: First version.', 'scene', 'Node', '2'],
            ['line:021413d', 'Aki: Shared external identity.', 'scene', 'Node', '3'],
            ['line:opaque', 'Aki: [unqualified command]', 'scene', 'Node', '4'],
        ]
        other = [list(row) for row in records]
        other[1][1] = 'Aki: A different version.'
        self.raw = bundle((('object-000001', native('table1', records)),
                           ('object-000002', native('table2', other))))

    def test_updates_both_native_copies_and_preserves_speaker_control_and_bom(self):
        doc = self.codec.parse(self.raw, CONFIG)
        self.assertEqual([(u.key, u.speaker) for u in doc.units], [('line:editable', 'Aki')])
        self.assertEqual(self.codec.render(doc, {}, CONFIG), self.raw)
        changed = self.codec.render(doc, {'line:editable': '<i>Hi, good friend.</i>'}, CONFIG)
        for (_, before), (_, after) in zip(unpack(self.raw), unpack(changed), strict=True):
            first, second = decode(before), decode(after)
            self.assertEqual(second.bom, first.bom)
            self.assertEqual(second.prefix, first.prefix)
            self.assertEqual(second.text, first.text.replace('Aki: <i>Hello, friend.</i>',
                                                             'Aki: <i>Hi, good friend.</i>'))
        self.assertEqual(self.codec.parse(changed, CONFIG).units[0].speaker, 'Aki')

    def test_conflicting_and_cross_scene_ids_are_not_writable(self):
        doc = self.codec.parse(self.raw, CONFIG)
        self.assertEqual(doc.state.protected, 3)
        for key in ('line:conflict', 'line:021413d', 'line:opaque'):
            with self.assertRaises(FormatError):
                self.codec.render(doc, {key: 'Changed'}, CONFIG)

    def test_rejects_injected_speaker_and_control_change(self):
        doc = self.codec.parse(self.raw, CONFIG)
        for target in ('Other: New text', 'Plain text without formatting', '<i>Hi.</i><color=red>Injected</color>'):
            with self.assertRaises(FormatError):
                self.codec.render(doc, {'line:editable': target}, CONFIG)
