"""Synthetic pre-adoption state, crash/retry, and no dispatch of unverified work."""
from fixture_data import fixture_project_id, fixture_source

from fixture_data import FixtureData
import json
from unittest.mock import patch

import test_plugin_app as fixture
from scriptneko.bootstrap.queue_migration import migrate_queue, progress_ids, MAX_MARKER_BYTES
from scriptneko.adapters.persistence.queue_baselines import BaselinesRepository
from scriptneko.services.edits import Actor
from scriptneko.services.jobs import JobError
from tools.queue_migration import resolve
from scriptneko import create_app
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.bootstrap.recovery import create_backup, restore_backup
from pathlib import Path
import subprocess
import sys
import os


class QueueMigrationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.pid = fixture.project_id()
        self.path = self.runtime.paths.projects / 'Fixture/a.json'
        self.path.write_text(json.dumps({'entries': [{'id': 'one', 'text': 'Hello'},
                                                    {'id': 'two', 'text': 'World'}]}), encoding='utf-8')
        self.marker = self.path.parent / 'output/a.json.progress'
        self.marker.parent.mkdir(exist_ok=True)
        # Model an installation immediately after schema 23, before file adoption.
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE queue_adoption SET completed=0')
            work.commit()

    def save(self, *ids):
        self.runtime.editing.import_units(Actor(1), *FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'), [
            dict(unit_id=uid, source_text=text, target_text='', order=index)
            for index, (uid, text) in enumerate((('one', 'Hello'), ('two', 'World'))) if uid in ids])

    def baseline(self):
        return self.runtime.queue_baselines.read(self.pid, 'a.json')

    def test_partial_empty_target_is_preserved_and_only_remaining_unit_is_billed(self):
        self.save('one')
        self.marker.write_text('["one"]', encoding='utf-8')
        migrate_queue(self.runtime)
        self.assertEqual(self.baseline()['issues'], [])
        self.assertEqual(set(self.baseline()['completed']), {'one'})
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1)
        self.assertEqual(job['completed_units'], 1)
        with patch.object(self.runtime.jobs, 'execute', return_value={'two': 'Translation'}) as provider:
            for _ in range(5):
                self.runtime.jobs.run_once(job['id'])
            provider.assert_called_once()
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'], 'completed')
        targets = {e['unit_id']: e['target_text'] for e in self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))}
        self.assertEqual(targets, {'one': '', 'two': 'Translation'})
        fresh = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1, fresh=True)
        self.assertEqual(fresh['completed_units'], 0)

    def test_done_requires_saved_targets_and_blocks_both_global_and_file_start(self):
        self.path.with_name('a.json.done').touch()
        migrate_queue(self.runtime)
        self.assertIn('unconfirmed_translation', self.baseline()['issues'])
        with self.assertRaisesRegex(JobError, 'Historical translation'):
            self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1)
        client = self.runtime.app.test_client(); fixture.authenticate(client)
        preview = client.post('/api/v1/job-queue/preview', json={})
        self.assertEqual(preview.status_code, 200, preview.json)
        self.assertEqual(preview.json['files'][0]['status'], 'rejected')
        dashboard = client.get('/api/v1/dashboard').json
        self.assertEqual(dashboard['projects'][fixture_project_id(self.runtime, 'Fixture')]['files']['a.json']['status'], 'error')
        self.save('one', 'two')
        resolve(self.runtime, self.pid, 'a.json')
        self.assertEqual(self.baseline()['issues'], [])
        self.assertEqual(client.post('/api/v1/job-queue/preview', json={}).json['total'], 0)
        self.assertEqual(client.get('/api/v1/dashboard').json['projects'][fixture_project_id(self.runtime, 'Fixture')]['files']['a.json']['status'], 'completed')

    def test_restart_does_not_reread_changed_or_deleted_sidecars(self):
        self.save('one')
        self.marker.write_text('["one"]', encoding='utf-8')
        migrate_queue(self.runtime)
        before = self.baseline()
        self.marker.write_text('broken later', encoding='utf-8')
        with patch('scriptneko.bootstrap.queue_migration.inventory', side_effect=AssertionError('Repeated scan')):
            migrate_queue(self.runtime)
        self.assertEqual(self.baseline(), before)
        self.marker.unlink()
        prepared = self.runtime.jobs.prepare_file(*fixture_source(self.runtime, self.path), {}, 'fixture')
        self.assertEqual(set(prepared['completed_targets']), {'one'})

    def test_explicit_release_removes_dashboard_baseline_without_cache_invalidation(self):
        self.save('one', 'two')
        self.path.with_name('a.json.done').touch()
        migrate_queue(self.runtime)
        client = self.runtime.app.test_client()
        fixture.authenticate(client)
        def state():
            return client.get('/api/v1/dashboard').json['projects'][self.pid]['files']['a.json']['status']
        self.assertEqual(state(), 'completed')
        resolve(self.runtime, self.pid, 'a.json', retry=True)
        self.assertEqual(state(), 'pending')

    def test_transaction_failure_keeps_pending_ledger_and_retry_imports_once(self):
        self.save('one'); self.marker.write_text('["one"]', encoding='utf-8')
        original = BaselinesRepository.save
        def fail(repo, *args):
            original(repo, *args)
            raise OSError('Synthetic interruption before commit')
        with patch.object(BaselinesRepository, 'save', fail), self.assertRaises(OSError):
            migrate_queue(self.runtime)
        self.assertIsNone(self.baseline())
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT completed FROM queue_adoption').fetchone()[0], 0)
        migrate_queue(self.runtime)
        self.assertEqual(set(self.baseline()['completed']), {'one'})

    def test_invalid_marker_is_a_conflict_until_explicit_release(self):
        self.save('one'); self.marker.write_text('["one", true]', encoding='utf-8')
        migrate_queue(self.runtime)
        self.assertIn('invalid_progress', self.baseline()['issues'])
        resolve(self.runtime, self.pid, 'a.json')
        self.assertIn('invalid_progress', self.baseline()['issues'])
        with self.assertRaises(JobError):
            self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1)
        resolve(self.runtime, self.pid, 'a.json', retry=True)
        self.assertEqual(self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1)['completed_units'], 0)
        self.assertEqual(self.marker.read_text(encoding='utf-8'), '["one", true]')

    def test_changed_source_and_changed_target_block_reuse(self):
        self.save('one'); self.marker.write_text('["one"]', encoding='utf-8')
        migrate_queue(self.runtime)
        original = self.path.read_bytes()
        self.path.write_text('{"entries":[]}', encoding='utf-8')
        with self.assertRaises(JobError):
            self.runtime.jobs.prepare_file(*fixture_source(self.runtime, self.path), {}, 'fixture')
        self.path.write_bytes(original)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_editor_entries SET target_text=NULL WHERE unit_id='one'")
            work.commit()
        with self.assertRaises(JobError):
            self.runtime.jobs.prepare_file(*fixture_source(self.runtime, self.path), {}, 'fixture')

    def test_durable_job_is_authoritative_even_with_corrupt_marker(self):
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1)
        self.marker.write_text('{broken', encoding='utf-8')
        migrate_queue(self.runtime)
        self.assertEqual(self.baseline()['resolution'], 'existing_job')
        self.assertEqual(self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1)['id'], job['id'])

    def test_marker_changes_during_capture_roll_back(self):
        self.marker.write_text('["one"]', encoding='utf-8')
        from scriptneko.bootstrap import queue_migration
        original = queue_migration.capture
        def mutate(*args):
            result = original(*args)
            self.marker.write_text('["two"]', encoding='utf-8')
            return result
        with patch.object(queue_migration, 'capture', mutate), self.assertRaises(RuntimeError):
            migrate_queue(self.runtime)
        self.assertIsNone(self.baseline())

    def test_strict_progress_parser(self):
        self.assertEqual(progress_ids(b'["001", 1, "1"]'), ['001', '1'])
        for raw in (b'{}', b'[true]', b'[1.5]', b'[null]', b'[[1]]', b'["one",{}]',
                    b'\xff', b'[' * 2000, b' ' * (MAX_MARKER_BYTES + 1)):
            with self.subTest(raw=raw[:20]), self.assertRaises(ValueError):
                progress_ids(raw)

    def test_v22_factory_upgrade_restart_backup_and_restore_preserve_baseline(self):
        import shutil
        import tempfile
        from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
        self.marker.write_text('["one"]', encoding='utf-8')
        source_root = self.runtime.paths.root
        self.runtime.close()
        temporary = tempfile.TemporaryDirectory(prefix='neko-v22-queue-')
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        # Build a genuine V22 installation, including its original relation
        # columns. Removing newer ledger rows would counterfeit an old schema.
        shutil.copytree(source_root, root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('translator.db', 'translator.db-wal',
                                                     'translator.db-shm', '.scriptneko.lock'))
        migrate(root / 'translator.db', projects_file=root / 'projects.json', migrations=MIGRATIONS[:22])
        with connect(root / 'translator.db') as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin')")
            conn.execute("INSERT INTO translator_editor_entries(project_folder,file_key,unit_id,source_text,target_text,revision) VALUES ('Fixture','a.json','one','Hello','',1)")
            self.pid = conn.execute("SELECT id FROM projects WHERE folder='Fixture'").fetchone()[0]
        runtime = create_app(root, environ={}, testing=True).extensions['scriptneko']
        try:
            expected = runtime.queue_baselines.read(self.pid, 'a.json')
            self.assertEqual(set(expected['completed']), {'one'})
            self.marker.write_text('changed after adoption', encoding='utf-8')
        finally:
            runtime.close()
        code = {name: fixture.ROOT / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
        archive = root.parent / (root.name + '-queue.zip')
        self.addCleanup(archive.unlink, missing_ok=True)
        # Fixture teardown owns only root; a separate TemporaryDirectory owns the restore.
        import tempfile
        restored_owner = tempfile.TemporaryDirectory(prefix='neko queue restore ')
        self.addCleanup(restored_owner.cleanup)
        restored = Path(restored_owner.name) / 'copy'
        create_backup(root, archive, code_files=code, version='test')
        restore_backup(archive, restored)
        for directory in (root, restored / 'data'):
            with patch('scriptneko.bootstrap.queue_migration.inventory', side_effect=AssertionError('Repeated scan')):
                runtime = create_app(directory, environ={}, testing=True).extensions['scriptneko']
            try:
                self.assertEqual(runtime.queue_baselines.read(self.pid, 'a.json'), expected)
                prepared = runtime.jobs.prepare_file(*fixture_source(runtime, runtime.paths.projects / 'Fixture/a.json'), {}, 'fixture')
                self.assertEqual(set(prepared['completed_targets']), {'one'})
            finally:
                runtime.close()

    def test_process_death_before_commit_leaves_adoption_resumable(self):
        self.save('one'); self.marker.write_text('["one"]', encoding='utf-8')
        root = self.runtime.paths.root
        self.runtime.close()
        code = '''import os, sys
from scriptneko.adapters.persistence.queue_baselines import BaselinesRepository
original = BaselinesRepository.save
def die(self, *args):
    original(self, *args)
    os._exit(29)
BaselinesRepository.save = die
from scriptneko import create_app
create_app(sys.argv[1], environ={}, testing=True)
'''
        result = subprocess.run([sys.executable, '-c', code, str(root)], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 29, result.stderr)
        runtime = create_app(root, environ={}, testing=True).extensions['scriptneko']
        try:
            self.assertEqual(set(runtime.queue_baselines.read(self.pid, 'a.json')['completed']), {'one'})
        finally:
            runtime.close()

    def test_unknown_ids_and_unreadable_source_remain_reported(self):
        self.marker.write_text('["missing"]', encoding='utf-8')
        migrate_queue(self.runtime)
        self.assertIn('unknown_unit', self.baseline()['issues'])
        self.path.unlink()
        resolve(self.runtime, self.pid, 'a.json')
        self.assertIn('source_unavailable', self.baseline()['issues'])

    def test_case_collisions_are_not_merged(self):
        if os.name == 'nt':
            self.skipTest('Requires a case-sensitive filesystem; covered on Linux')
        (self.path.parent / 'A.json').write_bytes(self.path.read_bytes())
        self.marker.write_text('["one"]', encoding='utf-8')
        migrate_queue(self.runtime)
        self.assertIn('case_collision', self.baseline()['issues'])

    def test_publish_rechecks_initial_state_in_its_transaction(self):
        self.save('one'); self.marker.write_text('["one"]', encoding='utf-8')
        migrate_queue(self.runtime)
        prepared = self.runtime.jobs.prepare_file(*fixture_source(self.runtime, self.path), {}, 'fixture')
        resolve(self.runtime, self.pid, 'a.json', retry=True)
        with self.runtime.edit_work(write=True) as work, self.assertRaises(JobError):
            self.runtime.jobs.publish_file(work, prepared, 1, self.pid)

    def test_offline_cli_reports_conflicts_and_requires_explicit_retry_confirmation(self):
        self.marker.write_text('["one"]', encoding='utf-8')
        root = self.runtime.paths.root
        self.runtime.close()
        command = [sys.executable, str(fixture.ROOT / 'tools/queue_migration.py'), '--data-dir', str(root)]
        report = subprocess.run([*command, 'report'], capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn('unconfirmed_translation', json.loads(report.stdout)[0]['issues'])
        release = [*command, 'release', '--project-id', self.pid, '--file-key', 'a.json']
        missing = subprocess.run(release, capture_output=True, timeout=15)
        self.assertEqual(missing.returncode, 2)
        accepted = subprocess.run([*release, '--confirm-retranslation'], capture_output=True,
                                  text=True, encoding='utf-8', timeout=30)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertTrue(json.loads(accepted.stdout)['released'])
        with connect(root / 'translator.db') as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM translation_jobs').fetchone()[0], 0)

    def test_linked_marker_is_not_followed_and_does_not_complete_migration(self):
        target = self.path.parent / 'synthetic-outside-marker.txt'
        target.write_text('["one"]', encoding='utf-8')
        try:
            self.marker.symlink_to(target)
        except OSError:
            self.skipTest('OS does not permit creating symlinks')
        with self.assertRaises(ValueError):
            migrate_queue(self.runtime)
        self.assertIsNone(self.baseline())
        self.assertEqual(target.read_text(encoding='utf-8'), '["one"]')

    def test_missing_recipe_retains_claimed_ids_for_later_reconciliation(self):
        self.save('one'); self.marker.write_text('["one"]', encoding='utf-8')
        with patch.object(self.runtime.templates, 'get_template_for_file', return_value=None):
            migrate_queue(self.runtime)
        self.assertEqual(self.baseline()['requested'], ['one'])
        self.assertIn('recipe_unavailable', self.baseline()['issues'])
        self.marker.unlink()
        resolve(self.runtime, self.pid, 'a.json')
        self.assertEqual(self.baseline()['issues'], [])
        self.assertEqual(set(self.baseline()['completed']), {'one'})
