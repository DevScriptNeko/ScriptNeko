"""Current definition contract and explicit historical adoption, on fixtures only."""
from fixture_data import fixture_project_id
from fixture_data import fixture_source

from fixture_data import FixtureData
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate
from scriptneko.adapters.persistence.recipe_definitions import upgrade_recipe
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.recipe_storage import STORAGE_VERSION, VERSION_FILE, atomic_write, encoded
from scriptneko.bootstrap.recipe_migration import migrate_recipes
from scriptneko.formats import FormatError
from scriptneko.formats.builtins import default_registry
from scriptneko.formats.recipes import validate_recipe


def recipe(kind='json', **config):
    if kind == 'json':
        config = {'id_field': 'id', 'text_field': 'text'} | config
    return dict(schema_version=1, name='fixture', template_type=kind,
                file_extension='.' + kind, config=config)


def frozen_database(path, projects_file, version):
    """Rebuild synthetic evidence with the actual frozen historical schema.

    A missing row in a modern migration ledger is corruption, not an older
    installation. Keep IDs and common records while expressing their historic
    relation columns in a fresh database produced by the frozen migrations.
    """
    historical = path.with_name(path.name + f'.v{version}-fixture')
    migrate(historical, projects_file=projects_file, migrations=MIGRATIONS[:version])
    with connect(path) as source, connect(historical) as target:
        projects = {row['id']: row['folder'] for row in source.execute('SELECT id,folder FROM projects')}
        documents = {row['id']: (projects[row['project_id']], row['file_key'])
                     for row in source.execute('SELECT id,project_id,file_key FROM documents')}
        tables = [row[0] for row in target.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('schema_migrations','sqlite_sequence')")]
        triggers = list(target.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))
        target.execute('PRAGMA foreign_keys=OFF')
        target.execute('BEGIN IMMEDIATE')
        for name, _ in triggers:
            target.execute('DROP TRIGGER "' + name + '"')
        for table in tables:
            target.execute('DELETE FROM "' + table + '"')
        for table in tables:
            columns = [row['name'] for row in target.execute('PRAGMA table_info("' + table + '")')]
            for record in source.execute('SELECT * FROM "' + table + '"'):
                row = dict(record)
                if version <= 29 and table in {'job_control_operations', 'job_submission_operations'}:
                    result = json.loads(row['result'])
                    if isinstance(result.get('job'), dict):
                        result['job'].pop('project_id', None)
                        result['job'].pop('document_id', None)
                        row['result'] = json.dumps(result)
                if version <= 29 and table == 'queue_start_items':
                    scope = json.loads(row['scope'])
                    scope.pop('document_id', None)
                    row['scope'] = json.dumps(scope)
                if table == 'translator_editor_entries':
                    row['project_folder'], row['file_key'] = documents[row['document_id']]
                elif table == 'translator_edit_history':
                    folder, key = documents[row['document_id']]
                    row['file_key'] = folder + '/' + key
                elif table == 'translator_comments':
                    if row['kind'] == 'editor':
                        row.update(file_key='__editor__', unit_id=str(row['entry_id']))
                    else:
                        folder, key = documents[row['document_id']]
                        row['file_key'] = folder + '/' + key
                elif table in {'translator_project_access', 'translator_user_project_roles'}:
                    row['project_folder'] = projects[row['project_id']]
                elif table in {'translator_editor_file_status', 'translator_file_assignments'}:
                    row['project_folder'], row['file_key'] = documents[row['document_id']]
                elif table == 'translator_editor_file_groups':
                    row['project_folder'] = projects[row['project_id']]
                    members = source.execute('''SELECT d.file_key
                        FROM translator_editor_file_group_members m
                        JOIN documents d ON d.id=m.document_id
                        WHERE m.group_id=? ORDER BY m.position''', (row['id'],))
                    row['file_keys'] = json.dumps([member['file_key'] for member in members])
                elif table in {'translator_translation_memory', 'tm_generations'}:
                    row['project_folder'] = projects[row['project_id']]
                elif table in {'translator_tasks', 'translator_editor_notifications'} and 'project_folder' in columns:
                    snapshot = json.loads(row['context_snapshot'])
                    row.update({field: snapshot[field] for field in ('file_key', 'unit_id', 'entry_id')})
                    row['project_folder'] = snapshot['folder']
                    if table == 'translator_editor_notifications':
                        row['task_id'] = snapshot['task_id']
                elif table == 'translator_chat_groups' and 'project_folder' in columns:
                    row['project_folder'] = projects[row['project_id']]
                elif table == 'translator_editor_attachments' and 'project_folder' in columns:
                    row['project_folder'], row['file_key'] = documents[row['document_id']]
                elif table in {'attachment_operations', 'attachment_cleanup'} and 'project_folder' in columns:
                    row['project_folder'] = row['storage_folder']
                elif table == 'chat_operations' and version < 29:
                    result = json.loads(row['result'])
                    group = result.get('group')
                    if isinstance(group, dict) and 'project_id' in group:
                        group['project_folder'] = projects[group.pop('project_id')]
                        row['result'] = json.dumps(result)
                target.execute('INSERT INTO "' + table + '" (' + ','.join(columns) + ') VALUES (' +
                               ','.join('?' for _ in columns) + ')', [row[column] for column in columns])
        target.execute('DELETE FROM sqlite_sequence')
        for name, sequence in source.execute('SELECT name,seq FROM sqlite_sequence'):
            if name in tables:
                target.execute('INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)', (name, sequence))
        for _, statement in triggers:
            target.execute(statement)
        if target.execute('PRAGMA foreign_key_check').fetchone():
            raise AssertionError('Historical fixture has an invalid foreign key')
        target.commit()
    historical.replace(path)


class RecipeDefinitionTests(unittest.TestCase):
    def test_frozen_fixture_preserves_nonempty_file_resources_on_real_upgrade(self):
        import test_plugin_app as fixture
        with fixture.application_fixture() as app:
            runtime = app.extensions['scriptneko']
            project_id, document_id = FixtureData(runtime.paths.database).document('Fixture', 'absent.json')
            with connect(runtime.paths.database) as conn:
                conn.execute('''INSERT INTO translator_editor_file_status(document_id,status,pipeline_status,updated_by)
                    VALUES (?,'complete','approved',1)''', (document_id,))
                conn.execute('''INSERT INTO translator_file_assignments(document_id,user_id,assigned_by)
                    VALUES (?,1,1)''', (document_id,))
                conn.execute('''INSERT INTO translator_editor_file_groups(id,project_id,group_name,sort_order,revision)
                    VALUES (91,?,'Retained group',7,4)''', (project_id,))
                conn.executemany('''INSERT INTO translator_editor_file_group_members(group_id,position,document_id)
                    VALUES (91,?,?)''', [(0, document_id), (1, document_id)])
                conn.execute('''INSERT INTO translator_translation_memory(id,project_id,source_text,target_text,usage_count,created_by)
                    VALUES (92,?,'Preserved source','Zachowany cel',4,1)''', (project_id,))
                conn.execute('UPDATE tm_generations SET revision=71 WHERE project_id=?', (project_id,))
                tables = ('documents', 'translator_editor_file_status', 'translator_file_assignments',
                          'translator_editor_file_groups', 'translator_editor_file_group_members',
                          'translator_translation_memory', 'tm_generations')
                before = {table: [dict(row) for row in conn.execute('SELECT * FROM ' + table)] for table in tables}
            paths = runtime.paths
            runtime.close()
            frozen_database(paths.database, paths.projects_config, 21)
            with connect(paths.database) as conn:
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 21)
                self.assertEqual(conn.execute('SELECT file_keys FROM translator_editor_file_groups').fetchone()[0],
                                 '["absent.json", "absent.json"]')
            migrate(paths.database, projects_file=paths.projects_config)
            with connect(paths.database) as conn:
                for table in tables:
                    self.assertEqual([dict(row) for row in conn.execute('SELECT * FROM ' + table)], before[table], table)
                self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
                self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_public_schemas_and_runtime_agree_on_current_definition(self):
        from jsonschema import Draft202012Validator
        root = Path(__file__).resolve().parents[1] / 'schemas'
        schemas = [json.loads((root / 'format-recipe.schema.json').read_text()),
                   json.loads((root / 'recipes.openapi.json').read_text())['components']['schemas']['Recipe'],
                   json.loads((root / 'recipe-previews.openapi.json').read_text())['paths']
                   ['/api/v1/recipes/preview']['post']['requestBody']['content']['application/json']['schema']]
        cases = [upgrade_recipe(recipe()), upgrade_recipe(recipe('csv')),
                 upgrade_recipe(recipe('xml', base_unit_xpath='.//row', id_source='@id', source_path='text')),
                 upgrade_recipe(recipe('custom', id_attribute={'owned': True}))]
        invalid = [recipe(), {k: v for k, v in cases[0].items() if k != 'schema_version'},
                   cases[1] | {'config': {}}, cases[1] | {'schema_version': True},
                   cases[2] | {'config': cases[2]['config'] | {'id_attribute': '@old'}}]
        for schema in schemas:
            validator = Draft202012Validator(schema)
            for value in cases:
                validator.validate(value | {'sample_content': ''})
                validate_recipe(value)
            for value in invalid:
                self.assertTrue(list(validator.iter_errors(value | {'sample_content': ''})))
                with self.assertRaises(FormatError):
                    validate_recipe(value)

    def test_restart_migrates_pending_job_and_requires_review_without_losing_import_receipts(self):
        import test_plugin_app as fixture
        from scriptneko import create_app
        from scriptneko.adapters.document_transfers import recipe_digest
        from scriptneko.adapters.persistence.jobs import JobRepository
        from scriptneko.services.edits import Actor, EditError

        with fixture.application_fixture() as app:
            runtime = app.extensions['scriptneko']
            actor = Actor(user_id=1)
            project = runtime.projects.get(1, fixture_project_id(runtime, 'Fixture'))['id']
            for name in ('job', 'import', 'pending'):
                (runtime.paths.projects / f'Fixture/{name}.json').write_bytes(
                    b'{"entries":[{"id":"one","text":"Hello"}]}')
            job = runtime.jobs.create_file(*fixture_source(runtime, runtime.paths.projects / 'Fixture/job.json'),
                                           runtime.config.get_all(), 'fixture', 1)
            plan = runtime.transfers.preview(actor, project, {'source_key': 'import.json'})
            choices = {item['key']: 'import' for item in plan['changes']}
            result = runtime.transfers.apply(actor, project, plan['id'], choices)
            pending = runtime.transfers.preview(actor, project, {'source_key': 'pending.json'})
            before_entries = runtime.editing.entries(FixtureData(runtime.paths.database).project_id('Fixture'))
            definition = runtime.templates.get_template('fixture').recipe
            old_hash = recipe_digest(definition | {'schema_version': 1})
            paths = runtime.paths
            runtime.close()
            record_path = paths.templates / 'fixture.json'
            envelope = json.loads(record_path.read_bytes())
            envelope['storage_version'] = 2
            envelope['record']['recipe']['schema_version'] = 1
            record_path.write_bytes(encoded(envelope))
            (paths.templates / VERSION_FILE).write_bytes(b'2\n')
            with connect(paths.database) as conn:
                snapshot = json.loads(conn.execute('SELECT snapshot FROM translation_jobs WHERE id=?', (job['id'],)).fetchone()[0])
                snapshot['recipe']['schema_version'] = 1
                conn.execute('UPDATE translation_jobs SET snapshot=? WHERE id=?', (json.dumps(snapshot), job['id']))
                conn.execute('UPDATE document_baselines SET recipe_hash=?', (old_hash,))
                for row in conn.execute('SELECT id,payload FROM document_import_plans'):
                    payload = json.loads(row['payload'])
                    payload['recipe_hash'] = old_hash
                    if payload.get('baseline'):
                        payload['baseline']['recipe_hash'] = old_hash
                    conn.execute('UPDATE document_import_plans SET payload=? WHERE id=?', (json.dumps(payload), row['id']))
                batches = [tuple(row) for row in conn.execute('SELECT * FROM translation_batches')]
                history = [tuple(row) for row in conn.execute('SELECT * FROM translator_editor_history')]
            frozen_database(paths.database, paths.projects_config, 21)
            restarted = create_app(paths.root, environ={}, testing=True).extensions['scriptneko']
            try:
                with restarted.context():
                    with restarted.edit_work() as work:
                        current_job = JobRepository(work.connection).get(job['id'])
                        restarted.jobs.validate(work, current_job)
                        self.assertEqual(current_job['snapshot']['recipe'], definition)
                        self.assertEqual([tuple(row) for row in work.connection.execute('SELECT * FROM translation_batches')], batches)
                    self.assertEqual(restarted.transfers.apply(actor, project, plan['id'], choices), result)
                    with self.assertRaises(EditError) as stale:
                        restarted.transfers.apply(actor, project, pending['id'], {})
                    self.assertEqual(stale.exception.code, 'conflict')
                    restarted.edit_exporter.artifact(*FixtureData(restarted.paths.database).document('Fixture', 'import.json'))
                    fresh = restarted.transfers.preview(actor, project, {'source_key': 'import.json'})
                    if fresh['id']:
                        restarted.transfers.apply(actor, project, fresh['id'], {item['key']: 'keep' for item in fresh['changes']})
                    else:
                        self.assertEqual(fresh['changes'], [])
                    restarted.edit_exporter.artifact(*FixtureData(restarted.paths.database).document('Fixture', 'import.json'))
                    self.assertEqual(restarted.editing.entries(FixtureData(restarted.paths.database).project_id('Fixture')), before_entries)
                    with connect(paths.database) as conn:
                        self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM translator_editor_history')], history)
            finally:
                restarted.close()

    def test_only_explicit_current_version_and_canonical_options_are_accepted(self):
        for version in (None, 1, True, '2', 3):
            old = recipe()
            if version is None:
                del old['schema_version']
            else:
                old['schema_version'] = version
            with self.subTest(version=version), self.assertRaises(FormatError):
                validate_recipe(old)
        self.assertEqual(validate_recipe(upgrade_recipe(recipe()))['schema_version'], 2)
        registry = default_registry()
        for old in (recipe('xml', base_unit_xpath='.//row', id_attribute='@id', source_tag_path='text'),
                    recipe('csv', text_column=2)):
            with self.assertRaises(FormatError):
                validate_recipe(old | {'schema_version': 2})
            with self.assertRaises(FormatError):
                registry.parse(old['template_type'], b'', old['config'])
            with self.assertRaises(FormatError):
                upgrade_recipe(old | {'schema_version': 2})

    def test_xml_alias_precedence_and_inline_namespace_roundtrip(self):
        registry = default_registry()
        raw = b'<root xmlns:x="urn:x"><row id="one"><x:text>Hello <x:b>world</x:b></x:text></row></root>'
        for selectors in ({}, {'id_source': '', 'source_path': ''},
                          {'id_source': '@id', 'source_path': 'x:text'}):
            old = recipe('xml', base_unit_xpath='.//row', id_attribute='@id', source_tag_path='x:text',
                         namespace_map={'x': 'urn:x'}, write_target=True, **selectors)
            original = deepcopy(old)
            current = upgrade_recipe(old)
            self.assertEqual(old, original)
            self.assertNotIn('id_attribute', current['config'])
            self.assertNotIn('source_tag_path', current['config'])
            parsed = registry.parse('xml', raw, current['config'])
            self.assertEqual((parsed.units[0].key, parsed.units[0].source), ('one', 'Hello <x:b>world</x:b>'))
            result = registry.render(parsed, {'one': 'Witaj <x:b>świecie</x:b>'}, current['config'])
            self.assertIn('świecie', registry.parse('xml', result, current['config']).units[0].target)
        conflict = recipe('xml', base_unit_xpath='.//row', id_source='@current', id_attribute='@old',
                          source_path='current', source_tag_path='old')
        self.assertEqual(upgrade_recipe(conflict)['config'],
                         dict(base_unit_xpath='.//row', id_source='@current', source_path='current'))

    def test_csv_implicit_column_becomes_explicit_but_null_stays_disabled(self):
        registry = default_registry()
        raw = b'one;F;"Hello;\nworld";Old\r\n'
        for options, gender in (({}, 'F'), ({'gender_column': None}, 'unknown')):
            old = recipe('csv', id_column=0, text_column=2, target_column=3, **options)
            current = upgrade_recipe(old)
            self.assertEqual(current['config']['gender_column'], options.get('gender_column', 1))
            document = registry.parse('csv', raw, current['config'])
            self.assertEqual((document.units[0].source, document.units[0].gender), ('Hello;\nworld', gender))
            output = registry.render(document, {'one': 'Nowe;\nsłowa'}, current['config'])
            parsed = registry.parse('csv', output, current['config'])
            self.assertEqual((parsed.units[0].source, parsed.units[0].target), ('Hello;\nworld', 'Nowe;\nsłowa'))

    def test_plugin_owned_options_are_not_reinterpreted(self):
        old = recipe('external', id_attribute={'private': 4}, source_tag_path=[1])
        del old['schema_version']
        self.assertEqual(upgrade_recipe(old), old | {'schema_version': 2})

    def test_v2_catalog_restart_preserves_receipts_and_resumes_after_partial_publication(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            (directory / VERSION_FILE).write_bytes(b'2\n')
            originals = {}
            for name in ('a', 'b'):
                record = dict(name=name, revision='a' * 64, deleted=False,
                              recipe=recipe('csv', text_column=2) | {'name': name},
                              receipt=dict(operation_id='operation-retained', fingerprint='b' * 64),
                              creations=['creation-retained'])
                originals[name] = record
                (directory / (name + '.json')).write_bytes(encoded(dict(storage_version=2, record=record)))
            def interrupt(path, content):
                atomic_write(path, content)
                raise OSError('Interrupted after publication')
            with patch('scriptneko.bootstrap.recipe_migration.atomic_write', side_effect=interrupt):
                with self.assertRaises(OSError):
                    migrate_recipes(directory)
            self.assertEqual((directory / VERSION_FILE).read_bytes(), b'2\n')
            self.assertEqual(migrate_recipes(directory), 1)
            for name, original in originals.items():
                result = json.loads((directory / (name + '.json')).read_bytes())
                self.assertEqual(result, dict(storage_version=STORAGE_VERSION,
                    record=original | {'recipe': upgrade_recipe(original['recipe'])}))
            self.assertEqual(migrate_recipes(directory), 0)

    def test_v22_rolls_back_all_snapshots_and_ledger_then_retries_without_requeue(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'fixture.db'
            migrate(path, migrations=MIGRATIONS[:21])
            with connect(path) as conn:
                conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin')")
                conn.execute("INSERT INTO projects(id,folder,storage_key) VALUES ('project','Fixture','fixture')")
                for name, definition in (('first', recipe('csv', text_column=2)), ('bad', {'schema_version': 99}), ('compacted', None)):
                    conn.execute('INSERT INTO documents(id,project_id,file_key) VALUES (?,\'project\',?)', ('doc-'+name, name))
                    snapshot = {'keep': {'settings': [1, 2]}}
                    if definition is not None:
                        snapshot['recipe'] = definition
                    conn.execute('''INSERT INTO translation_jobs(id,folder,file_key,project_id,actor_id,provider,
                        source_hash,snapshot,state,created_at,updated_at) VALUES (?,'Fixture',?,'project',1,
                        'provider','hash',?,'uncertain',1,2)''', (name, name, json.dumps(snapshot)))
                before = list(conn.iterdump())
            with self.assertRaisesRegex(MigrationError, 'bad'):
                migrate(path)
            with connect(path) as conn:
                self.assertEqual(list(conn.iterdump()), before)
                conn.execute("DELETE FROM translation_jobs WHERE id='bad'")
                before_rows = {row['id']: dict(row) for row in conn.execute('SELECT * FROM translation_jobs')}
            self.assertEqual(migrate(path), len(MIGRATIONS) - 21)
            with connect(path) as conn:
                for row in conn.execute('SELECT * FROM translation_jobs'):
                    before = before_rows[row['id']]
                    snapshot = json.loads(before['snapshot'])
                    if 'recipe' in snapshot:
                        snapshot['recipe'] = upgrade_recipe(snapshot['recipe'])
                    self.assertEqual(json.loads(row['snapshot']), snapshot)
                    self.assertEqual({key:row[key] for key in before} | {'snapshot': ''}, before | {'snapshot': ''})
                    self.assertEqual(row['document_id'], 'doc-'+row['id'])
                after = list(conn.iterdump())
            self.assertEqual(migrate(path), 0)
            with connect(path) as conn:
                self.assertEqual(list(conn.iterdump()), after)
