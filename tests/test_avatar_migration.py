"""Synthetic avatar adoption: exact ownership, crash recovery and no fallback."""
from fixture_data import FixtureData
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

import test_plugin_app as fixture
from scriptneko import create_app
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.speaker_avatars import destination
from scriptneko.bootstrap.avatar_migration import migrate_avatars
from scriptneko.bootstrap.recovery import create_backup, restore_backup
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.speakers import speaker_id
from test_collaboration_http import PNG
from test_recipe_definitions import frozen_database
from tools.avatar_migration import assign, ignore, report, scan

# Child processes include interpreter startup and bundled plugin discovery.
APP_START_TIMEOUT = 120


class AvatarMigrationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.pid = fixture.project_id()
        self.root = self.runtime.paths.root
        self.images = self.runtime.paths.projects / 'Fixture/postacie'
        self.images.mkdir()
        self.names = ['Alice', 'A.B', "Bob's", 'Bob_s', '日本語']
        self.runtime.editing.import_units(Actor(1), *FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'), [
            dict(unit_id=str(i), source_text='Hello', speaker=name, order=i) for i, name in enumerate(self.names)])
        with self.runtime.project_work(write=True) as work:
            work.connection.execute('UPDATE avatar_adoption SET captured=0')
            work.commit()

    def migrate(self):
        migrate_avatars(self.runtime.project_work, self.runtime.paths.projects)

    def target(self, name='Alice'):
        return destination(self.images, name)

    def records(self):
        return report(self.runtime)

    def test_unique_aliases_are_copied_byte_for_byte_and_originals_stay(self):
        for name in ('Alice.png', 'A_B.JPG', '___.gif'):
            (self.images / name).write_bytes(PNG)
        self.migrate()
        self.assertEqual({row['state'] for row in self.records()}, {'published'})
        for name in ('Alice', 'A.B', '日本語'):
            self.assertEqual(self.target(name).read_bytes(), PNG)
        self.assertEqual((self.images / 'A_B.JPG').read_bytes(), PNG)
        self.assertEqual(len(list(self.images.glob('.avatars-v2/.avatar-import-*'))), 0)

    def test_alias_and_extension_collisions_are_blocked_without_arbitrary_choice(self):
        for name in ('Bob_s.png', 'Alice.png', 'Alice.jpg', 'Unknown.png'):
            (self.images / name).write_bytes(PNG)
        self.migrate()
        issues = {row['source']: row['issue'] for row in self.records()}
        self.assertEqual(issues, {'Bob_s.png': 'ambiguous_speaker', 'Alice.png': 'ambiguous_source',
                                  'Alice.jpg': 'ambiguous_source', 'Unknown.png': 'unknown_speaker'})
        self.assertFalse(self.target().exists())
        self.assertFalse(any(row['has_avatar'] for row in self.runtime.speakers.list(Actor(1), self.pid)['speakers']))

    def test_current_image_wins_and_completed_migration_never_reads_old_files_again(self):
        (self.images / 'Alice.png').write_bytes(PNG)
        self.target().parent.mkdir()
        self.target().write_bytes(PNG + b'newer')
        self.migrate()
        self.assertEqual(self.records()[0]['state'], 'kept')
        self.assertEqual(self.target().read_bytes(), PNG + b'newer')
        original = self.records()
        self.target().unlink()
        with patch('scriptneko.bootstrap.avatar_migration.inventory', side_effect=AssertionError('Repeated scan')):
            self.migrate()
        self.assertEqual(self.records(), original)
        self.assertFalse(self.target().exists())
        self.assertFalse(next(row for row in self.runtime.speakers.list(Actor(1), self.pid)['speakers'] if row['speaker'] == 'Alice')['has_avatar'])

    def test_corrupt_oversized_and_linked_sources_never_publish(self):
        (self.images / 'Alice.png').write_bytes(b'\x89PNG\r\n\x1a\nbroken')
        (self.images / 'A_B.png').write_bytes(PNG + b'x' * (5 * 1024 * 1024))
        self.migrate()
        self.assertEqual({row['issue'] for row in self.records()}, {'invalid', 'too_large'})
        self.assertFalse(self.target().exists())

    def test_capture_failure_rolls_back_intents_and_does_not_publish_any_file(self):
        (self.images / 'Alice.png').write_bytes(PNG)
        with patch.object(ProjectsUnitOfWork, 'commit', side_effect=sqlite3.OperationalError('Failure')), self.assertRaises(sqlite3.OperationalError):
            self.migrate()
        self.assertEqual(self.records(), [])
        self.assertFalse(self.target().exists())
        self.migrate()
        self.assertEqual(self.records()[0]['state'], 'published')

    def test_commit_failure_after_publication_resumes_from_exact_target_without_source(self):
        source = self.images / 'Alice.png'
        source.write_bytes(PNG)
        commit, count = ProjectsUnitOfWork.commit, 0
        def failing(work):
            nonlocal count
            count += 1
            if count == 2:
                raise sqlite3.OperationalError('After publication')
            commit(work)
        with patch.object(ProjectsUnitOfWork, 'commit', failing), self.assertRaises(sqlite3.OperationalError):
            self.migrate()
        self.assertEqual(self.records()[0]['state'], 'pending')
        self.assertEqual(self.target().read_bytes(), PNG)
        source.unlink()
        self.migrate()
        self.assertEqual(self.records()[0]['state'], 'published')

    def test_target_created_during_publication_is_never_overwritten(self):
        from scriptneko.bootstrap import avatar_migration
        (self.images / 'Alice.png').write_bytes(PNG)
        publish = avatar_migration.publish_new
        def race(target, data, identity):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(PNG + b'other writer')
            publish(target, data, identity)
        with patch.object(avatar_migration, 'publish_new', race):
            self.migrate()
        self.assertEqual(self.target().read_bytes(), PNG + b'other writer')
        self.assertEqual(self.records()[0]['state'], 'blocked')
        self.assertFalse(list(self.target().parent.glob('.avatar-import-*')))

    def test_source_changed_after_capture_is_held_until_explicit_assignment(self):
        from scriptneko.bootstrap import avatar_migration
        source = self.images / 'Alice.png'
        source.write_bytes(PNG)
        with patch.object(avatar_migration, 'finish'):
            self.migrate()
        source.write_bytes(PNG + b'corrected')
        self.migrate()
        row = self.records()[0]
        self.assertEqual(row['issue'], 'source_changed')
        assign(self.runtime, row['import_id'], speaker_id('Alice'))
        self.assertEqual(self.target().read_bytes(), PNG + b'corrected')
        self.assertEqual(self.records()[0]['evidence']['read_sha256'], sha256(PNG).hexdigest())
        with self.runtime.project_work() as work:
            self.assertGreater(work.connection.execute('SELECT COUNT(*) FROM avatar_import_events').fetchone()[0], 3)

    def test_manual_assignment_keep_and_ignore_preserve_original_and_current_images(self):
        (self.images / 'Bob_s.png').write_bytes(PNG)
        (self.images / 'Other.png').write_bytes(PNG + b'old')
        self.migrate()
        rows = {row['source']: row for row in self.records()}
        assign(self.runtime, rows['Bob_s.png']['import_id'], speaker_id("Bob's"))
        self.assertEqual(self.target("Bob's").read_bytes(), PNG)
        self.assertFalse(self.target('Bob_s').exists())
        with self.assertRaises(ValueError):
            assign(self.runtime, rows['Other.png']['import_id'], speaker_id("Bob's"))
        assign(self.runtime, rows['Other.png']['import_id'], speaker_id("Bob's"), keep=True)
        self.assertEqual(self.target("Bob's").read_bytes(), PNG)
        (self.images / 'Unused.png').write_bytes(PNG)
        scan(self.runtime, self.pid)
        row = next(row for row in self.records() if row['source'] == 'Unused.png')
        ignore(self.runtime, row['import_id'])
        self.assertEqual(self.records()[-1]['state'], 'ignored')
        self.assertEqual((self.images / 'Unused.png').read_bytes(), PNG)

    def test_zip_import_captures_unknown_owners_then_allows_explicit_assignment(self):
        from test_project_imports import archive
        content = archive([('scene.json', '{}'), ('postacie/Alice.png', PNG)])
        result, created = self.runtime.project_imports.upload(1, dict(name='Imported', folder='Imported', upload_id='a'*32), BytesIO(content))
        pid = result['project']['id']
        self.assertTrue(created)
        row = next(row for row in self.records() if row['project_id'] == pid)
        self.assertEqual(row['issue'], 'unknown_speaker')
        self.runtime.editing.import_units(Actor(1), *FixtureData(self.runtime.paths.database).document('Imported', 'scene.json'), [dict(unit_id='one', source_text='Hello', speaker='Alice')])
        assign(self.runtime, row['import_id'], speaker_id('Alice'))
        character_id = next(row['character_id'] for row in self.runtime.speakers.list(Actor(1), pid)['speakers'] if row['speaker'] == 'Alice')
        self.assertEqual(self.runtime.character_portraits.content(Actor(1), pid, character_id)[0], PNG)
        self.runtime.project_imports.upload(1, dict(name='Imported', folder='Imported', upload_id='a'*32), BytesIO(content))
        self.assertEqual(len([row for row in self.records() if row['project_id'] == pid]), 1)

    def test_factory_v24_upgrade_process_death_after_link_and_backup_restore(self):
        (self.images / 'Alice.png').write_bytes(PNG)
        self.runtime.close()
        frozen_database(self.runtime.paths.database, self.runtime.paths.projects_config, 24)
        code = '''import os,sys
from unittest.mock import patch
from scriptneko import create_app
from scriptneko.bootstrap import avatar_migration
original = avatar_migration.publish_new
def interrupted(*args):
    original(*args)
    os._exit(73)
with patch.object(avatar_migration, 'publish_new', interrupted):
    create_app(sys.argv[1], environ={}, testing=True)
'''
        child = subprocess.run([sys.executable, '-c', code, str(self.root)], capture_output=True,
                               timeout=APP_START_TIMEOUT)
        self.assertEqual(child.returncode, 73, child.stderr.decode(errors='replace'))
        self.assertEqual(self.records()[0]['state'], 'pending')
        self.assertEqual(self.target().read_bytes(), PNG)
        with tempfile.TemporaryDirectory() as temporary:
            archive, restored = Path(temporary) / 'backup.zip', Path(temporary) / 'restored'
            files = {name: fixture.ROOT / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
            create_backup(self.root, archive, code_files=files, version='test')
            restore_backup(archive, restored)
            for root in (self.root, restored / 'data'):
                runtime = create_app(root, environ={}, testing=True).extensions['scriptneko']
                try:
                    self.assertEqual(report(runtime)[0]['state'], 'published')
                    character_id = next(row['character_id'] for row in runtime.speakers.list(Actor(1), self.pid)['speakers'] if row['speaker'] == 'Alice')
                    self.assertEqual(runtime.character_portraits.content(Actor(1), self.pid, character_id)[0], PNG)
                finally:
                    runtime.close()

    def test_cli_requires_offline_lease_and_does_not_start_jobs(self):
        (self.images / 'Bob_s.png').write_bytes(PNG)
        command = [sys.executable, str(fixture.ROOT / 'tools/avatar_migration.py'), '--data-dir', str(self.root)]
        def run(*args):
            return subprocess.run(command + list(args), capture_output=True, text=True, encoding='utf-8',
                                  timeout=APP_START_TIMEOUT)
        self.assertEqual(run('report').returncode, 1)
        self.runtime.close()
        result = run('report')
        self.assertEqual(result.returncode, 0, result.stderr)
        identity = str(json.loads(result.stdout)[0]['import_id'])
        result = run('assign', '--import-id', identity, '--speaker-id', speaker_id("Bob's"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)[0]['state'], 'published')
        self.assertEqual(run('assign', '--import-id', identity, '--speaker-id', speaker_id('Bob_s')).returncode, 1)
        (self.images / 'Unknown.png').write_bytes(PNG)
        scanned = run('scan', '--project-id', self.pid)
        self.assertEqual(scanned.returncode, 2, scanned.stderr)
        unknown = next(row for row in json.loads(scanned.stdout) if row['source'] == 'Unknown.png')
        self.assertEqual(run('ignore', '--import-id', str(unknown['import_id'])).returncode, 0)
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0], 0)

    def test_symlink_and_case_collision_on_supported_filesystems(self):
        secret = self.root / 'private.png'
        secret.write_bytes(PNG)
        try:
            (self.images / 'Alice.png').symlink_to(secret)
        except OSError:
            self.skipTest('Symlink privilege unavailable; Linux exercises this')
        self.migrate()
        self.assertEqual(self.records()[0]['issue'], 'source_unavailable')
        self.assertNotIn('read_sha256', self.records()[0]['evidence'])
        self.assertFalse(self.target().exists())

    def test_case_collisions_and_unicode_names_have_no_arbitrary_owner(self):
        (self.images / 'Alice.png').write_bytes(PNG)
        (self.images / 'ALICE.PNG').write_bytes(PNG + b'other')
        if len(list(self.images.iterdir())) != 2:
            self.skipTest('Case-insensitive filesystem; Linux exercises this')
        self.migrate()
        self.assertEqual({row['issue'] for row in self.records()}, {'ambiguous_source'})
        self.assertFalse(self.target().exists())

    def test_capture_detects_external_changes_before_committing_any_intents(self):
        from scriptneko.bootstrap import avatar_migration
        original = avatar_migration.inventory
        (self.images / 'Alice.png').write_bytes(PNG)
        count = 0
        def changing(directory):
            nonlocal count
            count += 1
            if count == 2:
                (self.images / 'Alice.png').write_bytes(PNG + b'changed')
            return original(directory)
        with patch.object(avatar_migration, 'inventory', changing), self.assertRaises(RuntimeError):
            self.migrate()
        self.assertEqual(self.records(), [])
        self.assertFalse(self.target().exists())

    def test_pending_destination_change_is_held_and_not_treated_as_our_copy(self):
        from scriptneko.bootstrap import avatar_migration
        (self.images / 'Alice.png').write_bytes(PNG)
        with patch.object(avatar_migration, 'finish'):
            self.migrate()
        self.target().parent.mkdir()
        self.target().write_bytes(PNG + b'newer upload')
        self.migrate()
        self.assertEqual(self.records()[0]['issue'], 'destination_changed')
        self.assertEqual(self.target().read_bytes(), PNG + b'newer upload')

    def test_non_regular_avatar_source_is_reported_without_opening_it(self):
        import stat
        from types import SimpleNamespace
        from scriptneko.bootstrap.avatar_migration import bounded_read
        from unittest.mock import Mock
        path = Mock()
        path.stat.return_value = SimpleNamespace(st_mode=stat.S_IFIFO)
        with self.assertRaises(ValueError):
            bounded_read(path)
        path.open.assert_not_called()
