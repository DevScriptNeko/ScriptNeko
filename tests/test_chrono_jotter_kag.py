import unittest
from plugins.vn_kirikiri.chrono_jotter import ChronoJotterKag, VARIANT


class ChronoSpeakerTest(unittest.TestCase):
    def test_adjacent_speaker_identifiers_survive_native_edit(self):
        cfg = {'variant': VARIANT, 'encoding': 'utf-16-le'}
        codec = ChronoJotterKag()
        text = '@ibuki face="a"\r\nOne[lr]Two[w]\r\n*next\r\nUnassigned[w]\r\n'
        raw = b'\xff\xfe' + text.encode('utf-16-le')
        doc = codec.parse(raw, cfg)
        self.assertEqual([unit.speaker for unit in doc.units], ['ibuki', 'ibuki', None])
        self.assertEqual(codec.render(doc, {}, cfg), raw)
        edited = codec.render(doc, {doc.units[0].key: 'Replacement'}, cfg)
        fresh = codec.parse(edited, cfg)
        self.assertEqual(fresh.units[0].source, 'Replacement')
        self.assertEqual(fresh.units[0].speaker, 'ibuki')

    def test_does_not_assign_conditionally_selected_speaker(self):
        codec = ChronoJotterKag()
        cfg = {'variant': VARIANT, 'encoding': 'utf-16-le'}
        raw = '@ibuki cond="unknown"\nUnassigned[w]\n'.encode('utf-16-le')
        unit, = codec.parse(raw, cfg).units
        self.assertIsNone(unit.speaker)
