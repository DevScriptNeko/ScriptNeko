import unittest

from scriptneko.sdk import FormatError
from plugins.vn_kirikiri.seven_days import CONDITION, SevenDaysEnglish, VARIANT


def native(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


class SevenDaysEnglishTest(unittest.TestCase):
    def setUp(self):
        self.codec = SevenDaysEnglish()
        self.config = {'variant': VARIANT}

    def test_combined_branch_preserves_source_speaker_and_commands(self):
        raw = native(
            f'[ps n=Alice v="voice_1"]\r\n{CONDITION}\r\n'
            '[「]Hello.[」][c]\r\n[else]\r\nOriginal Japanese slot.[c]\r\n[endif]\r\n'
        )
        doc = self.codec.parse(raw, self.config)
        unit, = doc.units
        self.assertEqual((unit.source, unit.speaker), ('Hello.', 'Alice'))
        self.assertEqual(self.codec.render(doc, {}, self.config), raw)
        changed = self.codec.render(doc, {unit.key: 'Good morning.'}, self.config)
        self.assertEqual(changed, raw.replace('Hello.'.encode('utf-16-le'), 'Good morning.'.encode('utf-16-le')))
        self.assertEqual(self.codec.parse(changed, self.config).units[0].speaker, 'Alice')
        for target in ('[eval exp=example]', '@jump', ';comment', '*label', 'new\nline'):
            with self.subTest(target=target), self.assertRaises(FormatError):
                self.codec.render(doc, {unit.key: target}, self.config)

    def test_skips_unknown_controls_and_keeps_narration_unassigned(self):
        raw = native(
            f'{CONDITION}\nScript[unknown] body[c]\n[else]\nOther[c]\n[endif]\n'
            f'{CONDITION}\nNarration[c]\n[else]\nOther[c]\n[endif]\n'
        )
        unit, = self.codec.parse(raw, self.config).units
        self.assertEqual((unit.source, unit.speaker), ('Narration', None))
