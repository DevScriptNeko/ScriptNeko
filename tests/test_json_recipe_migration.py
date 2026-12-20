"""V61 JSON adoption retains edits, frozen exchanges and import receipts."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate
from scriptneko.adapters.persistence.recipe_definitions import upgrade_recipe
from scriptneko.adapters.persistence.json_recipe_schema import HISTORY_FILE, recipe_hash
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.recipe_storage import VERSION_FILE, digest, encoded
from scriptneko.bootstrap.recipe_migration import migrate_recipes
from scriptneko.formats.contracts import FormatError
from scriptneko.formats.recipes import validate_recipe
from scriptneko.project_packages.recipe_mappings import adopt_sections


def historical_recipe():
    return dict(schema_version=2, name='JSON fixture', description='Synthetic',
                file_extension='.json', template_type='json',
                config=dict(text_path='rows', id_field='id', text_field='text',
                            target_text_fields=['translation'], speaker_field='who',
                            gender_field='sex', gender_map={'female': 'F'}))


class JsonRecipeMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.directory = self.root / 'game_templates'
        self.directory.mkdir()
        self.database = self.root / 'fixture.db'
        self.projects = self.root / 'projects.json'
        migrate(self.database, migrations=MIGRATIONS[:60])
        self.old = historical_recipe()
        self.current = upgrade_recipe(self.old)
        self.record = dict(name=self.old['name'], revision=digest(self.old), deleted=False,
                           recipe=self.old, receipt=dict(operation_id='fixture-operation', fingerprint='a'*64),
                           creations=['fixture-creation'])
        self.path = self.directory / 'fixture.json'
        self.path.write_bytes(encoded(dict(storage_version=3, record=self.record)))
        (self.directory / VERSION_FILE).write_bytes(b'3\n')
        with connect(self.database) as conn:
            conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES ('project','Fixture','fixture','{}')")
            conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('document','project','sample.json')")
            conn.execute('INSERT INTO document_baselines VALUES (?,?,?,?,?)',
                         ('document', 'source-hash', 'output-hash', recipe_hash(self.old), '{"recipe_name":"JSON fixture","keep":true}'))
            conn.execute('INSERT INTO translation_baselines VALUES (?,?,?)',
                         ('project', 'sample.json', json.dumps(dict(recipe_hash=recipe_hash(self.old), completed={'1':'translated-hash'}, released=False))))
            conn.execute('INSERT INTO export_artifacts(id,document_id,source_hash,output_hash,revisions,recipe) VALUES (?,?,?,?,?,?)',
                         ('artifact','document','source','output','{"1":7}',json.dumps(self.old)))
            conn.execute('INSERT INTO document_import_plans(id,actor_key,document_id,payload,applied_result) VALUES (?,?,?,?,?)',
                         ('plan', 'actor', 'document', json.dumps(dict(recipe_hash=recipe_hash(self.old))), '{"retained":true}'))

    def test_catalog_and_database_adopt_only_matching_hashes_and_preserve_receipts(self):
        migrate_recipes(self.directory)
        record = json.loads(self.path.read_bytes())['record']
        self.assertEqual(record, self.record | {'recipe':self.current})
        journal = json.loads((self.directory / HISTORY_FILE).read_bytes())
        self.assertEqual(journal['hashes'][recipe_hash(self.old)], recipe_hash(self.current))
        with connect(self.database) as conn:
            before_plan = tuple(conn.execute('SELECT * FROM document_import_plans').fetchone())
        self.assertEqual(migrate(self.database, projects_file=self.projects), len(MIGRATIONS) - 60)
        with connect(self.database) as conn:
            baseline = dict(conn.execute('SELECT * FROM document_baselines').fetchone())
            self.assertEqual(baseline['recipe_hash'], recipe_hash(self.current))
            self.assertEqual((baseline['source_hash'],baseline['output_hash'],baseline['snapshot']),
                             ('source-hash','output-hash','{"recipe_name":"JSON fixture","keep":true}'))
            payload = json.loads(conn.execute('SELECT payload FROM translation_baselines').fetchone()[0])
            self.assertEqual(payload['recipe_hash'], recipe_hash(self.current))
            self.assertEqual(payload['completed'], {'1':'translated-hash'})
            self.assertEqual(tuple(conn.execute('SELECT * FROM document_import_plans').fetchone()), before_plan)
            artifact = conn.execute('SELECT * FROM export_artifacts').fetchone()
            self.assertEqual(json.loads(artifact['recipe']), self.current)
            self.assertEqual((artifact['output_hash'],artifact['revisions']), ('output','{"1":7}'))
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        before = self.path.read_bytes()
        self.assertEqual(migrate_recipes(self.directory), 0)
        self.assertEqual(migrate(self.database, projects_file=self.projects), 0)
        self.assertEqual(self.path.read_bytes(), before)

    def test_crash_after_journal_before_recipe_publication_resumes(self):
        from scriptneko.adapters.recipe_storage import atomic_write
        def interrupt(path, content):
            atomic_write(path, content)
            if path.name == HISTORY_FILE:
                raise OSError('simulated crash after durable journal')
        original = self.path.read_bytes()
        with patch('scriptneko.bootstrap.recipe_migration.atomic_write', side_effect=interrupt), self.assertRaises(OSError):
            migrate_recipes(self.directory)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual((self.directory / VERSION_FILE).read_bytes(), b'3\n')
        migrate_recipes(self.directory)
        migrate(self.database, projects_file=self.projects)
        with connect(self.database) as conn:
            self.assertEqual(conn.execute('SELECT recipe_hash FROM document_baselines').fetchone()[0], recipe_hash(self.current))

    def test_bad_journal_rolls_back_database_and_ledger(self):
        (self.directory / HISTORY_FILE).write_bytes(encoded(dict(version=1, hashes={'bad':'hash'})))
        with connect(self.database) as conn:
            before = list(conn.iterdump())
        with self.assertRaises((MigrationError, ValueError)):
            migrate(self.database, projects_file=self.projects)
        with connect(self.database) as conn:
            self.assertEqual(list(conn.iterdump()), before)

    def test_current_runtime_rejects_old_aliases_instead_of_guessing(self):
        with self.assertRaises(FormatError):
            validate_recipe(self.old)
        with self.assertRaises(FormatError):
            validate_recipe(self.current | {'config':self.current['config'] | {'text_path':'rows'}})
        self.assertEqual(validate_recipe(self.current), self.current)

    def test_archived_hashes_adopt_without_changing_entry_identity_or_content(self):
        recipes = {self.old['name']:deepcopy(self.old)}
        sections = dict(document_baselines=[dict(recipe_hash=recipe_hash(self.old), snapshot={'units':[dict(key='1', source='Hello')], 'keep':'yes'})],
                        translation_baselines=[dict(payload=dict(recipe_hash=recipe_hash(self.old), completed={'1':'saved'}))],
                        translator_editor_entries=[dict(unit_id='1', source_text='Hello', target_text='Cześć', revision=7)])
        before = deepcopy(sections)
        adopt_sections(recipes, sections)
        self.assertEqual(recipes[self.old['name']], self.current)
        self.assertEqual(sections['document_baselines'][0]['recipe_hash'], recipe_hash(self.current))
        self.assertEqual(sections['translation_baselines'][0]['payload']['recipe_hash'], recipe_hash(self.current))
        self.assertEqual(sections['translator_editor_entries'], before['translator_editor_entries'])
        self.assertEqual(sections['document_baselines'][0]['snapshot'], before['document_baselines'][0]['snapshot'])

    def test_missing_description_catalog_and_job_adopt_the_same_runtime_hash(self):
        stored = deepcopy(self.old)
        stored.pop('description')
        runtime_recipe = stored | {'description': ''}
        current = upgrade_recipe(stored)
        self.assertEqual(current['description'], '')
        self.path.write_bytes(encoded(dict(storage_version=3, record=self.record | {'recipe': stored})))
        with connect(self.database) as conn:
            conn.execute('UPDATE document_baselines SET recipe_hash=?', (recipe_hash(runtime_recipe),))
            conn.execute('UPDATE translation_baselines SET payload=?',
                         (json.dumps(dict(recipe_hash=recipe_hash(runtime_recipe), completed={'1': 'saved'})),))
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin')")
            frozen = dict(recipe=stored, settings={'retain': 'verbatim'}, source='Hello')
            conn.execute('''INSERT INTO translation_jobs(id,folder,file_key,project_id,document_id,source_context,
                actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                VALUES ('job','Fixture','sample.json','project','document',?,1,'fixture','raw-source',?,'completed',1,2)''',
                (json.dumps(dict(version=1, document_id='document')), json.dumps(frozen)))
            before_job = dict(conn.execute("SELECT * FROM translation_jobs WHERE id='job'").fetchone())
            exchange = dict(request=dict(system='Exact old system instruction\nKeep whitespace.', user='1::F::Hello'),
                            recipe=stored, rows=[dict(key='1', source='Hello')])
            conn.execute('''INSERT INTO translation_batches(id,job_id,position,snapshot,state,result,operation_id,unit_count)
                VALUES ('batch','job',0,?,'applied','{"1":"Cześć"}','preserve-operation',1)''', (json.dumps(exchange),))
            conn.execute('''INSERT INTO translation_attempts(id,batch_id,number,state,started_at,finished_at,response_text,response_tokens)
                VALUES ('attempt','batch',1,'received',1,2,'Exact model response\n1::Cześć',32)''')
            before_batch = tuple(conn.execute("SELECT * FROM translation_batches WHERE id='batch'").fetchone())
            before_attempt = tuple(conn.execute("SELECT * FROM translation_attempts WHERE id='attempt'").fetchone())
        migrate_recipes(self.directory)
        published = json.loads(self.path.read_bytes())['record']
        self.assertEqual(published['recipe'], current)
        self.assertEqual(published['receipt'], self.record['receipt'])
        journal = json.loads((self.directory / HISTORY_FILE).read_bytes())['hashes']
        self.assertEqual(journal[recipe_hash(stored)], recipe_hash(current))
        self.assertEqual(journal[recipe_hash(runtime_recipe)], recipe_hash(current))
        migrate(self.database, projects_file=self.projects)
        with connect(self.database) as conn:
            job = dict(conn.execute("SELECT * FROM translation_jobs WHERE id='job'").fetchone())
            self.assertEqual(json.loads(job['snapshot']), frozen | {'recipe': current})
            self.assertEqual(job | {'snapshot': ''}, before_job | {'snapshot': ''})
            self.assertEqual(tuple(conn.execute("SELECT * FROM translation_batches WHERE id='batch'").fetchone()), before_batch)
            self.assertEqual(tuple(conn.execute("SELECT * FROM translation_attempts WHERE id='attempt'").fetchone()), before_attempt)
            self.assertEqual(conn.execute('SELECT recipe_hash FROM document_baselines').fetchone()[0], recipe_hash(current))
            baseline = json.loads(conn.execute('SELECT payload FROM translation_baselines').fetchone()[0])
            self.assertEqual(baseline, dict(recipe_hash=recipe_hash(current), completed={'1': 'saved'}))


if __name__ == '__main__':
    unittest.main()
