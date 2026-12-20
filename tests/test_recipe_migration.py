"""Recipe adoption and crash recovery use disposable catalogs, never private data."""
from fixture_data import fixture_project_id
from fixture_data import fixture_source

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.recipe_storage import STORAGE_VERSION, VERSION_FILE, digest, encoded, atomic_write
from scriptneko.adapters.persistence.recipe_definitions import upgrade_recipe
from scriptneko.adapters.recipe_store import RecipeStore
from scriptneko.bootstrap.recipe_migration import migrate_recipes
from scriptneko.formats.builtins import default_registry
from scriptneko.services.recipes import RecipeError


def recipe(name='First'):
    return dict(schema_version=2, name=name, template_type='json', file_extension='.json',
                config={'id_field': 'id', 'text_field': 'text'}, author={'keep': [1, True]})


class RecipeMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.directory = self.root / 'game_templates'
        self.directory.mkdir()
        self.samples = self.directory / 'samples'
        self.samples.mkdir()
        self.store = RecipeStore(self.directory, default_registry())

    def write(self, name, data):
        path = self.directory / name
        path.write_bytes(encoded(data))
        return path

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file()}

    def test_flat_sample_revision_and_parser_are_preserved_once(self):
        data = recipe('日本語 / First') | {'storage_version': 'author metadata'}
        source = '[{"id":"54.660","text":"Gorąco"}]'
        path = self.write('hand-authored.json', data)
        sidecar = self.samples / 'hand-authored.sample'
        sidecar.write_text(source, encoding='utf-8')
        (self.samples / 'orphan.sample').write_bytes(b'unassigned evidence')
        expected = data | {'sample_content': source}
        self.assertEqual(migrate_recipes(self.directory), 1)
        result = self.store.get(data['name'])
        self.assertEqual(result['template'], upgrade_recipe(expected))
        self.assertEqual(result['revision'], digest(expected))
        units = self.store.registry.parse('json', source.encode(), result['template']['config']).units
        self.assertEqual((units[0].key, units[0].source), ('54.660', 'Gorąco'))
        self.assertEqual(json.loads(path.read_bytes())['storage_version'], STORAGE_VERSION)
        before = self.snapshot()
        self.assertEqual(migrate_recipes(self.directory), 0)
        self.assertEqual(self.snapshot(), before)
        sidecar.write_bytes(b'not UTF-8: \xff')
        self.assertEqual(self.store.get(data['name']), result)

    def test_explicit_null_empty_and_embedded_samples_win_over_sidecars(self):
        for index, sample in enumerate((None, '', 'embedded')):
            self.write(f'{index}.json', recipe(str(index)) | {'sample_content': sample})
            (self.samples / f'{index}.sample').write_bytes(b'invalid utf8 \xff')
        migrate_recipes(self.directory)
        for index, sample in enumerate((None, '', 'embedded')):
            self.assertEqual(self.store.get(str(index))['template']['sample_content'], sample)

    def test_v1_receipts_revisions_and_tombstones_survive_restart_and_retry(self):
        cases = []
        for deleted in (False, True):
            name = str(deleted)
            command = dict(operation_id='operation-retained', revision='a' * 64, name=name)
            receipt = dict(operation_id=command['operation_id'],
                           fingerprint=digest(dict(actor_id=1, command=command, delete=deleted)))
            record = dict(name=name, revision='b' * 64, deleted=deleted,
                          recipe=None if deleted else recipe(name), receipt=receipt,
                          creations=['creation-retained'])
            self.write(name + '.json', dict(storage_version=1, record=record))
            cases.append((name, command, record))
        migrate_recipes(self.directory)
        store = RecipeStore(self.directory, default_registry())
        for name, command, before in cases:
            current = json.loads((self.directory / (name + '.json')).read_bytes())['record']
            self.assertEqual(current, before if before['deleted'] else before | {'recipe': upgrade_recipe(before['recipe'])})
            calls = []
            result = store.execute(name, 1, command, before['deleted'],
                lambda _: self.fail('A receipt must not repeat preparation'),
                lambda: calls.append('authorized'), lambda: calls.append('reloaded'))
            self.assertEqual(result['revision'], before['revision'])
            self.assertEqual(calls, ['authorized', 'reloaded'])
            with self.assertRaises(RecipeError):
                store.execute(name, 1, dict(operation_id='creation-retained', revision=None), False,
                              lambda _: self.fail('Stale create must not resurrect'), lambda: None, lambda: None)

    def test_preflight_rejects_bad_or_duplicate_data_before_any_write(self):
        valid = self.write('a.json', recipe())
        bad = self.directory / 'z.json'
        for raw in (b'{broken', encoded(recipe()), b'{"storage_version":3,"record":{}}',
                    b'{"name":"A","name":"B"}', b'{"a":NaN}'):
            with self.subTest(raw=raw):
                bad.write_bytes(raw)
                before = self.snapshot()
                with self.assertRaises(RecipeError):
                    migrate_recipes(self.directory)
                self.assertEqual(self.snapshot(), before)
        bad.unlink()
        with patch('scriptneko.bootstrap.recipe_migration.MAX_SCAN_BYTES', len(valid.read_bytes()) + 1):
            before = self.snapshot()
            with self.assertRaises(RecipeError):
                migrate_recipes(self.directory)
            self.assertEqual(self.snapshot(), before)

    def test_sidecar_bounds_invalid_encoding_and_links_fail_before_publication(self):
        self.write('a.json', recipe())
        sidecar = self.samples / 'a.sample'
        sidecar.write_bytes(b'123456')
        before = self.snapshot()
        with patch('scriptneko.bootstrap.recipe_migration.MAX_SAMPLE_BYTES', 5), self.assertRaises(RecipeError):
            migrate_recipes(self.directory)
        self.assertEqual(self.snapshot(), before)
        sidecar.write_bytes(b'\xff')
        with self.assertRaises(RecipeError):
            migrate_recipes(self.directory)
        with patch.object(Path, 'is_junction', return_value=True), self.assertRaises(RecipeError):
            migrate_recipes(self.directory)
        self.assertFalse((self.directory / VERSION_FILE).exists())

    def test_process_crash_after_first_publication_resumes_without_revision_changes(self):
        for name in ('a', 'b'):
            self.write(name + '.json', recipe(name))
        program = '''
import os, sys
from scriptneko.bootstrap import recipe_migration as migration
write = migration.atomic_write
def crash(path, content):
    write(path, content)
    if path.name.endswith('.json'):
        os._exit(73)
migration.atomic_write = crash
migration.migrate_recipes(sys.argv[1])
'''
        completed = subprocess.run([sys.executable, '-c', program, str(self.directory)],
                                   capture_output=True, timeout=20)
        self.assertEqual(completed.returncode, 73, completed.stderr.decode())
        converted = {p.name: p.read_bytes() for p in self.directory.glob('*.json')
                     if json.loads(p.read_bytes()).get('storage_version') == STORAGE_VERSION}
        self.assertEqual(len(converted), 1)
        self.assertFalse((self.directory / VERSION_FILE).exists())
        with self.assertRaises(RecipeError):
            self.store.list()
        self.assertEqual(migrate_recipes(self.directory), 1)
        for name, raw in converted.items():
            self.assertEqual((self.directory / name).read_bytes(), raw)
        self.assertEqual([r['name'] for r in self.store.list()], ['a', 'b'])

    def test_marker_failure_is_retryable_but_future_version_or_late_flat_file_is_not_adopted(self):
        path = self.write('a.json', recipe())
        def fail_marker(path, content):
            if path.name == VERSION_FILE:
                raise OSError('Interrupted marker')
            atomic_write(path, content)
        with patch('scriptneko.bootstrap.recipe_migration.atomic_write', side_effect=fail_marker), self.assertRaises(OSError):
            migrate_recipes(self.directory)
        published = path.read_bytes()
        self.assertEqual(migrate_recipes(self.directory), 0)
        self.assertEqual(path.read_bytes(), published)
        self.write('late.json', recipe('Late'))
        before = self.snapshot()
        self.assertEqual(migrate_recipes(self.directory), 0)
        with self.assertRaises(RecipeError):
            self.store.list()
        self.assertEqual(self.snapshot(), before)
        (self.directory / VERSION_FILE).write_bytes(b'5\n')
        with self.assertRaises(RecipeError):
            migrate_recipes(self.directory)

    def test_failed_atomic_replace_keeps_original_and_temp_files_are_not_recipes(self):
        path = self.write('a.json', recipe())
        before = path.read_bytes()
        with patch('scriptneko.adapters.recipe_storage.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                migrate_recipes(self.directory)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(self.directory.glob('*.tmp')), [])
        (self.directory / '.recipe-crash.tmp').write_bytes(b'incomplete temporary JSON')
        migrate_recipes(self.directory)
        self.assertEqual(len(self.store.list()), 1)

    def test_shrinking_records_publish_first_so_resume_stays_within_budget(self):
        self.write('a.json', recipe('Expands'))
        shrink = self.directory / 'z.json'
        shrink.write_text(json.dumps(recipe('Shrinks'), indent=100), encoding='utf-8')
        limit = sum(path.stat().st_size for path in self.directory.glob('*.json')) + 1
        published = []
        def interrupt(path, content):
            atomic_write(path, content)
            if path.name.endswith('.json'):
                published.append(path.name)
                raise OSError('Interruption after replacement')
        with patch('scriptneko.bootstrap.recipe_migration.MAX_SCAN_BYTES', limit):
            with patch('scriptneko.bootstrap.recipe_migration.atomic_write', side_effect=interrupt), self.assertRaises(OSError):
                migrate_recipes(self.directory)
            self.assertEqual(published, ['z.json'])
            migrate_recipes(self.directory)
        self.assertEqual(len(self.store.list()), 2)

    def test_old_v1_without_creation_history_gets_explicit_empty_history(self):
        record = dict(name='First', recipe=recipe(), revision='a' * 64, deleted=False,
                      receipt=dict(operation_id='operation-retained', fingerprint='b' * 64))
        path = self.write('old.json', dict(storage_version=1, record=record))
        migrate_recipes(self.directory)
        self.assertEqual(json.loads(path.read_bytes())['record'], record | {'creations': [], 'recipe': upgrade_recipe(record['recipe'])})
        self.assertEqual(self.store.get('First')['revision'], 'a' * 64)

    def test_restart_keeps_existing_import_approval_and_prepared_job_snapshot(self):
        import test_plugin_app as fixture
        from scriptneko import create_app
        from scriptneko.adapters.persistence.sqlite import connect
        from scriptneko.services.edits import Actor

        with fixture.application_fixture() as app:
            runtime = app.extensions['scriptneko']
            data = runtime.paths.root
            actor = Actor(user_id=1)
            project_id = runtime.projects.get(1, fixture_project_id(runtime, 'Fixture'))['id']
            raw = b'{"entries":[{"id":"one","text":"Hello"}]}'
            job_source = runtime.paths.projects / 'Fixture/job.json'
            job_source.write_bytes(raw)
            job = runtime.jobs.create_file(*fixture_source(runtime, job_source), runtime.config.get_all(), 'fixture', 1)
            (runtime.paths.projects / 'Fixture/import.json').write_bytes(raw)
            plan = runtime.transfers.preview(actor, project_id, {'source_key': 'import.json'})
            recipe_path = runtime.paths.templates / 'fixture.json'
            definition = runtime.recipe_store.get('fixture')
            with connect(runtime.paths.database) as conn:
                before = [tuple(row) for row in conn.execute('SELECT id,snapshot FROM translation_batches WHERE job_id=?', (job['id'],))]
            runtime.close()
            # Construct an actual pre-upgrade flat catalog. Its old revision is
            # the digest of this exact recipe; DB plans and jobs are left intact.
            recipe_path.write_bytes(encoded(definition['template']))
            (runtime.paths.templates / VERSION_FILE).unlink()
            restarted = create_app(data, environ={}, testing=True).extensions['scriptneko']
            try:
                with restarted.context():
                    self.assertEqual(restarted.recipe_store.get('fixture'), definition)
                    with connect(restarted.paths.database) as conn:
                        self.assertEqual([tuple(row) for row in conn.execute('SELECT id,snapshot FROM translation_batches WHERE job_id=?', (job['id'],))], before)
                    choices = {item['key']: 'import' for item in plan['changes']}
                    result = restarted.transfers.apply(actor, project_id, plan['id'], choices)
                    self.assertEqual(restarted.transfers.apply(actor, project_id, plan['id'], choices), result)
            finally:
                restarted.close()
