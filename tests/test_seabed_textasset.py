import struct
import unittest

from plugins.vn_kirikiri.seabed_textasset import BRANCHES, SeaBedKagTextAsset, VARIANT


def field(value):
    return struct.pack('<I', len(value)) + value + bytes((-len(value)) % 4)


def native(text):
    return field(b'chapter_test') + field(b'\xff\xfe' + text.encode('utf-16-le'))


class SeaBedTextAssetTest(unittest.TestCase):
    def test_exact_language_branch_keeps_other_languages_and_commands(self):
        original = '\r\n'.join((BRANCHES[0], '[「]Hello.[」][lr]', BRANCHES[1], 'Other 1[lr]',
                               BRANCHES[2], 'Other 2[lr]', BRANCHES[3], 'Other 3[lr]', BRANCHES[4],
                               'Other 4[lr]', BRANCHES[5], 'Excluded[lr]', ''))
        codec = SeaBedKagTextAsset()
        config = {'variant': VARIANT}
        raw = native(original)
        doc = codec.parse(raw, config)
        unit, = doc.units
        self.assertEqual(unit.source, 'Hello.')
        self.assertIsNone(unit.speaker)
        self.assertEqual(codec.render(doc, {}, config), raw)
        output = codec.render(doc, {unit.key: 'Replacement.'}, config)
        self.assertEqual(output, native(original.replace('Hello.', 'Replacement.')))

    def test_unknown_branch_does_not_select_text(self):
        original = '\n'.join((BRANCHES[0], 'Hello.', '[elsif exp="unqualified"]', 'Other', BRANCHES[-1]))
        doc = SeaBedKagTextAsset().parse(native(original), {'variant': VARIANT})
        self.assertEqual(doc.units, ())
