"""Source-proven stage restoration preserves edits and canonical audit invariants."""
from contextlib import closing, contextmanager
from functools import partial
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from scriptneko.adapters.editing import Editing
from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.services.edits import Actor, Edit, EditService
from tools.restore_imported_entry_stages import apply_plan, file_hash, make_plan


@contextmanager
def connect(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        yield connection


class RestoreImportedEntryStagesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source.db'
        self.destination = self.root / 'destination.db'
        self.backup = self.root / 'before.db'
        config = self.root / 'projects.json'
        config.write_text(json.dumps({'projects': [{'folder': 'Island', 'name': 'Island'}]}))
        migrate(self.destination, projects_file=config)
        self.work = partial(EditUnitOfWork, self.destination)
        self.service = EditService(self.work)
        self.actor = Actor(user_id=1)
        with self.work(write=True) as work:
            work.connection.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'admin','fixture','admin')")
            self.project = work.connection.execute("SELECT id FROM projects WHERE folder='Island'").fetchone()[0]
            metadata = json.loads(work.connection.execute('SELECT metadata FROM projects WHERE id=?', (self.project,)).fetchone()[0])
            metadata['_archive_import'] = {'upload_id': uuid4().hex, 'sha256': 'a' * 64}
            work.connection.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(metadata), self.project))
            self.document = uuid4().hex
            work.connection.execute("INSERT INTO documents(id,project_id,file_key) VALUES (?,?,'a.json')", (self.document, self.project))
            work.commit()
        self.units = [
            {'unit_id': '1', 'source_text': 'Hello', 'target_text': 'Cześć', 'status': 'translated'},
            {'unit_id': '2', 'source_text': 'Name', 'target_text': 'Name', 'status': 'translated'},
            {'unit_id': '3', 'source_text': 'Empty', 'target_text': None, 'status': 'untranslated'},
            {'unit_id': '4', 'source_text': 'Pending', 'target_text': 'draft', 'status': 'untranslated'},
        ]
        editing = Editing(self.work, self.service, lambda event: None)
        editing.import_units(self.actor, self.project, self.document,
                             [{key: value for key, value in unit.items() if key != 'status'} for unit in self.units])
        with connect(self.source) as connection:
            connection.execute('''CREATE TABLE translator_editor_entries(
                project_folder TEXT,file_key TEXT,unit_id TEXT,source_text TEXT,target_text TEXT,entry_status TEXT)''')
            connection.executemany("INSERT INTO translator_editor_entries VALUES ('Island','a.json',?,?,?,?)",
                                   [(unit['unit_id'], unit['source_text'], unit['target_text'], unit['status']) for unit in self.units])
        with connect(self.destination) as source, connect(self.backup) as target:
            source.backup(target)
        self.plan = make_plan(self.source, self.backup, 'Island', self.project, batch_size=1)

    def rows(self):
        with self.work() as work:
            return {row['unit_id']: dict(row) for row in work.connection.execute('SELECT * FROM translator_editor_entries')}

    def counts(self):
        with self.work() as work:
            return {table: work.connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
                    for table in ('translator_editor_history', 'translator_edit_history',
                                  'translator_translation_memory', 'edit_operations', 'edit_outbox')}

    def user_edit(self, unit, changes):
        entry = self.rows()[unit]
        self.service.apply(self.actor, [Edit(self.project, self.document, entry['id'], entry['revision'], changes)], uuid4().hex)

    def test_plan_is_readonly_and_preserves_explicit_source_equal_and_untranslated_targets(self):
        before = [file_hash(path) for path in (self.source, self.backup, self.destination)]
        plan = make_plan(self.source, self.backup, 'Island', self.project)
        self.assertEqual(before, [file_hash(path) for path in (self.source, self.backup, self.destination)])
        self.assertEqual(plan['source_stage_counts'], {'translated': 2, 'untranslated': 2})
        self.assertEqual(sum(len(batch['entry_ids']) for batch in plan['batches']), 2)
        self.assertNotIn('source_text', plan['rows'][0])
        self.assertNotIn('target_text', plan['rows'][0])

    def test_apply_uses_status_only_canonical_revision_history_outbox_and_receipts(self):
        before_rows, before_counts = self.rows(), self.counts()
        result = apply_plan(self.plan, self.destination, self.backup)
        after_rows, after_counts = self.rows(), self.counts()
        self.assertEqual(result['restored_total'], 2)
        for unit in ('1', '2'):
            self.assertEqual(after_rows[unit]['entry_status'], 'translated')
            self.assertEqual(after_rows[unit]['revision'], before_rows[unit]['revision'] + 1)
        for unit in ('3', '4'):
            self.assertEqual(after_rows[unit], before_rows[unit])
        for unit in before_rows:
            self.assertEqual(after_rows[unit]['source_text'], before_rows[unit]['source_text'])
            self.assertEqual(after_rows[unit]['target_text'], before_rows[unit]['target_text'])
        for table in ('translator_editor_history', 'edit_outbox', 'edit_operations'):
            self.assertEqual(after_counts[table], before_counts[table] + 2)
        for table in ('translator_edit_history', 'translator_translation_memory'):
            self.assertEqual(after_counts[table], before_counts[table])
        with self.work() as work:
            histories = [json.loads(row[0]) for row in work.connection.execute("SELECT changes FROM translator_editor_history WHERE operation_id LIKE 'restore_stages_%'")]
            surfaces = [row[0] for row in work.connection.execute("SELECT json_extract(payload,'$.surface') FROM edit_outbox WHERE json_extract(payload,'$.operation_id') LIKE 'restore_stages_%'")]
        self.assertEqual(histories, [{'entry_status': 'translated'}] * 2)
        self.assertEqual(surfaces, ['import'] * 2)

    def test_lost_ack_resumes_exact_operations_without_rewriting_completed_batch(self):
        def lost_ack(_):
            raise RuntimeError('lost acknowledgement after commit')
        with self.assertRaisesRegex(RuntimeError, 'lost acknowledgement'):
            apply_plan(self.plan, self.destination, self.backup, progress=lost_ack)
        partial_counts = self.counts()
        result = apply_plan(self.plan, self.destination, self.backup)
        self.assertEqual(result['restored_this_run'], 1)
        self.assertEqual(self.counts()['edit_operations'], partial_counts['edit_operations'] + 1)
        complete_counts = self.counts()
        self.assertEqual(apply_plan(self.plan, self.destination, self.backup)['restored_this_run'], 0)
        self.assertEqual(self.counts(), complete_counts)

    def test_concurrent_text_edit_blocks_all_restoration_and_preserves_user_text(self):
        self.user_edit('1', {'target_text': 'User text'})
        before = self.counts()
        with self.assertRaisesRegex(ValueError, 'Destination text, stage, revision'):
            apply_plan(self.plan, self.destination, self.backup)
        self.assertEqual(self.rows()['1']['target_text'], 'User text')
        self.assertEqual(self.rows()['2']['entry_status'], 'untranslated')
        self.assertEqual(self.counts(), before)

    def test_edit_after_partial_restore_blocks_resume_without_overwriting_status(self):
        def lost_ack(_):
            raise RuntimeError('lost acknowledgement')
        with self.assertRaises(RuntimeError):
            apply_plan(self.plan, self.destination, self.backup, progress=lost_ack)
        self.user_edit('1', {'entry_status': 'edited'})
        before = self.counts()
        with self.assertRaises(ValueError):
            apply_plan(self.plan, self.destination, self.backup)
        self.assertEqual(self.rows()['1']['entry_status'], 'edited')
        self.assertEqual(self.counts(), before)

    def test_source_digest_and_backup_guard_fail_before_any_repair(self):
        with connect(self.source) as source:
            source.execute("UPDATE translator_editor_entries SET entry_status='untranslated' WHERE unit_id='1'")
        before = self.counts()
        with self.assertRaisesRegex(ValueError, 'Frozen source database changed'):
            apply_plan(self.plan, self.destination, self.backup)
        self.assertEqual(self.counts(), before)

    def test_complete_identity_and_text_preflight_rejects_mismatch(self):
        with connect(self.source) as source:
            source.execute("UPDATE translator_editor_entries SET target_text='Wrong' WHERE unit_id='1'")
        with self.assertRaisesRegex(ValueError, 'text differs'):
            make_plan(self.source, self.backup, 'Island', self.project)
        with connect(self.source) as source:
            source.execute("DELETE FROM translator_editor_entries WHERE unit_id='1'")
        with self.assertRaisesRegex(ValueError, 'identities do not match'):
            make_plan(self.source, self.backup, 'Island', self.project)

    def test_no_stage_guessing_for_absent_or_reviewed_source_metadata(self):
        with connect(self.source) as source:
            source.execute("UPDATE translator_editor_entries SET entry_status='approved' WHERE unit_id='1'")
        with self.assertRaisesRegex(ValueError, 'only explicit'):
            make_plan(self.source, self.backup, 'Island', self.project)
        with connect(self.source) as source:
            source.execute('ALTER TABLE translator_editor_entries DROP COLUMN entry_status')
        with self.assertRaisesRegex(ValueError, 'no explicit entry stages'):
            make_plan(self.source, self.backup, 'Island', self.project)

    def test_plan_tampering_and_backup_as_destination_are_rejected(self):
        altered = json.loads(json.dumps(self.plan))
        altered['rows'][0]['revision'] += 1
        with self.assertRaisesRegex(ValueError, 'plan changed'):
            apply_plan(altered, self.destination, self.backup)
        with self.assertRaisesRegex(ValueError, 'Destination must differ'):
            apply_plan(self.plan, self.backup, self.backup)


if __name__ == '__main__':
    unittest.main()
