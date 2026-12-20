# SPDX-License-Identifier: GPL-3.0-only
"""The native writer shares permissions but keeps a normal receipt per frame."""
from contextlib import contextmanager
import sqlite3
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_graphic_capacity as fixture
from scriptneko.adapters.persistence.project_graphics import native_graphics_writer
from scriptneko.services.edits import Actor, EditError


class NativeGraphicBatchTests(TestCase):
    def setUp(self):
        self.host = fixture.GraphicCapacityTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.service, self.actor, self.project = self.host.service, self.host.actor, self.host.project
        self.events = []
        self.service.changed = lambda project, graphic: self.events.append((project, graphic))

    def batch(self, work):
        return self.service.native_import_batch(work, self.actor, self.project)

    def test_reuse_keeps_only_the_connection_and_rechecks_capacity_and_permissions(self):
        limit = [self.host.red['size'] * 2]

        def factory(*, write):
            return self.service.work(write=write, project_byte_limit=lambda: limit[0])

        with native_graphics_writer(factory) as writer:
            with writer(write=True) as first:
                connection = first.connection
                with self.batch(first):
                    added = self.host.add(first)
                first.commit()
            self.assertFalse(connection.in_transaction)
            self.assertIsNone(first.connection)
            self.assertEqual(self.events, [(self.project, added['graphic']['id'])])
            limit[0] = self.host.red['size']
            with writer(write=True) as second:
                self.assertIs(second.connection, connection)
                self.assertIsNot(first.graphics, second.graphics)
                self.assertIsNot(first.projects, second.projects)
                with self.assertRaises(EditError) as denied, self.batch(second):
                    self.host.add(second)
                self.assertEqual(denied.exception.code, 'too_large')
            # No lock or snapshot may survive the batch, including a failed one.
            with self.service.work(write=True) as other:
                other.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=?', (self.actor.user_id,))
                other.commit()
            with writer(write=True) as third, self.assertRaises(EditError) as revoked, self.batch(third):
                self.fail('accepted a revoked account')
            self.assertEqual(revoked.exception.code, 'forbidden')
        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute('SELECT 1')
        with self.assertRaises(ValueError), writer(write=True):
            self.fail('reopened a closed native writer')

    def test_reuse_rolls_back_abandoned_batches_and_failed_commits_including_effects(self):
        with native_graphics_writer(self.service.work) as writer:
            with writer(write=True) as forgotten, self.batch(forgotten):
                connection = forgotten.connection
                self.host.add(forgotten)
            self.assertFalse(connection.in_transaction)
            with self.assertRaises(sqlite3.IntegrityError), writer(write=True) as failed:
                with self.batch(failed):
                    item = self.host.add(failed)
                # The deferrable source reference must fail at COMMIT.
                failed.connection.execute('UPDATE project_graphics SET current_source_version_id=? WHERE id=?',
                                          (uuid4().hex, item['graphic']['id']))
                failed.commit()
            self.assertFalse(connection.in_transaction)
            self.assertFalse(connection._boundary_held)
            self.assertFalse(self.events)
            with writer(write=True) as next_work:
                self.assertIs(next_work.connection, connection)
                self.assertEqual(self.host.usage(next_work), (0, 0, 0))
                with self.batch(next_work):
                    committed = self.host.add(next_work)
                next_work.commit()
            self.assertEqual(self.events, [(self.project, committed['graphic']['id'])])

    def test_native_writer_preserves_decorated_factories_and_rejects_nested_work(self):
        calls = []

        @contextmanager
        def factory(*, write):
            with self.service.work(write=write) as work:
                calls.append('enter')
                try:
                    yield work
                finally:
                    calls.append('exit')

        with native_graphics_writer(factory) as writer:
            with self.assertRaises(ValueError), writer(write=False):
                self.fail('accepted read on a native writer')
            with writer(write=True) as work:
                with self.assertRaises(ValueError), writer(write=True):
                    self.fail('accepted nested native writer')
                with self.batch(work):
                    self.host.add(work)
                work.commit()
            with writer(write=True) as work:
                self.assertEqual(self.host.usage(work)[0], 1)
        self.assertEqual(calls, ['enter', 'exit', 'enter', 'exit'])

    def test_keepalive_does_not_hold_a_snapshot_or_writer_between_batches(self):
        from contextlib import closing
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from scriptneko.adapters.persistence.sqlite import keep_wal_open, UnitOfWork

        with TemporaryDirectory() as root:
            path = Path(root) / 'test.sqlite'
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
                db.execute('CREATE TABLE queued(value INTEGER)')
            with keep_wal_open(path):
                for i in range(2):
                    with UnitOfWork(path, write=True) as work:
                        work.connection.execute('INSERT INTO queued VALUES (?)', (i,))
                        work.commit()
                    self.assertTrue(Path(str(path) + '-wal').exists())
                    with closing(sqlite3.connect(path, timeout=0)) as db:
                        self.assertEqual(db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone(), (0, 0, 0))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM queued').fetchone()[0], 2)

    def test_receipts_match_full_read_and_replay_with_one_authorization(self):
        commands = [dict(operation_id=uuid4().hex, name='Frame', category='native', game_path=f'frames/{n}.png')
                    for n in range(8)]
        commands[1]['locale'] = 'en'
        image = self.host.red
        with self.service.work(write=True) as work:
            with patch.object(work.graphics, 'authorize', wraps=work.graphics.authorize) as auth, \
                    patch.object(work.projects, 'get', wraps=work.projects.get) as project, \
                    self.batch(work):
                statements = []
                work.connection.set_trace_callback(statements.append)
                receipts = [self.service.import_asset_prepared_in_work(work, self.actor, self.project, cmd, image)
                            for cmd in commands]
                work.connection.set_trace_callback(None)
                auth.assert_called_once_with(self.actor, self.project, 'edit')
                project.assert_called_once_with(self.project)
                selects = [sql for sql in statements if sql.lstrip().upper().startswith('SELECT')]
                # Per frame only the operation and blob are looked up. Both
                # quota aggregates run once over the entire writer scope.
                self.assertEqual(len(selects), 2 * len(commands) + 2)
                self.assertEqual(self.service.import_asset_prepared_in_work(
                    work, self.actor, self.project, commands[0], image), receipts[0])
            self.assertEqual(self.host.usage(work), (len(commands), len(commands) * image['size'], image['size']))
            self.assertFalse(self.events)
            work.commit()
        self.assertEqual(self.events, [(self.project, item['graphic']['id']) for item in receipts])
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('PRAGMA foreign_key_check').fetchall(), [])
            for cmd, item in zip(commands, receipts, strict=True):
                graphic = self.service._graphic(work, self.project, item['graphic']['id'], 'pl', self.actor)
                self.assertEqual(item, dict(success=True, operation_id=cmd['operation_id'],
                                            graphic=graphic, version=graphic['source']))
                self.assertIs(item['graphic']['purged'], False)
                self.assertIs(item['graphic']['archived'], False)
                self.assertEqual(item['version']['locale'], cmd.get('locale', self.host.fixture.metadata['source_locale']))
                self.assertEqual(self.service.import_asset_receipt_in_work(
                    work, self.actor, self.project, cmd, filename=image['filename'], source_digest=image['sha256']), item)

    def test_conflict_rolls_back_only_batch_including_callbacks_and_capacity(self):
        with self.service.work(write=True) as work:
            prior = self.host.add(work)
            with self.assertRaises(EditError) as rejected, self.batch(work):
                current = self.host.add(work, self.host.blue)
                self.host.add(work, self.host.red, operation=current['operation_id'])
            self.assertEqual(rejected.exception.code, 'operation_conflict')
            self.assertEqual(self.host.usage(work), (1, self.host.red['size'], self.host.red['size']))
            self.assertEqual(work.graphics.capacity.projects, {})
            with self.batch(work):
                again = self.host.add(work, self.host.blue, operation=current['operation_id'])
            self.assertNotEqual(again['graphic']['id'], current['graphic']['id'])
            work.commit()
        self.assertEqual(self.events, [(self.project, item['graphic']['id']) for item in (prior, again)])

    def test_context_does_not_authorize_another_actor_project_or_a_revoked_account(self):
        with self.service.work(write=True) as work, self.batch(work):
            values = dict(name='frame', operation_id=uuid4().hex)
            image = self.host.red
            self.service.import_asset_prepared_in_work(work, self.actor, self.project, values, image)
            with patch.object(work.graphics, 'receipt', side_effect=AssertionError('unauthorized receipt')):
                for actor, project, code in ((Actor(2), self.project, 'forbidden'),
                                             (self.actor, uuid4().hex, 'not_found')):
                    with self.assertRaises(EditError) as rejected:
                        self.service.import_asset_prepared_in_work(work, actor, project, values, image)
                    self.assertEqual(rejected.exception.code, code)
                work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=?', (self.actor.user_id,))
                with self.assertRaises(EditError) as rejected:
                    self.service.import_asset_prepared_in_work(work, self.actor, self.project, values, image)
                self.assertEqual(rejected.exception.code, 'forbidden')

    def test_only_active_writer_and_no_commit_inside_context(self):
        with self.service.work() as reader, self.assertRaises(ValueError), self.batch(reader):
            self.fail('accepted a read transaction')
        with self.service.work(write=True) as work:
            with self.assertRaises(ValueError), self.batch(work):
                self.host.add(work)
                work.commit()
            self.assertEqual(self.host.usage(work), (0, 0, 0))
            work.commit()
            with self.assertRaises(ValueError), self.batch(work):
                self.fail('accepted a completed writer')
        self.assertFalse(self.events)

    def test_assigned_import_uses_authoritative_member_and_username(self):
        with self.service.work(write=True) as work, self.batch(work):
            result = self.service.import_asset_prepared_in_work(
                work, self.actor, self.project, dict(operation_id=uuid4().hex, name='frame', assigned_to=self.actor.user_id),
                self.host.blue)
            self.assertEqual(result['graphic']['assignee_username'], result['graphic']['creator_username'])
            with self.assertRaises(EditError) as denied:
                self.service.import_asset_prepared_in_work(
                    work, self.actor, self.project, dict(operation_id=uuid4().hex, name='frame', assigned_to=9999),
                    self.host.blue)
            self.assertEqual(denied.exception.code, 'forbidden')
