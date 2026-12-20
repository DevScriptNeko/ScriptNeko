"""Characterization of hook matching, independent of accounts and HTTP guards."""
import unittest
from unittest.mock import Mock, patch

from scriptneko.domain import hook_matching as matching
from scriptneko.services.hook_lookup import HookLookup


def pair(source, target, file='a', order=0):
    return dict(id=order+1, file_key=file, unit_order=order, source_text=source, target_text=target)


class HookMatchingTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.changed = Mock()
        self.loader = Mock(side_effect=lambda folder: list(self.rows))
        self.service=HookLookup(self.loader,self.changed)

    def lookup(self, text, folder='Fixture'):
        return self.service.translate(folder,text)

    def test_nfkc_controls_spaces_source_and_target(self):
        self.rows=[pair('Hello world!', 'Witaj świecie!')]
        for text in ('Ｈｅｌｌｏ\x01 world!\n', 'Witaj\tświecie!'):
            self.assertEqual(self.lookup(text), dict(success=True,result='Witaj świecie!',match='exact',similarity=1.0))
        self.changed.assert_called_once_with('Fixture')
        self.loader.assert_called_once_with('Fixture')

    def test_ascii_threshold_and_fuzzy(self):
        self.rows=[pair('café weather', 'Pogoda'), pair('abcd', 'Nie dopasuj')]
        result=self.lookup('caf weather')
        self.assertEqual((result['result'],result['similarity']),('Pogoda',.99))
        self.assertEqual(self.lookup('日本語abcd日本語')['match'],'none')
        self.assertEqual(self.lookup('café weathar')['match'],'fuzzy')

    def test_miss_empty_and_noise_do_not_advance_cursor(self):
        self.rows=[pair('First sentence', 'Pierwsze zdanie')]
        self.lookup('First sentence')
        for text in ('', ' \n', '完全不同的文字', '\x01'):
            self.assertEqual(self.lookup(text),dict(success=True,result=text,match='none'))
        self.changed.assert_called_once()

    def test_duplicate_uses_history_then_distance_and_does_not_cross_file(self):
        self.rows=[pair('Yes', 'A tak', order=0), pair('Unique introduction', 'Wstęp', order=1),
                   pair('Yes', 'B tak', order=2), pair('Different line', 'Inne', file='b', order=3),
                   pair('Yes', 'C tak', file='b', order=4)]
        self.assertEqual(self.lookup('Yes')['result'],'A tak')
        self.lookup('Unique introduction')
        self.assertEqual(self.lookup('Yes')['result'],'B tak')
        self.lookup('Different line')
        self.assertEqual(self.lookup('Yes')['result'],'C tak')
        self.rows=[pair('Start', 'Początek', file='a', order=0), pair('Yes','A',file='b',order=1),
                   pair('Unrelated','Inny',file='c',order=2),pair('Start','Początek',file='c',order=3),
                   pair('Yes','B',file='c',order=4)]
        self.service.invalidate('Fixture')
        self.lookup('Start')
        self.assertEqual(self.lookup('Yes')['result'],'B')

    def test_cache_invalidation_and_project_isolation(self):
        self.rows=[pair('Hello','Cześć')]
        self.lookup('Hello');self.lookup('Hello','Other')
        self.rows=[pair('Hello','Witaj')]
        self.assertEqual(self.lookup('Hello')['result'],'Cześć')
        self.service.invalidate('Fixture')
        self.assertEqual(self.lookup('Hello')['result'],'Witaj')
        self.assertEqual(self.lookup('Hello','Other')['result'],'Cześć')
        self.assertEqual(self.loader.call_count,3)

    def test_fuzzy_shortlist_limits_distance_calculations(self):
        self.rows=[pair(f'Long sentence number {i:05d}',f'Tłumaczenie {i:05d}',order=i) for i in range(3000)]
        with patch.object(matching,'_similarity',wraps=matching._similarity) as distance:
            self.lookup('Long sentence nember 00005')
        self.assertGreater(distance.call_count,0)
        self.assertLessEqual(distance.call_count,240*4)


if __name__=='__main__':unittest.main()
