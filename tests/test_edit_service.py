"""Edit invariants without Flask or private installation data."""
from fixture_data import FixtureData, insert_entry
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from scriptneko.services.edits import Actor, Edit, EditError, EditService
from scriptneko.adapters.persistence.edits import EditUnitOfWork, EditsRepository
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.editing import Editing


class EditServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        projects = self.root / 'projects.json'
        projects.write_text(json.dumps({'projects': [{'folder':'P','name':'P'}, {'folder':'Q','name':'Q'}]}))
        self.path = self.root / 'data.db'
        migrate(self.path, projects_file=projects)
        self.data = FixtureData(self.path)
        self.work = partial(EditUnitOfWork, self.path)
        self.service = EditService(self.work)
        self.actor = Actor(user_id=1)
        self.events = []
        self.adapter = Editing(self.work, self.service, self.events.append)
        self.service.deliver = self.adapter.deliver
        with self.work(write=True) as work:
            work.connection.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin'),(2,'member','hash','translator')")
            project_id = work.connection.execute("SELECT id FROM projects WHERE folder='P'").fetchone()[0]
            work.connection.execute("INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (2,?,1)", (project_id,))
            for identity, folder, unit, source, target in [
                (1, 'P', '54.660', 'Hot outside', 'Gorąco'),
                (2, 'P', '54.661', 'Hello', 'Cześć'),
                (3, 'Q', '54.660', 'Other', 'Inne')]:
                insert_entry(work.connection, folder, 'a.json', id=identity,
                             unit_id=unit, source_text=source, target_text=target)
            work.commit()

    def entry(self, identity=1):
        with self.work() as work:
            return work.edits.entry(identity)

    def edit(self, identity=1, changes=None, revision=None):
        entry = self.entry(identity)
        return Edit(entry['project_id'], entry['document_id'], identity,
                    entry['revision'] if revision is None else revision, changes or {'target_text':'New'})

    def apply(self, edits=None, actor=None, operation=None, **kwargs):
        return self.service.apply(actor or self.actor, edits or [self.edit()], operation or uuid4().hex, **kwargs)

    def count(self, table):
        with self.work() as work:
            return work.connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]

    def test_save_is_atomic_with_revision_both_histories_memory_and_event(self):
        result = self.apply()
        self.assertEqual((self.entry()['target_text'], self.entry()['revision']), ('New', 1))
        for table in ('translator_editor_history','translator_edit_history','translator_translation_memory','edit_operations','edit_outbox'):
            self.assertEqual(self.count(table), 1, table)
        self.assertEqual(self.events[0]['revision'], 1)
        self.assertEqual(result['entries'][0]['unit_id'], '54.660')

    def test_batch_checks_each_project_once_per_command_including_receipt_replay(self):
        edits = [self.edit(identity) for identity in (1, 3, 2)]
        operation = uuid4().hex
        with self.work(write=True) as work:
            with patch.object(work.edits, 'authorize', wraps=work.edits.authorize) as authorize:
                first = self.service.apply_in_work(work, self.actor, edits, operation)
                self.assertEqual(self.service.apply_in_work(work, self.actor, edits, operation), first)
                self.assertEqual([call.args[1] for call in authorize.call_args_list],
                                 [edits[0].project_id, edits[1].project_id] * 2)
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
            with self.assertRaises(EditError) as denied:
                self.service.apply_in_work(work, self.actor, edits, operation)
            self.assertEqual(denied.exception.code, 'forbidden')

    def test_receipt_conflict_and_lock_use_the_same_public_snapshot(self):
        import jsonschema
        schemas = [json.loads((Path(__file__).resolve().parents[1] / 'schemas' /
                   (name + '.openapi.json')).read_text(encoding='utf-8'))['components']['schemas']['Entry']
                   for name in ('entry-edits', 'native-edits', 'review-edits', 'batch-edits')]
        request = self.edit()
        receipt = self.apply([request])
        snapshot = receipt['entries'][0]
        self.assertEqual(len(snapshot), 16)
        self.assertNotIn('folder', snapshot)
        self.assertNotIn('project_folder', snapshot)
        self.assertEqual((snapshot['project_id'], snapshot['document_id']),
                         (request.project_id, request.document_id))
        for schema in schemas:
            jsonschema.validate(snapshot, schema)
        with self.assertRaises(EditError) as stale:
            self.apply([request])
        self.assertEqual(stale.exception.code, 'conflict')
        self.assertEqual(stale.exception.current, snapshot)
        self.apply([self.edit(changes={'is_locked': True})])
        with self.assertRaises(EditError) as locked:
            self.apply([self.edit()])
        self.assertEqual(locked.exception.code, 'locked')
        for schema in schemas:
            jsonschema.validate(locked.exception.current, schema)
        self.assertEqual(set(locked.exception.current), set(snapshot))
        # The host delivery adapter still has its own authorized storage label.
        self.assertEqual(self.events[0]['entry']['folder'], 'P')
        with self.work() as work:
            stored = json.loads(work.connection.execute('SELECT result FROM edit_operations ORDER BY created_at,rowid LIMIT 1').fetchone()[0])
        self.assertEqual(stored, receipt)

    def test_import_validator_failure_rolls_back_source_creation_too(self):
        with patch.object(self.service, 'validate', side_effect=EditError('invalid', 'veto')):
            with self.assertRaises(EditError):
                self.adapter.import_units(self.actor, *self.data.document('P', 'new.json'), [{'unit_id':'1','source_text':'Source','target_text':'Target'}])
        self.assertEqual(self.adapter.entries(*self.data.document('P', 'new.json')), [])
        self.assertEqual(self.count('translator_editor_history'), 0)
        self.assertEqual(self.count('edit_operations'), 0)

    def test_each_write_failure_rolls_back_everything_and_is_retryable(self):
        for step in ('history', 'memory', 'outbox', 'record_operation'):
            with self.subTest(step=step):
                operation = uuid4().hex
                request = [self.edit()]
                with patch.object(EditsRepository, step, side_effect=RuntimeError('synthetic failure')):
                    with self.assertRaises(RuntimeError): self.apply(request, operation=operation)
                self.assertEqual(self.entry()['revision'], 0)
                for table in ('translator_editor_history','translator_edit_history','translator_translation_memory','edit_operations','edit_outbox'):
                    self.assertEqual(self.count(table), 0)
        self.apply(request, operation=operation)
        self.assertEqual(self.entry()['revision'], 1)

    def test_retry_returns_original_receipt_without_double_history_or_tm_usage(self):
        operation = uuid4().hex
        request = [self.edit()]
        result = self.apply(request, operation=operation)
        self.apply([self.edit(changes={'target_text':'Later'})])
        self.assertEqual(self.apply(request, operation=operation), result)
        self.assertEqual(self.entry()['target_text'], 'Later')
        self.assertEqual(self.count('translator_editor_history'), 2)
        with self.assertRaises(EditError) as error:
            self.apply([self.edit()], operation=operation)
        self.assertEqual(error.exception.code, 'operation_conflict')

    def test_two_simultaneous_writers_cannot_overwrite_same_revision(self):
        requests = [[self.edit(changes={'target_text': value})] for value in ('A','B')]
        def write(edits):
            try: return self.apply(edits)
            except EditError as error: return error
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, requests))
        self.assertEqual(sum(isinstance(r, EditError) and r.code == 'conflict' for r in results), 1)
        self.assertEqual(self.entry()['revision'], 1)
        self.assertEqual(self.count('translator_editor_history'), 1)

    def test_bulk_conflict_or_validator_veto_cannot_partially_commit(self):
        stale = self.edit(2)
        self.apply([self.edit(2, {'target_text':'Other writer'})])
        with self.assertRaises(EditError): self.apply([self.edit(), stale], surface='bulk')
        self.assertEqual(self.entry()['revision'], 0)
        def veto(event):
            if event['entry_id'] == 2: raise EditError('invalid', 'veto')
        self.service.validate = veto
        with self.assertRaises(EditError): self.apply([self.edit(), self.edit(2)], surface='bulk')
        self.assertEqual(self.entry()['revision'], 0)

    def test_observer_failure_cannot_report_a_committed_save_as_failure(self):
        self.adapter.observe = lambda event: (_ for _ in ()).throw(RuntimeError('offline observer'))
        self.assertTrue(self.apply()['success'])
        with self.work() as work:
            self.assertIsNone(work.connection.execute('SELECT delivered_at FROM edit_outbox').fetchone()[0])
        self.adapter.observe = self.events.append
        self.adapter.deliver()
        self.adapter.deliver()
        self.assertEqual(len(self.events), 1)

    def queue_events(self, count):
        with patch.object(self.service, 'deliver', return_value=None):
            self.adapter.import_units(self.actor, *self.data.document('P', 'queued.json'),
                [{'unit_id':str(i), 'source_text':f'Source {i}', 'order':i} for i in range(count)])
            rows = self.adapter.entries(*self.data.document('P', 'queued.json'))
            self.apply([Edit(row['project_id'], row['document_id'], row['id'], row['revision'],
                             {'target_text':f'Target {i}'}) for i, row in enumerate(rows)])
        with self.work() as work:
            return [row[0] for row in work.connection.execute('SELECT id FROM edit_outbox ORDER BY rowid')]

    def test_delivery_amortizes_receipts_without_holding_locks_during_callbacks(self):
        from contextlib import closing
        import sqlite3
        ids = self.queue_events(61)
        with self.work(write=True) as work:
            work.connection.execute('CREATE TABLE receiver_effects (event_id TEXT PRIMARY KEY)')
            work.commit()
        seen = []
        def receive(event):
            # A receiver must be able to use its own writer, outside the ack transaction.
            with closing(sqlite3.connect(self.path, timeout=0.1)) as connection:
                with connection:
                    connection.execute('INSERT INTO receiver_effects VALUES (?)', (event['event_id'],))
            seen.append(event['event_id'])
        second = []
        self.adapter.receivers = lambda: {'first':receive, 'second':lambda event:second.append(event['event_id'])}
        commit = EditUnitOfWork.commit
        with patch.object(EditUnitOfWork, 'commit', autospec=True, side_effect=commit) as commits:
            self.adapter.deliver()
        self.assertEqual(seen, ids)
        self.assertEqual(second, ids)
        self.assertEqual(self.count('receiver_effects'), 61)
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 61)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM event_deliveries WHERE attempts=1 AND delivered_at IS NOT NULL').fetchone()[0], 122)
        # A bounded page must not require one durable commit per event/receiver.
        self.assertLessEqual(commits.call_count, 8)

    def test_batch_receiver_acknowledges_individual_events_and_retains_backoff(self):
        from contextlib import closing
        import sqlite3
        ids = self.queue_events(61)
        batches, observed = [], []
        def receive(events):
            # Batch callbacks can write independently of the outbox transaction.
            with closing(sqlite3.connect(self.path, timeout=0.1)) as connection:
                with connection:
                    connection.execute('CREATE TABLE IF NOT EXISTS batch_effects (id TEXT)')
            batches.append([event['event_id'] for event in events])
            return {event['event_id'] for event in events} - {ids[0]}
        self.adapter.receivers = lambda: {'grouped':lambda event:self.fail('Batch expected'),
                                         'individual':lambda event:observed.append(event['event_id'])}
        self.adapter.batch_receivers = lambda: {'grouped':receive}
        with patch('scriptneko.adapters.editing.time.time', return_value=100):
            self.adapter.deliver(force=False)
            self.adapter.deliver(force=False)
        self.assertEqual(batches, [ids[:25], ids[25:50], ids[50:]])
        self.assertEqual(observed, ids)
        with self.work() as work:
            row = work.connection.execute("SELECT * FROM event_deliveries WHERE event_id=? AND receiver='grouped'", (ids[0],)).fetchone()
            self.assertEqual((row['attempts'], row['next_run'], row['error_code'], row['delivered_at']),
                             (1, 102, 'receiver_failed', None))
        self.adapter.batch_receivers = lambda: {'grouped':lambda events:{e['event_id'] for e in events}}
        with patch('scriptneko.adapters.editing.time.time', return_value=102):
            self.adapter.deliver(force=False)
        self.assertEqual(observed, ids)
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 61)

    def test_invalid_or_failed_batch_acknowledgement_never_discards_events(self):
        ids = self.queue_events(2)
        observed = []
        self.adapter.receivers = lambda: {'grouped':lambda event:self.fail('Batch expected'),
                                         'individual':lambda event:observed.append(event['event_id'])}
        def fail(events):
            raise RuntimeError('Synthetic batch failure')
        for receiver in (lambda events:None, lambda events:{'foreign-event'}, fail):
            with self.subTest(receiver=receiver):
                self.adapter.batch_receivers = lambda: {'grouped':receiver}
                self.adapter.deliver()
                with self.work() as work:
                    self.assertEqual(work.connection.execute("SELECT COUNT(*) FROM event_deliveries WHERE receiver='grouped' AND delivered_at IS NOT NULL").fetchone()[0], 0)
        self.assertEqual(observed, ids)
        self.adapter.batch_receivers = lambda: {'grouped':lambda events:{e['event_id'] for e in events}}
        self.adapter.deliver()
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 2)

    def test_delivery_backoff_is_per_receiver_and_other_pages_continue(self):
        ids = self.queue_events(4)
        first, second = [], []
        fail = True
        def receive(event):
            first.append(event['event_id'])
            if fail and event['event_id'] == ids[0]:
                raise RuntimeError('Synthetic receiver failure')
        self.adapter.receivers = lambda: {'first':receive, 'second':lambda event:second.append(event['event_id'])}
        with patch('scriptneko.adapters.editing.time.time', return_value=100):
            self.adapter.deliver(limit=3, force=False)
            self.adapter.deliver(limit=3, force=False)
        self.assertEqual(first, ids)
        self.assertEqual(second, ids)
        with self.work() as work:
            row = work.connection.execute("SELECT * FROM event_deliveries WHERE event_id=? AND receiver='first'", (ids[0],)).fetchone()
            self.assertEqual((row['attempts'], row['next_run'], row['error_code'], row['delivered_at']), (1, 102, 'receiver_failed', None))
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 3)
        fail = False
        with patch('scriptneko.adapters.editing.time.time', return_value=102):
            self.adapter.deliver(force=False)
        self.assertEqual(first, ids + [ids[0]])
        self.assertEqual(second, ids)
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 4)

    def test_failed_receipt_batch_replays_only_unacknowledged_receiver_after_restart(self):
        ids = self.queue_events(30)
        first, second = [], []
        receivers = lambda: {'first':lambda event:first.append(event['event_id']),
                             'second':lambda event:second.append(event['event_id'])}
        self.adapter.receivers = receivers
        commit = EditUnitOfWork.commit
        def fail_second_batch(work):
            count = work.connection.execute("SELECT COUNT(*) FROM event_deliveries WHERE receiver='second' AND delivered_at IS NOT NULL").fetchone()[0]
            if count:
                raise RuntimeError('Synthetic receipt commit failure')
            commit(work)
        with patch.object(EditUnitOfWork, 'commit', fail_second_batch):
            with self.assertRaisesRegex(RuntimeError, 'receipt commit'):
                self.adapter.deliver()
        self.assertEqual(first, ids)
        self.assertEqual(second, ids[:25])
        self.assertFalse(self.adapter.delivery_lock.locked())
        with self.work() as work:
            self.assertEqual(work.connection.execute("SELECT COUNT(*) FROM event_deliveries WHERE receiver='first' AND delivered_at IS NOT NULL").fetchone()[0], 30)
            self.assertEqual(work.connection.execute("SELECT SUM(attempts) FROM event_deliveries WHERE receiver='second'").fetchone()[0], 0)
        restarted = Editing(self.work, self.service, self.events.append)
        restarted.receivers = receivers
        restarted.deliver()
        self.assertEqual(first, ids)
        self.assertEqual(second, ids[:25] + ids)
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 30)
        self.assertEqual(self.count('translator_editor_history'), 30)
        self.assertEqual(self.count('edit_operations'), 1)

    def test_interrupted_receiver_replays_only_the_unfinished_receipt_batch(self):
        class Interrupted(BaseException):
            pass
        ids = self.queue_events(30)
        seen = []
        def receive(event):
            seen.append(event['event_id'])
            if len(seen) == 27:
                raise Interrupted()
        self.adapter.receivers = lambda: {'editor':receive}
        with self.assertRaises(Interrupted):
            self.adapter.deliver()
        self.assertFalse(self.adapter.delivery_lock.locked())
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 25)
        restarted = Editing(self.work, self.service, receive)
        restarted.deliver()
        self.assertEqual(seen, ids[:27] + ids[25:])
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0], 30)

    def test_locks_roles_resource_ownership_and_revocation_apply_to_every_surface(self):
        self.apply([self.edit(changes={'is_locked':True})])
        for surface in ('editor','native','review','bulk','copy','ai','import'):
            with self.subTest(surface=surface), self.assertRaises(EditError) as error:
                self.apply(surface=surface)
            self.assertEqual(error.exception.code, 'locked')
        self.apply([self.edit(changes={'is_locked':False})])
        member = Actor(user_id=2)
        with self.assertRaises(EditError): self.apply([self.edit(changes={'is_locked':True})], actor=member)
        with self.assertRaises(EditError): self.apply([self.edit(changes={'entry_status':'approved'})], actor=member)
        with self.assertRaises(EditError): self.apply([self.edit(3)], actor=member)
        wrong = self.edit()
        wrong = Edit(wrong.project_id, self.entry(3)['document_id'], 1, 2, {'target_text':'escape'})
        with self.assertRaises(EditError): self.apply([wrong])
        with self.work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
            work.commit()
        with self.assertRaises(EditError): self.apply()

    def test_import_never_refills_a_deliberately_cleared_target(self):
        self.apply([self.edit(changes={'target_text':''})])
        conflicts = self.adapter.import_units(self.actor, *self.data.document('P', 'a.json'), [{'unit_id':'54.660','source_text':'Hot outside','target_text':'Gorąco'}])
        self.assertEqual(self.entry()['target_text'], '')
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(self.entry()['revision'], 1)

    def test_new_import_translation_uses_same_validator_history_and_memory(self):
        calls = []
        self.service.validate = calls.append
        self.adapter.import_units(self.actor, *self.data.document('P', 'new.json'), [{'unit_id':'external.key','source_text':'Source','target_text':'Target'}])
        self.assertEqual(calls[0]['surface'], 'import')
        self.assertEqual(self.count('translator_editor_history'), 1)
        self.assertEqual(self.count('translator_translation_memory'), 1)

    def test_guest_permission_is_rechecked_against_current_password_and_settings(self):
        with self.work(write=True) as work:
            work.connection.execute("UPDATE projects SET metadata=? WHERE folder='P'", (json.dumps({'folder':'P','allow_guest_edit':True}),))
            work.commit()
        guest = Actor(guest_key='synthetic-session')
        self.apply(actor=guest)
        with self.work(write=True) as work:
            work.connection.execute("UPDATE projects SET metadata=? WHERE folder='P'", (json.dumps({'folder':'P','allow_guest_edit':False}),))
            work.commit()
        with self.assertRaises(EditError): self.apply(actor=guest)


if __name__ == '__main__': unittest.main()
