"""Entries follow explicit documents despite collisions or changed storage paths."""
from functools import partial
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from scriptneko.adapters.editing import Editing
from scriptneko.adapters.persistence.dialogue_queries import DialogueQueriesRepository
from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.adapters.persistence.file_catalog import FileCatalogRepository
from scriptneko.adapters.persistence.hook_pairs import HookPairs
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.presence import PresenceRepository
from scriptneko.adapters.persistence.project_exports import ExportRepository
from scriptneko.adapters.persistence.projects import DocumentsRepository, ProjectsRepository
from scriptneko.adapters.persistence.review_documents import ReviewDocumentsWork
from scriptneko.adapters.persistence.speakers import SpeakersRepository
from scriptneko.adapters.persistence.statistics import StatisticsRepository
from scriptneko.services.edits import Actor, Edit, EditError, EditService


class EntryDocumentIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        catalogue = self.root / 'projects.json'
        catalogue.write_text(json.dumps({'projects': [
            {'folder': 'Alpha', 'name': 'Alpha'}, {'folder': 'Beta', 'name': 'Beta'}]}), encoding='utf-8')
        self.database = self.root / 'identity.db'
        migrate(self.database, projects_file=catalogue)
        self.work = partial(EditUnitOfWork, self.database)
        self.actor = Actor(1)
        self.service = EditService(self.work)
        self.events = []
        self.editing = Editing(self.work, self.service, self.events.append)
        self.service.deliver = self.editing.deliver
        with self.work(write=True) as work:
            work.connection.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin')")
            self.alpha = work.connection.execute("SELECT id FROM projects WHERE folder='Alpha'").fetchone()[0]
            self.beta = work.connection.execute("SELECT id FROM projects WHERE folder='Beta'").fetchone()[0]
            # Another project's storage name is deliberately equal to Alpha's ID.
            work.connection.execute('UPDATE projects SET folder=?,storage_key=?,metadata=? WHERE id=?',
                (self.alpha, self.alpha.casefold(), json.dumps({'folder': self.alpha, 'name': 'Beta'}), self.beta))
            docs = DocumentsRepository(work.connection)
            self.doc_alpha = docs.ensure(self.alpha, 'same.json')
            self.doc_second = docs.ensure(self.alpha, 'second.json')
            self.doc_beta = docs.ensure(self.beta, 'same.json')
            work.commit()
        self.seed(self.alpha, self.doc_alpha, 'Alpha source', 'Alpha target', 'Alice')
        self.seed(self.beta, self.doc_beta, 'Beta source', 'Beta target', 'Bob')

    def seed(self, project_id, document_id, source, target=None, speaker=None):
        self.editing.import_units(self.actor, project_id, document_id,
            [{'unit_id': 'one', 'source_text': source, 'target_text': target, 'speaker': speaker}])
        return self.editing.entries(project_id, document_id)[0]

    def test_import_requires_exact_authorized_project_and_existing_document(self):
        for project_id, document_id in [('Alpha', self.doc_alpha), (self.alpha, self.doc_beta),
                                         (self.alpha, uuid4().hex)]:
            with self.subTest(project_id=project_id, document_id=document_id):
                with self.assertRaises(EditError) as error:
                    self.editing.import_units(self.actor, project_id, document_id,
                        [{'unit_id': 'new', 'source_text': 'Must not be created'}])
                self.assertEqual(error.exception.code, 'not_found')
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 2)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM documents').fetchone()[0], 3)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_entries').fetchone()[0], 2)
        self.assertEqual(self.editing.entries('Alpha'), [])
        self.assertEqual(self.editing.entries(self.alpha, self.doc_beta), [])

    def test_document_fk_and_per_document_external_key_are_enforced(self):
        with self.work(write=True) as work:
            for document_id in [self.doc_alpha, 'missing-document']:
                with self.subTest(document_id=document_id), self.assertRaises(sqlite3.IntegrityError):
                    work.connection.execute('INSERT INTO translator_editor_entries(document_id,unit_id,source_text) VALUES (?,?,?)',
                                            (document_id, 'one', 'Duplicate or orphan'))
            work.connection.execute('INSERT INTO translator_editor_entries(document_id,unit_id,source_text) VALUES (?,?,?)',
                                    (self.doc_second, 'one', 'Same external key in another document'))
            work.commit()
        self.assertEqual(len(self.editing.entries(self.alpha)), 2)
        self.assertEqual(len(self.editing.entries(self.beta)), 1)

    def test_metadata_queries_and_presence_follow_document_project(self):
        alpha_entry = self.editing.entries(self.alpha)[0]
        beta_entry = self.editing.entries(self.beta)[0]
        with self.work() as work:
            conn = work.connection
            self.assertEqual(ProjectsRepository(conn).has_entries(self.alpha), True)
            self.assertFalse(ProjectsRepository(conn).has_entries('Alpha'))
            self.assertEqual(SpeakersRepository(conn).names(self.alpha), ['Alice'])
            self.assertEqual(SpeakersRepository(conn).names(self.beta), ['Bob'])
            self.assertEqual(ExportRepository(conn).files(self.alpha), {'same.json': self.doc_alpha})
            files = FileCatalogRepository(conn).files(self.alpha)
            self.assertEqual(files['same.json']['document_id'], self.doc_alpha)
            self.assertEqual(files['same.json']['entry_count'], 1)
            self.assertEqual(files['second.json']['entry_count'], 0)
            self.assertEqual(StatisticsRepository(conn).summary(self.alpha)['overview']['total'], 1)
            self.assertEqual(StatisticsRepository(conn).page(self.alpha, 1)['project']['total_dialogues'], 1)
            rows, total = DialogueQueriesRepository(conn).page(self.alpha, 'search',
                {'query': 'source', 'scope': {'source'}}, 10, 0)
            self.assertEqual(total, 1)
            self.assertEqual(rows[0]['id'], alpha_entry['id'])
            self.assertIsNotNone(PresenceRepository(conn).selection(self.alpha, self.doc_alpha, alpha_entry['id']))
            self.assertIsNone(PresenceRepository(conn).selection(self.alpha, self.doc_alpha, beta_entry['id']))
        self.assertEqual([row['id'] for row in HookPairs(self.database)(self.alpha)], [alpha_entry['id']])
        with ReviewDocumentsWork(self.database) as work:
            document = work.document(self.alpha, self.doc_alpha)
            self.assertEqual(work.size(document)[0], 1)
            self.assertEqual(work.page(document, self.alpha, 10, 0)[0]['entry_id'], alpha_entry['id'])

    def test_storage_change_preserves_ids_histories_and_receipt_retry(self):
        before = self.editing.entries(self.alpha)[0]
        operation = uuid4().hex
        command = Edit(self.alpha, self.doc_alpha, before['id'], before['revision'], {'target_text': 'Reviewed target'})
        with patch.object(self.service, 'deliver', return_value=None):
            result = self.service.apply(self.actor, [command], operation)
        with self.work(write=True) as work:
            work.connection.execute('UPDATE projects SET folder=?,storage_key=?,metadata=? WHERE id=?',
                ('Moved', 'moved', json.dumps({'folder': 'Moved', 'name': 'Alpha'}), self.alpha))
            work.commit()
        after = self.editing.entries(self.alpha, self.doc_alpha)[0]
        self.assertEqual((after['id'], after['document_id'], after['revision']),
                         (before['id'], self.doc_alpha, before['revision'] + 1))
        self.assertEqual(after['folder'], 'Moved')
        self.assertNotIn('project_folder', after)
        self.assertEqual(self.service.apply(self.actor, [command], operation), result)
        with self.work() as work:
            rows = work.connection.execute('SELECT document_id,unit_id,new_text FROM translator_edit_history ORDER BY id').fetchall()
            self.assertEqual([(row['document_id'], row['unit_id']) for row in rows],
                             [(self.doc_alpha, 'one'), (self.doc_beta, 'one'), (self.doc_alpha, 'one')])
            self.assertEqual(rows[-1]['new_text'], 'Reviewed target')
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 3)

    def test_import_conflict_and_veto_cannot_overwrite_or_partially_adopt(self):
        original = self.editing.entries(self.alpha)[0]
        conflicts = self.editing.import_units(self.actor, self.alpha, self.doc_alpha,
            [{'unit_id': 'one', 'source_text': 'Changed source', 'target_text': 'External target'}])
        self.assertEqual(conflicts[0]['id'], original['id'])
        self.assertTrue(conflicts[0]['source_changed'])
        self.assertEqual(self.editing.entries(self.alpha)[0], original)
        with patch.object(self.service, 'validate', side_effect=EditError('invalid', 'veto')):
            with self.assertRaises(EditError):
                self.seed(self.alpha, self.doc_second, 'New source', 'New target')
        self.assertEqual(self.editing.entries(self.alpha, self.doc_second), [])

    def test_editor_comments_are_linked_to_entry_and_exclude_review_comments(self):
        alpha = self.editing.entries(self.alpha)[0]
        beta = self.editing.entries(self.beta)[0]
        with self.work(write=True) as work:
            work.connection.execute("INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review',?,?,1,'Review')",
                                    (self.doc_alpha, 'one'))
            work.connection.execute("INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,'Editor')", (beta['id'],))
            work.commit()
        options = {'with_comments': True}
        with self.work() as work:
            query = DialogueQueriesRepository(work.connection)
            self.assertEqual(query.page(self.alpha, 'filter', options, 10, 0)[1], 0)
            self.assertEqual(query.page(self.beta, 'filter', options, 10, 0)[0][0]['id'], beta['id'])
            self.assertEqual(StatisticsRepository(work.connection).page(self.alpha, 1)['user']['comments'], 0)
            self.assertEqual(StatisticsRepository(work.connection).page(self.beta, 1)['user']['comments'], 1)
        with self.work(write=True) as work:
            work.connection.execute("INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,'Local editor')", (alpha['id'],))
            work.commit()
        with self.work() as work:
            self.assertEqual(DialogueQueriesRepository(work.connection).page(self.alpha, 'filter', options, 10, 0)[1], 1)

    def test_retired_project_cannot_be_adopted_or_read_through_entry(self):
        with self.work(write=True) as work:
            work.connection.execute('UPDATE projects SET metadata=NULL WHERE id=?', (self.alpha,))
            work.commit()
        with self.assertRaises(EditError) as error:
            self.editing.import_units(self.actor, self.alpha, self.doc_second,
                [{'unit_id': 'new', 'source_text': 'Must stay absent'}])
        self.assertEqual(error.exception.code, 'not_found')
        self.assertEqual(self.editing.entries(self.alpha), [])
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_entries').fetchone()[0], 2)
            self.assertEqual(DialogueQueriesRepository(work.connection).page(self.alpha, 'search',
                {'query': 'source', 'scope': {'source'}}, 10, 0)[1], 0)


if __name__ == '__main__':
    unittest.main()
