"""Canonical memory identities across location changes, replay and current ACL."""
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from scriptneko.adapters.persistence.edits import EditUnitOfWork, EditsRepository
from scriptneko.adapters.persistence.languages import language_pair
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.projects import DocumentsRepository, ProjectsUnitOfWork
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.translation_memory import MemoryRepository, MemoryWork
from scriptneko.services.edits import Actor, Edit, EditError, EditService
from scriptneko.services.translation_memory import TranslationMemory


class MemoryIdentityFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name, 'memory.db')
        migrate(self.path)
        self.actor = Actor(1)
        self.service = EditService(partial(EditUnitOfWork, self.path))
        self.memory = TranslationMemory(partial(MemoryWork, self.path))
        with connect(self.path) as conn:
            conn.execute("""INSERT INTO translator_users(id,username,password_hash,role)
                VALUES (1,'owner','unused','admin'),(2,'member','unused','translator')""")
        with ProjectsUnitOfWork(self.path, write=True) as work:
            other = work.projects.create({'folder': 'Other', 'templates': [],
                                          'source_locale': 'ja', 'target_locale': 'de'})
            # A folder that is itself another project's real ID must remain a location.
            project = work.projects.create({'folder': other.id, 'templates': [],
                                            'source_locale': 'en', 'target_locale': 'pl'})
            self.project_id, self.other_id = project.id, other.id
            work.projects.grant(self.project_id, 2, 1)
            work.commit()

    def entry(self, project_id=None, *, source='Hello there!', target='', key='a.json', unit=None):
        with connect(self.path) as conn:
            document_id = DocumentsRepository(conn).ensure(project_id or self.project_id, key)
            return conn.execute('''INSERT INTO translator_editor_entries
                (document_id,unit_id,source_text,target_text) VALUES (?,?,?,?)''',
                (document_id, unit or uuid4().hex, source, target)).lastrowid

    def request(self, entry_id, target):
        with EditUnitOfWork(self.path) as work:
            entry = work.edits.entry(entry_id)
        return Edit(entry['project_id'], entry['document_id'], entry_id,
                    entry['revision'], {'target_text': target})

    def save(self, entry_id, target, *, actor=None, operation=None):
        return self.service.apply(actor or self.actor, [self.request(entry_id, target)],
                                  operation or uuid4().hex)

    def suggest(self, source='HELLO THERE!', *, project_id=None, actor=None):
        return self.memory.suggest(actor or self.actor, project_id or self.project_id,
                                   {'source': source})

    def state(self, project_id=None):
        project_id = project_id or self.project_id
        with connect(self.path) as conn:
            rows = [dict(row) for row in conn.execute('''SELECT * FROM
                translator_translation_memory WHERE project_id=? ORDER BY id''', (project_id,))]
            revision = conn.execute('SELECT revision FROM tm_generations WHERE project_id=?',
                                     (project_id,)).fetchone()
        return rows, revision[0] if revision else 0

    def metadata(self, project_id, values):
        with ProjectsUnitOfWork(self.path, write=True) as work:
            work.projects.patch(project_id, values)
            work.commit()

    def counts(self):
        with connect(self.path) as conn:
            return tuple(conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
                         for table in ('translator_editor_history', 'translator_edit_history',
                                       'edit_operations', 'edit_outbox'))


class MemoryLanguageIdentityTests(MemoryIdentityFixture):
    def test_language_lookup_selects_exact_id_even_when_another_folder_matches(self):
        with connect(self.path) as conn:
            self.assertEqual(language_pair(conn, self.project_id).key, 'en:pl')
            self.assertEqual(language_pair(conn, self.other_id).key, 'ja:de')

    def test_unknown_folder_or_retired_metadata_has_no_default_pair(self):
        with connect(self.path) as conn:
            for identity in ('missing', 'Other'):
                with self.subTest(identity=identity), self.assertRaises(EditError) as raised:
                    language_pair(conn, identity)
                self.assertEqual(raised.exception.code, 'not_found')
        with ProjectsUnitOfWork(self.path, write=True) as work:
            work.projects.retire(work.projects.get(self.other_id))
            work.commit()
        with connect(self.path) as conn, self.assertRaises(EditError) as raised:
            language_pair(conn, self.other_id)
        self.assertEqual(raised.exception.code, 'not_found')


class MemoryProjectIdentityTests(MemoryIdentityFixture):
    def test_writer_reader_and_outbox_languages_agree_with_canonical_project(self):
        self.save(self.entry(), 'Polish memory')
        self.save(self.entry(self.other_id), 'German memory')
        first, second = self.state(), self.state(self.other_id)
        self.assertEqual((first[0][0]['project_id'], first[0][0]['source_locale'],
                          first[0][0]['target_locale']), (self.project_id, 'en', 'pl'))
        self.assertEqual((second[0][0]['project_id'], second[0][0]['source_locale'],
                          second[0][0]['target_locale']), (self.other_id, 'ja', 'de'))
        self.assertEqual(self.suggest('Hello there!')['suggestions'][0]['target_text'], 'Polish memory')
        self.assertEqual(self.suggest('Hello there!', project_id=self.other_id)['suggestions'][0]['target_text'], 'German memory')
        with connect(self.path) as conn:
            events = [json.loads(row[0]) for row in conn.execute('SELECT payload FROM edit_outbox ORDER BY rowid')]
        self.assertEqual([(event['project_id'], event['source_locale'], event['target_locale'])
                          for event in events], [(self.project_id, 'en', 'pl'), (self.other_id, 'ja', 'de')])

    def test_location_change_preserves_document_memory_and_cached_index_ids(self):
        entry_id = self.entry()
        self.save(entry_id, 'Before move')
        self.suggest()
        cache = self.memory._indexes[self.project_id]
        before = self.state()
        with EditUnitOfWork(self.path) as work:
            document_id = work.edits.entry(entry_id)['document_id']
        with connect(self.path) as conn:
            row = conn.execute('SELECT metadata FROM projects WHERE id=?', (self.project_id,)).fetchone()
            metadata = json.loads(row[0]) | {'folder': 'Moved'}
            conn.execute('UPDATE projects SET folder=?,storage_key=storage_key(?),metadata=? WHERE id=?',
                         ('Moved', 'Moved', json.dumps(metadata), self.project_id))
        with patch.object(MemoryRepository, 'rows', side_effect=AssertionError('unchanged index')):
            self.assertEqual(self.suggest()['suggestions'][0]['target_text'], 'Before move')
        self.assertIs(self.memory._indexes[self.project_id][1], cache[1])
        self.assertEqual(self.state(), before)
        with EditUnitOfWork(self.path) as work:
            current = work.edits.entry(entry_id)
        self.assertEqual((current['project_id'], current['document_id'], current['folder']),
                         (self.project_id, document_id, 'Moved'))
        self.save(entry_id, 'After move')
        self.assertEqual(self.suggest()['suggestions'][0]['target_text'], 'After move')
        after = self.state()
        self.assertEqual((after[0][0]['id'], after[0][0]['usage_count'], after[1]),
                         (before[0][0]['id'], 2, before[1] + 1))
        self.assertEqual(self.state(self.other_id), ([], 0))

    def test_locale_change_invalidates_index_without_changing_generation(self):
        # Memory may exist before any document import; this permits a locale change.
        with connect(self.path) as conn:
            conn.executemany('''INSERT INTO translator_translation_memory
                (project_id,source_text,target_text,source_locale,target_locale)
                VALUES (?,?,?,?,?)''', [(self.project_id, 'Hello there!', 'Polish', 'en', 'pl'),
                                       (self.project_id, 'Hello there!', 'German', 'en', 'de')])
        self.assertEqual(self.suggest()['suggestions'][0]['target_text'], 'Polish')
        generation = self.state()[1]
        self.metadata(self.project_id, {'target_locale': 'de'})
        result = self.suggest()
        self.assertEqual((result['target_locale'], result['suggestions'][0]['target_text']), ('de', 'German'))
        self.metadata(self.project_id, {'target_locale': 'pl'})
        self.assertEqual(self.suggest()['suggestions'][0]['target_text'], 'Polish')
        self.assertEqual(self.state()[1], generation)

    def test_blank_or_source_copy_keeps_memory_only_while_same_project_entry_uses_it(self):
        for replacement in ('', 'Hello there!'):
            with self.subTest(replacement=replacement):
                first, second = self.entry(), self.entry(key='nested/b.json')
                other = self.entry(self.other_id)
                for entry_id in (first, second, other):
                    self.save(entry_id, 'Shared translation')
                generation = self.state()[1]
                self.save(first, replacement)
                self.assertEqual(self.state()[0][0]['target_text'], 'Shared translation')
                self.assertEqual(self.state()[1], generation)
                self.save(second, replacement)
                self.assertEqual(self.state(), ([], generation + 1))
                self.assertEqual(self.state(self.other_id)[0][0]['target_text'], 'Shared translation')

    def test_receipt_replay_preserves_current_usage_generation_and_original_result(self):
        entry_id = self.entry()
        operation = uuid4().hex
        request = self.request(entry_id, 'First')
        result = self.service.apply(self.actor, [request], operation)
        self.save(entry_id, 'Second')
        before, counts = self.state(), self.counts()
        self.assertEqual(self.service.apply(self.actor, [request], operation), result)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.counts(), counts)
        self.assertEqual((before[0][0]['usage_count'], before[1], counts), (2, 2, (2, 2, 2, 2)))
        self.assertEqual(self.suggest()['suggestions'][0]['target_text'], 'Second')

    def test_failed_outbox_rolls_back_memory_generation_and_cached_state(self):
        entry_id = self.entry()
        self.save(entry_id, 'Committed')
        self.suggest()
        before, counts = self.state(), self.counts()
        with patch.object(EditsRepository, 'outbox', side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError):
                self.save(entry_id, 'Rolled back')
        self.assertEqual(self.state(), before)
        self.assertEqual(self.counts(), counts)
        with patch.object(MemoryRepository, 'rows', side_effect=AssertionError('uncommitted index')):
            self.assertEqual(self.suggest()['suggestions'][0]['target_text'], 'Committed')

    def test_external_memory_scope_update_invalidates_both_project_indexes(self):
        self.metadata(self.other_id, {'source_locale': 'en', 'target_locale': 'pl'})
        self.save(self.entry(), 'Transferred memory')
        before = self.state()
        self.assertEqual(self.suggest()['suggestions'][0]['target_text'], 'Transferred memory')
        self.assertEqual(self.suggest(project_id=self.other_id)['suggestions'], [])
        with connect(self.path) as conn:
            conn.execute('UPDATE translator_translation_memory SET project_id=? WHERE project_id=?',
                         (self.other_id, self.project_id))
        self.assertEqual(self.suggest()['suggestions'], [])
        self.assertEqual(self.suggest(project_id=self.other_id)['suggestions'][0]['target_text'], 'Transferred memory')
        self.assertEqual(self.state(), ([], before[1] + 1))
        after = self.state(self.other_id)
        self.assertEqual((after[0][0]['id'], after[0][0]['usage_count'], after[1]),
                         (before[0][0]['id'], before[0][0]['usage_count'], 1))

    def test_revocation_checks_cached_suggestions_and_historical_replay(self):
        entry_id = self.entry()
        actor, operation = Actor(2), uuid4().hex
        request = self.request(entry_id, 'Member translation')
        before, counts = self.state(), self.counts()
        with self.assertRaises(EditError) as denied:
            self.service.apply(actor, [request], operation)
        self.assertEqual(denied.exception.code, 'role_forbidden')
        self.assertEqual(self.state(), before)
        self.assertEqual(self.counts(), counts)
        with ProjectsUnitOfWork(self.path, write=True) as work:
            work.projects.set_roles(self.project_id, 2, ['translator'])
            work.commit()
        self.service.apply(actor, [request], operation)
        self.suggest(actor=actor)
        before, counts = self.state(), self.counts()
        with ProjectsUnitOfWork(self.path, write=True) as work:
            work.projects.revoke(self.project_id, 2)
            work.commit()
        for action in (lambda: self.suggest(actor=actor),
                       lambda: self.service.apply(actor, [request], operation)):
            with self.assertRaises(EditError) as raised:
                action()
            self.assertEqual(raised.exception.code, 'forbidden')
        self.assertEqual(self.state(), before)
        self.assertEqual(self.counts(), counts)


if __name__ == '__main__':
    unittest.main()
