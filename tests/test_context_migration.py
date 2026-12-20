"""Historical context is imported once; readers never reinterpret old sources."""
from fixture_data import fixture_project_id

import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import test_plugin_app as fixture
from scriptneko import create_app
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.bootstrap.context_migration import migrate_context, LIMIT
from scriptneko.services.projects import ProjectError
from scriptneko.services.characters import upgrade_characters
from tools.context_migration import report, retry

# Each child starts a fresh application and validates all bundled resources.
APP_START_TIMEOUT = 120


class ContextMigrationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.pid = fixture.project_id()
        self.root = self.runtime.paths.root
        self.folder = self.runtime.paths.projects / 'Fixture'
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(self.pid, {}, remove=('_configuration', '_glossaries'))
            work.connection.execute('DELETE FROM context_import_attempts')
            work.connection.execute('UPDATE context_adoption SET completed=0')
            work.commit()

    def migrate(self):
        migrate_context(self.runtime.project_work, self.runtime.paths.projects)

    def metadata(self):
        return self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Fixture'))

    def attempts(self):
        with self.runtime.project_work() as work:
            return [dict(row) for row in work.connection.execute('SELECT * FROM context_import_attempts ORDER BY id')]

    def test_files_database_notes_authors_pairs_and_empty_translation_are_preserved(self):
        inputs = {'prompt.txt': '\ufeffZasady 日本語', 'characters.csv': 'Alice,Gender: F. Narrator\n',
                  'glossary.csv': 'Hello,\n', 'glossary.ja.de.csv': 'こんにちは,Hallo\n'}
        for name, value in inputs.items():
            (self.folder / name).write_text(value, encoding='utf-8')
        with fixture.data().connection() as conn:
            conn.execute("INSERT INTO translator_glossary(project_folder,term,translation,notes,created_by) VALUES ('Fixture','Hello','Old','Author note',1)")
            original = [dict(row) for row in conn.execute('SELECT * FROM translator_glossary')]
        self.migrate()
        meta = self.metadata()
        self.assertEqual(meta['_configuration'], dict(version=3, prompt='Zasady 日本語', story_context='',
                          characters=upgrade_characters(self.pid, [dict(name='Alice', gender='F', desc='Narrator')])))
        state = meta['_glossaries']['pairs']['en:pl']
        self.assertEqual(state['terms'][0]['translation'], '')
        self.assertEqual(state['terms'][0]['notes'], 'Author note')
        self.assertEqual(state['conflicts'], [dict(term='Hello', previous='Old', selected='')])
        self.assertEqual(meta['_glossaries']['pairs']['ja:de']['terms'][0]['translation'], 'Hallo')
        self.assertEqual(json.loads(self.attempts()[0]['evidence'])['database'], original)
        for name, value in inputs.items():
            self.assertEqual((self.folder / name).read_text(encoding='utf-8'), value)
        with fixture.data().connection() as conn:
            self.assertEqual([dict(row) for row in conn.execute('SELECT * FROM translator_glossary')], original)

    def test_saved_empty_context_and_glossary_override_stale_files_and_database(self):
        old = dict(version=1, prompt='', characters=[], glossaries={'glossary.csv': [dict(term='Stale', trans='Seed')]})
        saved = dict(version=1, pairs={'glossary.csv': dict(terms=[], conflicts=[], sources={'database': [{'created_by': 42}], 'seed': []})})
        fixture.data().patch_project_metadata('Fixture', {'_configuration': old, '_glossaries': saved})
        for name in ('prompt.txt', 'characters.csv', 'glossary.csv'):
            (self.folder / name).write_bytes(b'\xff')
        self.migrate()
        self.assertEqual(self.metadata()['_configuration'], dict(version=3, prompt='', characters=[], story_context=''))
        self.assertEqual(self.metadata()['_glossaries']['pairs']['en:pl'], dict(terms=[], conflicts=[]))
        evidence = json.loads(self.attempts()[0]['evidence'])
        self.assertEqual(evidence['configuration'], old)
        self.assertEqual(evidence['glossaries'], saved)

    def test_embedded_seeds_override_csv_even_when_cleared_and_keep_other_pairs(self):
        fixture.data().patch_project_metadata('Fixture', {'_configuration': dict(version=1, prompt='Saved', characters=[],
            glossaries={'glossary.csv': [], 'glossary.en.de.csv': [dict(term='Word', trans='Wort')]})})
        (self.folder / 'glossary.csv').write_text('Stale,Word\n', encoding='utf-8')
        (self.folder / 'glossary.ja.pl.csv').write_text('猫,Kot\n', encoding='utf-8')
        self.migrate()
        pairs = self.metadata()['_glossaries']['pairs']
        self.assertEqual(pairs['en:pl']['terms'], [])
        self.assertEqual(pairs['en:de']['terms'][0]['translation'], 'Wort')
        self.assertEqual(pairs['ja:pl']['terms'][0]['translation'], 'Kot')

    def test_invalid_csv_blocks_only_affected_project_until_explicit_retry(self):
        (self.folder / 'characters.csv').write_text('name,desc,extra\n', encoding='utf-8')
        other = self.runtime.projects.create(1, {'folder': 'Healthy', 'name': 'Healthy'})
        self.migrate()
        self.assertEqual(self.runtime.project_configuration.context(fixture_project_id(self.runtime, 'Healthy'))['prompt'], '')
        with self.assertRaises(ProjectError):
            self.runtime.project_configuration.context(fixture_project_id(self.runtime, 'Fixture'))
        failed = report(self.runtime)
        row = next(row for row in failed if row['project_id'] == self.pid)
        self.assertFalse(row['ready'])
        self.assertEqual(row['issues'][0]['field'], 'characters.csv')
        (self.folder / 'characters.csv').write_text('name,Gender: M. Note\n', encoding='utf-8')
        with patch('scriptneko.bootstrap.context_migration.files', side_effect=AssertionError('No automatic retry')):
            self.migrate()
        self.assertTrue(retry(self.runtime, self.pid)['ready'])
        self.assertEqual(len(self.attempts()), 2)
        self.assertNotEqual(self.attempts()[0]['evidence'], self.attempts()[1]['evidence'])
        with self.assertRaises(ValueError):
            retry(self.runtime, other['id'])
        with self.assertRaises(ValueError):
            retry(self.runtime, self.pid)

    def test_duplicate_invalid_unicode_oversized_and_malformed_metadata_stay_blocked(self):
        path = self.folder / 'glossary.csv'
        for content in (b'A,B\nA,C\n', b'\xff', b'x' * (LIMIT + 1)):
            with self.subTest(size=len(content)):
                path.write_bytes(content)
                self.assertFalse(retry(self.runtime, self.pid)['ready'])
                self.assertNotIn('_glossaries', self.metadata())
        path.unlink()
        fixture.data().patch_project_metadata('Fixture', {'_configuration': {'version': 99}})
        self.assertFalse(retry(self.runtime, self.pid)['ready'])
        self.assertEqual(self.metadata()['_configuration'], {'version': 99})
        self.assertEqual(len(self.attempts()), 4)

    def test_locale_alias_collision_does_not_choose_a_dictionary_arbitrarily(self):
        (self.folder / 'glossary.csv').write_text('A,B\n', encoding='utf-8')
        (self.folder / 'glossary.en.pl.csv').write_text('A,C\n', encoding='utf-8')
        self.migrate()
        self.assertFalse(report(self.runtime)[0]['ready'])
        self.assertNotIn('_glossaries', self.metadata())

    def test_null_metadata_is_not_replaced_with_empty_context(self):
        fixture.data().patch_project_metadata('Fixture', {'_configuration': None})
        self.migrate()
        self.assertIsNone(self.metadata()['_configuration'])
        self.assertFalse(report(self.runtime)[0]['ready'])

    def test_backup_restore_keeps_current_context_and_full_import_evidence(self):
        import tempfile
        from scriptneko.bootstrap.recovery import create_backup, restore_backup
        (self.folder / 'prompt.txt').write_text('Saved', encoding='utf-8')
        self.migrate()
        expected, attempts = self.metadata(), self.attempts()
        (self.folder / 'prompt.txt').write_text('Stale file', encoding='utf-8')
        self.runtime.close()
        with tempfile.TemporaryDirectory() as temporary:
            archive, restored = Path(temporary) / 'backup.zip', Path(temporary) / 'restored'
            code = {name: fixture.ROOT / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
            create_backup(self.root, archive, code_files=code, version='test')
            restore_backup(archive, restored)
            with patch('scriptneko.bootstrap.context_migration.files', side_effect=AssertionError('Repeated import')):
                runtime = create_app(restored / 'data', environ={}, testing=True).extensions['scriptneko']
            try:
                self.assertEqual(runtime.project_catalog.get(fixture_project_id(runtime, 'Fixture')), expected | {'id': fixture_project_id(runtime, 'Fixture')})
                with runtime.project_work() as work:
                    self.assertEqual([dict(row) for row in work.connection.execute('SELECT * FROM context_import_attempts ORDER BY id')], attempts)
            finally:
                runtime.close()

    def test_failure_rolls_back_all_projects_evidence_and_completion_marker(self):
        (self.folder / 'prompt.txt').write_text('Initial', encoding='utf-8')
        with patch.object(ProjectsUnitOfWork, 'commit', side_effect=OSError('Interrupted')), self.assertRaises(OSError):
            self.migrate()
        self.assertNotIn('_configuration', self.metadata())
        self.assertEqual(self.attempts(), [])
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute('SELECT completed FROM context_adoption').fetchone()[0], 0)
        self.migrate()
        self.assertEqual(len(self.attempts()), 1)

    def test_changed_files_abort_whole_adoption(self):
        from scriptneko.bootstrap import context_migration
        original = context_migration.files
        (self.folder / 'prompt.txt').write_text('Before', encoding='utf-8')
        def changing(directory):
            values = original(directory)
            (directory / 'prompt.txt').write_text('After', encoding='utf-8')
            return values
        with patch.object(context_migration, 'files', side_effect=changing), self.assertRaises(RuntimeError):
            self.migrate()
        self.assertEqual(self.attempts(), [])
        self.assertNotIn('_configuration', self.metadata())

    def test_restart_ignores_modified_sources_and_does_not_add_attempts(self):
        (self.folder / 'prompt.txt').write_text('Saved', encoding='utf-8')
        self.migrate()
        before = self.attempts()
        (self.folder / 'prompt.txt').write_text('Stale', encoding='utf-8')
        self.runtime.close()
        with patch('scriptneko.bootstrap.context_migration.files', side_effect=AssertionError('Old read')):
            runtime = create_app(self.root, environ={}, testing=True).extensions['scriptneko']
            try:
                self.assertEqual(runtime.project_configuration.context(fixture_project_id(runtime, 'Fixture'))['prompt'], 'Saved')
                self.assertEqual(self.attempts(), before)
            finally:
                runtime.close()

    def test_real_v23_upgrade_and_process_death_before_commit_resume_once(self):
        (self.folder / 'prompt.txt').write_text('Preserved', encoding='utf-8')
        self.runtime.close()
        from test_recipe_definitions import frozen_database
        frozen_database(self.runtime.paths.database, self.runtime.paths.projects_config, 23)
        code = '''import os,sys
from unittest.mock import patch
from scriptneko import create_app
from scriptneko.bootstrap import context_migration
original = context_migration.import_project
def interrupted(*args, **kwargs):
    original(*args, **kwargs)
    os._exit(73)
with patch.object(context_migration, 'import_project', interrupted):
    create_app(sys.argv[1], environ={}, testing=True)
'''
        child = subprocess.run([sys.executable, '-c', code, str(self.root)], capture_output=True, timeout=APP_START_TIMEOUT)
        self.assertEqual(child.returncode, 73, child.stderr.decode(errors='replace'))
        self.assertEqual(self.attempts(), [])
        runtime = create_app(self.root, environ={}, testing=True).extensions['scriptneko']
        try:
            self.assertEqual(runtime.project_configuration.context(fixture_project_id(runtime, 'Fixture'))['prompt'], 'Preserved')
            self.assertEqual(len(self.attempts()), 1)
        finally:
            runtime.close()

    def test_cli_report_and_retry_are_offline_and_do_not_print_context(self):
        (self.folder / 'characters.csv').write_text('SECRET,SECRET,invalid\n', encoding='utf-8')
        self.runtime.close()
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / 'tools/context_migration.py'), '--data-dir', str(self.root)]
        def run(*args):
            return subprocess.run(command + list(args), capture_output=True, text=True, encoding='utf-8',
                                  timeout=APP_START_TIMEOUT)
        result = run('report')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('SECRET', result.stdout)
        self.assertFalse(json.loads(result.stdout)[0]['ready'])
        self.assertEqual(run('retry', '--project-id', self.pid).returncode, 2)
        (self.folder / 'characters.csv').write_text('Alice,F\n', encoding='utf-8')
        self.assertEqual(run('retry', '--project-id', self.pid).returncode, 0)
        self.assertEqual(run('retry', '--project-id', self.pid).returncode, 1)
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0], 0)

    def test_linked_context_file_is_not_read(self):
        secret = self.root / 'outside.txt'
        secret.write_text('PRIVATE', encoding='utf-8')
        try:
            (self.folder / 'prompt.txt').symlink_to(secret)
        except OSError:
            self.skipTest('Symlink privilege unavailable; verified on Linux')
        self.migrate()
        self.assertFalse(report(self.runtime)[0]['ready'])
        self.assertNotIn('PRIVATE', json.dumps(self.attempts()))

    def test_context_inventory_limit_blocks_partial_import(self):
        (self.folder / 'prompt.txt').write_text('Long prompt', encoding='utf-8')
        with patch('scriptneko.bootstrap.context_migration.TOTAL_LIMIT', 1):
            self.migrate()
        self.assertNotIn('_configuration', self.metadata())
        self.assertEqual(report(self.runtime)[0]['issues'][0]['reason'], 'context_inventory_limit')

    def test_case_sensitive_filesystem_collision_is_reported(self):
        lower, upper = self.folder / 'prompt.txt', self.folder / 'PROMPT.txt'
        lower.write_text('lower', encoding='utf-8')
        upper.write_text('upper', encoding='utf-8')
        if lower.read_text(encoding='utf-8') == 'upper':
            self.skipTest('Case-insensitive filesystem; verified on Linux')
        self.migrate()
        self.assertEqual(report(self.runtime)[0]['issues'][0]['reason'], 'filename_collision')
        self.assertNotIn('_configuration', self.metadata())
