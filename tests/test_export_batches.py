"""Bounded export delivery: real files, outbox acknowledgements and recovery."""
from fixture_data import FixtureData
import json
from unittest.mock import patch

import test_plugin_app as fixture
from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.services.edits import Actor, Edit
from scriptneko.adapters.export_blobs import ExportLimits


class ExportBatchTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.actor = Actor(1)

    def seed(self, name, count):
        path = self.runtime.paths.projects / 'Fixture' / name
        records = [{'id': str(i), 'text': f'Source {i}'} for i in range(count)]
        path.write_text(json.dumps({'entries': records, 'keep': 42}), encoding='utf-8')
        output = path.parent / 'output' / name
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps({'entries': [r | {'text': f'External {i}'}
            for i, r in enumerate(records)], 'keep': 42}), encoding='utf-8')
        self.runtime.editing.import_units(self.actor, *FixtureData(self.runtime.paths.database).document('Fixture', name),
            [{'unit_id': r['id'], 'source_text': r['text'], 'order': i}
             for i, r in enumerate(records)])
        return path, output, self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', name))

    def queue(self, entries):
        with patch.object(self.runtime.edits, 'deliver'):
            self.runtime.edits.apply(self.actor, [Edit(e['project_id'], e['document_id'],
                e['id'], e['revision'], {'target_text': f'Target {e["unit_id"]}'})
                for e in entries], 'fixture-batch-export-operation')

    def test_many_edits_render_bounded_document_batches_and_preserve_other_values(self):
        _, output, entries = self.seed('many.json', 62)
        self.queue(entries[:61])
        observed = []
        artifact = self.runtime.edit_exporter.artifact
        with patch.object(self.runtime.editing, 'observe', side_effect=observed.append), \
                patch.object(self.runtime.edit_exporter, 'artifact', wraps=artifact) as render:
            self.runtime.editing.deliver()
        self.assertLessEqual(render.call_count, 3)
        self.assertEqual([e['entry_id'] for e in observed], [e['id'] for e in entries[:61]])
        data = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual([r['text'] for r in data['entries']],
                         [f'Target {i}' for i in range(61)] + ['External 61'])
        self.assertEqual(data['keep'], 42)
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'many.json')), 0)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute(
                'SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 61)
            self.assertEqual(work.connection.execute(
                "SELECT COUNT(*) FROM event_deliveries WHERE receiver='export' AND delivered_at IS NOT NULL"
            ).fetchone()[0], 61)

    def test_failed_document_does_not_block_other_documents_or_observers(self):
        source, bad, first = self.seed('bad.json', 2)
        _, good, second = self.seed('good.json', 2)
        self.queue(first + second)
        previous = bad.read_bytes()
        source_bytes = source.read_bytes()
        source.write_text('{"entries":[{"id":"0","text":"Changed"},{"id":"1","text":"Source 1"}]}', encoding='utf-8')
        observed = []
        with patch.object(self.runtime.editing, 'observe', side_effect=observed.append):
            self.runtime.editing.deliver()
        self.assertEqual(len(observed), 4)
        self.assertEqual(bad.read_bytes(), previous)
        self.assertEqual([r['text'] for r in json.loads(good.read_bytes())['entries']],
                         ['Target 0', 'Target 1'])
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'bad.json')), 2)
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'good.json')), 0)
        source.write_bytes(source_bytes)
        with patch.object(self.runtime.edit_exporter, 'artifact',
                          wraps=self.runtime.edit_exporter.artifact) as render:
            self.runtime.editing.deliver()
        self.assertEqual([call.args[1] for call in render.call_args_list], [first[0]['document_id']])
        self.assertEqual([r['text'] for r in json.loads(bad.read_bytes())['entries']],
                         ['Target 0', 'Target 1'])
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'bad.json')), 0)

    def test_receipt_failure_replays_export_without_repeating_other_receivers_or_history(self):
        _, output, entries = self.seed('retry.json', 2)
        self.queue(entries)
        commit = EditUnitOfWork.commit

        def interrupt_receipt(work):
            count = work.connection.execute(
                "SELECT COUNT(*) FROM event_deliveries WHERE receiver='export' AND delivered_at IS NOT NULL"
            ).fetchone()[0]
            if count:
                raise RuntimeError('Synthetic acknowledgement failure')
            commit(work)

        observed = []
        with patch.object(self.runtime.editing, 'observe', side_effect=observed.append), \
                patch.object(EditUnitOfWork, 'commit', interrupt_receipt):
            with self.assertRaisesRegex(RuntimeError, 'acknowledgement'):
                self.runtime.editing.deliver()
        self.assertFalse(self.runtime.editing.delivery_lock.locked())
        self.assertEqual(len(observed), 2)
        expected = output.read_bytes()
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'retry.json')), 2)
        with patch.object(self.runtime.editing, 'observe', side_effect=AssertionError('Already delivered')):
            self.runtime.editing.deliver()
        self.assertEqual(output.read_bytes(), expected)
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'retry.json')), 0)
        with self.runtime.edit_work() as work:
            for table, count in [('export_artifacts', 1), ('translator_editor_history', 2), ('edit_operations', 1)]:
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], count)

    def test_metadata_and_import_events_do_not_render_or_join_translation_group(self):
        _, _, entries = self.seed('no-export.json', 2)
        with patch.object(self.runtime.edits, 'deliver'):
            self.runtime.edits.apply(self.actor, [Edit(e['project_id'], e['document_id'],
                e['id'], 0, {'target_text': f'Imported {e["unit_id"]}'}) for e in entries],
                'fixture-batch-import-operation', surface='import')
            self.runtime.edits.apply(self.actor, [Edit(e['project_id'], e['document_id'],
                e['id'], 1, {'entry_status': 'translated'}) for e in entries],
                'fixture-batch-status-operation')
        with patch.object(self.runtime.edit_exporter, 'artifact', side_effect=AssertionError('No export')) as render:
            self.runtime.editing.deliver()
        render.assert_not_called()
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute(
                "SELECT COUNT(*) FROM event_deliveries WHERE receiver='export' AND delivered_at IS NOT NULL"
            ).fetchone()[0], 4)

    def test_separate_revisions_reuse_blobs_and_retain_only_two_copies(self):
        _, output, entries = self.seed('retention.json', 1)
        entry = entries[0]
        first_bytes = None
        for index, text in enumerate(('A', 'B', 'A', 'C', 'D', 'E')):
            current = fixture.stored_entry(entry['id'])
            self.runtime.edits.apply(self.actor, [Edit(current['project_id'], current['document_id'],
                current['id'], current['revision'], {'target_text': text})],
                'fixture-export-retention-' + str(index))
            self.assertEqual(self.runtime.editing.pending_exports(entry['project_id'], entry['document_id']), 0)
            cached = list((self.runtime.paths.root / 'exports' / entry['document_id']).iterdir())
            self.assertLessEqual(len(cached), 2)
            if index == 0:
                first_bytes = output.read_bytes()
            if index == 2:
                self.assertEqual(output.read_bytes(), first_bytes)
                self.assertEqual(len(cached), 2)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM export_artifacts').fetchone()[0], 6)

    def test_storage_limit_preserves_edit_and_output_until_retry(self):
        _, output, entries = self.seed('quota.json', 1)
        entry = entries[0]
        previous = output.read_bytes()
        exporter = self.runtime.edit_exporter
        exporter.blobs.limits = ExportLimits(total_bytes=1, project_bytes=1, free_bytes=0)
        self.runtime.edits.apply(self.actor, [Edit(entry['project_id'], entry['document_id'],
            entry['id'], entry['revision'], {'target_text': 'Saved in SQLite'})],
            'fixture-export-small-budget')
        self.assertEqual(fixture.stored_entry(entry['id'])['target_text'], 'Saved in SQLite')
        self.assertEqual(output.read_bytes(), previous)
        self.assertEqual(self.runtime.editing.pending_exports(entry['project_id'], entry['document_id']), 1)
        exporter.blobs.limits = ExportLimits()
        self.runtime.editing.deliver()
        self.assertEqual(self.runtime.editing.pending_exports(entry['project_id'], entry['document_id']), 0)
        self.assertEqual(json.loads(output.read_bytes())['entries'][0]['text'], 'Saved in SQLite')
