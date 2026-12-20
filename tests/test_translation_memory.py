"""TM regressions against a disposable database; never opens production data."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.persistence.translation_memory import MemoryWork, MemoryRepository
from scriptneko.services.translation_memory import TranslationMemory
from scriptneko.services.edits import Actor, EditError
from memory_fixture import seed_memory


class TranslationMemoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name, 'tm.db')
        migrate(self.path)
        self.memory = TranslationMemory(partial(MemoryWork, self.path))
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'fixture','unused','admin')")
        with ProjectsUnitOfWork(self.path, write=True) as work:
            self.projects = {name: work.projects.create({'folder': name, 'templates': []}).id for name in ('Island', 'Other', 'Empty')}
            work.commit()

    def save(self, source, target='Tłumaczenie', project='Island'):
        seed_memory(project, source, target, path=self.path)

    def suggest(self, folder, source, limit=5):
        return self.memory.suggest(Actor(1), self.projects[folder], {'source': source, 'limit': limit})['suggestions']

    def test_reported_island_false_positive(self):
        for _ in range(4):
            self.save('Is something about to happen?', 'Co jutro się wydarzy?')
        self.assertEqual(self.suggest('Island', '"It\'s scorching out here..."'), [])

    def test_exact_short_text_and_punctuation(self):
        for text in ('No', '...', 'あ'):
            self.save(text)
            result = self.suggest('Island', text)
            self.assertEqual(result[0]['match_type'], 'exact')
            self.assertEqual(result[0]['similarity'], 1)

    def test_close_variant_is_fuzzy_not_semantically_certified(self):
        self.save('"It\'s scorching out here..."')
        result = self.suggest('Island', '"It\'s scorching out there..."')[0]
        self.assertEqual(result['match_type'], 'fuzzy')
        self.assertGreaterEqual(result['similarity'], .8)
        self.assertLess(result['similarity'], 1)
        self.assertEqual(result['source_text'], '"It\'s scorching out here..."')

    def test_normalized_match_preserves_punctuation(self):
        self.save('Hello there!')
        normalized = self.suggest('Island', '  HELLO   THERE! ')[0]
        self.assertEqual(normalized['match_type'], 'normalized')
        punctuated = self.suggest('Island', 'Hello there?')[0]
        self.assertEqual(punctuated['match_type'], 'fuzzy')

    def test_unicode_and_no_fuzzy_short_utterances(self):
        self.save('Café')
        self.assertEqual(self.suggest('Island', 'Cafe\u0301')[0]['match_type'], 'normalized')
        self.assertEqual(self.suggest('Island', 'Cafe'), [])

    def test_long_text_keeps_tail_and_common_letters(self):
        source = 'We walked towards the village along the quiet path. ' * 8
        self.save(source + 'The door was open.', 'Otwarte')
        self.save(source + 'The door was closed.', 'Zamknięte')
        self.assertEqual(self.suggest('Island', source + 'The door was closed.')[0]['target_text'], 'Zamknięte')
        result = self.suggest('Island', source + 'The door was locked.')
        self.assertTrue(result)
        self.assertTrue(all(r['similarity'] >= .8 for r in result))

    def test_project_isolation_and_exact_priority(self):
        self.save('Hello there!', 'Island')
        self.save('Hello there!', 'Other', project='Other')
        self.save('Hello there?', 'Fuzzy')
        result = self.suggest('Island', 'Hello there!')
        self.assertEqual([r['target_text'] for r in result], ['Island'])
        self.assertEqual(self.suggest('Empty', 'Hello there!'), [])

    def test_cache_tracks_new_entries_and_updates_without_double_count(self):
        self.save('Hello there!', 'First')
        self.suggest('Island', 'Hello there?')  # builds fuzzy index
        self.save('Hello there!', 'Second')
        self.save('Welcome back!', 'Welcome')
        result = self.suggest('Island', 'HELLO THERE!')[0]
        self.assertEqual((result['target_text'], result['usage_count']), ('Second', 2))
        self.assertEqual(self.suggest('Island', 'WELCOME BACK!')[0]['usage_count'], 1)

    def test_concurrent_saves_publish_committed_state(self):
        self.suggest('Island', 'Hello there?')
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda n: self.save('Hello there!', str(n)), range(24)))
        exact = self.suggest('Island', 'Hello there!')[0]
        cached = self.suggest('Island', 'HELLO THERE!')[0]
        self.assertEqual(exact['usage_count'], 24)
        self.assertEqual((exact['target_text'], exact['usage_count']), (cached['target_text'], cached['usage_count']))

    def test_empty_inputs_limits_and_result_copies(self):
        self.save('   ', 'Target'); self.save('Source', '\n ')
        for text in ('', '  '):
            self.assertEqual(self.suggest('Island', text), [])
        self.save('Hello there!')
        with self.assertRaises(EditError):
            self.suggest('Island', 'Hello there!', limit=0)
        result = self.suggest('Island', 'HELLO THERE!')
        result[0]['target_text'] = 'Mutated'
        self.assertEqual(self.suggest('Island', 'HELLO THERE!')[0]['target_text'], 'Tłumaczenie')

    def test_generation_tracks_external_delete_and_rollback(self):
        self.save('Hello there!', 'First')
        self.suggest('Island', 'HELLO THERE!')
        with connect(self.path) as conn:
            conn.execute('DELETE FROM translator_translation_memory WHERE project_id=?', (self.projects['Island'],))
            conn.rollback()
        self.assertEqual(self.suggest('Island', 'HELLO THERE!')[0]['target_text'], 'First')
        with connect(self.path) as conn:
            conn.execute('DELETE FROM translator_translation_memory WHERE project_id=?', (self.projects['Island'],))
        self.assertEqual(self.suggest('Island', 'HELLO THERE!'), [])

    def test_exact_lookup_avoids_index_and_unchanged_generation_reuses_it(self):
        self.save('Hello there!')
        with patch.object(MemoryRepository, 'rows', side_effect=AssertionError('unneeded index')):
            self.assertEqual(self.suggest('Island', 'Hello there!')[0]['match_type'], 'exact')
        self.suggest('Island', 'HELLO THERE!')
        with patch.object(MemoryRepository, 'rows', side_effect=AssertionError('unneeded rebuild')):
            self.assertEqual(self.suggest('Island', 'HELLO THERE!')[0]['match_type'], 'normalized')

    def test_index_and_generation_share_snapshot_during_external_commit(self):
        self.save('Hello there!', 'Before')
        original = MemoryRepository.rows

        def concurrent_commit(repo, project_id, context):
            self.save('Hello there!', 'After')
            return original(repo, project_id, context)

        with patch.object(MemoryRepository, 'rows', concurrent_commit):
            self.assertEqual(self.suggest('Island', 'HELLO THERE!')[0]['target_text'], 'Before')
        self.assertEqual(self.suggest('Island', 'HELLO THERE!')[0]['target_text'], 'After')

    def test_ranking_limits_and_concurrent_read_results_are_independent(self):
        for text in ('Hello There!', 'HELLO there!', 'hello there!'):
            self.save(text, text)
        self.save('hello there!', 'Preferred')
        result = self.suggest('Island', '  Hello there! ', limit=2)
        self.assertEqual([r['target_text'] for r in result], ['Preferred', 'HELLO there!'])
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: self.suggest('Island', '  Hello there! '), range(24)))
        results[0][0]['target_text'] = 'changed'
        self.assertTrue(all(r[0]['target_text'] == 'Preferred' for r in results[1:]))

    def test_retired_project_does_not_expose_cached_memory(self):
        self.save('Hello there!')
        self.suggest('Island', 'HELLO THERE!')
        with ProjectsUnitOfWork(self.path, write=True) as work:
            work.projects.retire(work.projects.get(self.projects['Island']))
            work.commit()
        with self.assertRaises(EditError) as raised:
            self.suggest('Island', 'HELLO THERE!')
        self.assertEqual(raised.exception.code, 'not_found')

    def test_lru_bounds_retained_projects(self):
        for n in range(20):
            folder = f'Project{n}'
            with ProjectsUnitOfWork(self.path, write=True) as work:
                self.projects[folder] = work.projects.create({'folder': folder, 'templates': []}).id
                work.commit()
            self.save('Hello there!', project=folder)
            self.suggest(folder, 'HELLO THERE!')
        self.assertEqual(len(self.memory._indexes), 16)
        self.assertNotIn(self.projects['Project0'], self.memory._indexes)
        self.assertEqual(self.suggest('Project0', 'HELLO THERE!')[0]['target_text'], 'Tłumaczenie')


if __name__ == '__main__':
    unittest.main()
