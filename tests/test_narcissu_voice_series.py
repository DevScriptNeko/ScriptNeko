# SPDX-License-Identifier: GPL-3.0-only
"""No game data is needed to exercise the exact, immutable role index."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from plugins.vn_narcissu_native.series import QualifiedVoiceSeries, _scope
from scriptneko.sdk import Document, FormatError, Unit


class NarcissuVoiceSeriesTests(unittest.TestCase):
    def test_en_qualified_roles_and_shared_channels(self):
        index = _scope('en')
        self.assertEqual(len(index), 3130)
        self.assertEqual(len(set(index.values())), 6)
        for number, name in (
            (43982, 'Himeko Shinohara'), (44042, 'Setsumi Sakura'),
            (45178, 'Setsumi’s Mother'), (55110, 'Himeko Shinohara'),
            (43136, 'Himeko Shinohara'), (43130, 'Setsumi Sakura'),
            (69959, 'Setsumi’s Mother'),
        ):
            self.assertEqual(index[f'line-{number}-control-0'], name)
        self.assertNotIn('line-44758-control-0', index)
        self.assertNotIn('line-59902-control-0', index)
        with self.assertRaises(TypeError):
            index['unexpected'] = 'actor'

    def test_ja_missing_voices_and_reaction_exclusions(self):
        index = _scope('ja')
        self.assertEqual(len(index), 2658)
        self.assertEqual(len(set(index.values())), 6)
        self.assertEqual(index['line-16441-control-1'], '姫子')
        self.assertEqual(index['line-27044-control-1'], 'セツミ')
        self.assertEqual(index['line-9153-control-1'], 'セツミのお母さん')
        self.assertNotIn('line-8310-control-2', index)
        for n in (4204, 4205, 18671, 18672, 22688, 22995, 23003, 27042):
            self.assertNotIn(f'line-{n}-control-1', index)

    def test_missing_target_and_stale_speaker(self):
        codec = QualifiedVoiceSeries()
        cfg = {'source_locale': 'ja'}
        raw = b'synthetic'
        with patch('plugins.vn_narcissu_native.series.CompleteScriptLiterals.parse') as parent:
            parent.return_value = Document('test:source', raw, (), None)
            with self.assertRaises(FormatError):
                codec.parse(raw, cfg)
            units = tuple(Unit(k, 'example', order=i) for i, k in enumerate(_scope('ja')))
            parent.return_value = Document('test:source', raw, units, None)
            doc = codec.parse(raw, cfg)
            stale = replace(doc, units=(replace(doc.units[0], speaker='changed'), *doc.units[1:]))
            with self.assertRaises(FormatError):
                codec.render(stale, {}, cfg)


if __name__ == '__main__':
    unittest.main()
