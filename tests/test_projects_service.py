"""Project use cases without Flask, network, runtime globals or private data."""
from fixture_data import insert_entry
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork, ProjectCatalog, DocumentsRepository
from fixture_data import FixtureData
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.storage import DocumentStorage
from scriptneko.adapters.project_creations import ProjectCreations
from scriptneko.services.projects import ProjectsService, ProjectError


class ProjectsServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'fixture.db'
        migrate(self.path)
        self.work = partial(ProjectsUnitOfWork, self.path)
        self.storage = DocumentStorage(self.root / 'projects', self.work)
        self.creations = ProjectCreations(self.root / 'projects', self.work, lambda *args: None)
        self.service = ProjectsService(self.work, self.creations)
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin'),(2,'member','hash','translator')")
        self.project = self.service.create(1, {'folder': 'Island', 'name': 'Test', 'guest_password_hash': 'private'})

    def test_document_registration_rejects_portable_aliases_without_rewriting_keys(self):
        from scriptneko.services.edits import EditError
        other = self.service.create(1, {'folder': 'Other', 'name': 'Other'})
        with self.work(write=True) as work:
            docs = DocumentsRepository(work.connection)
            identity = docs.ensure(self.project['id'], 'Chapter/Café.json')
            self.assertEqual(docs.ensure(self.project['id'], 'Chapter/Café.json'), identity)
            for key in ['chapter/café.json', 'Chapter/Cafe\u0301.json']:
                with self.subTest(key=key), self.assertRaises(EditError) as error:
                    docs.ensure(self.project['id'], key)
                self.assertEqual(error.exception.code, 'conflict')
            for key in ['Chapter\\other.json', '../escape.json', 'CON.json', '\ud800.json', 'x' * 1025]:
                with self.subTest(key=repr(key)), self.assertRaises(EditError) as error:
                    docs.ensure(self.project['id'], key)
                self.assertEqual(error.exception.code, 'invalid')
            self.assertNotEqual(docs.ensure(other['id'], 'Chapter/Café.json'), identity)
            self.assertEqual([tuple(row) for row in work.connection.execute(
                'SELECT id,file_key FROM documents WHERE project_id=?', (self.project['id'],))],
                [(identity, 'Chapter/Café.json')])
            work.commit()

    def test_read_create_status_and_pagination_policy(self):
        second = self.service.create(1, {'folder': 'Other', 'name': 'Other'})
        self.assertEqual(second['templates'], [])
        self.assertEqual(self.service.list(2)['total'], 0)
        with self.assertRaises(ProjectError) as error:
            self.service.get(2, self.project['id'])
        self.assertEqual(error.exception.code, 'not_found')
        self.service.assign(1, self.project['id'], 2)
        self.service.assign(1, self.project['id'], 2)  # idempotent
        self.assertEqual(self.service.list(2)['total'], 1)
        self.assertEqual(self.service.get(2, self.project['id']), self.project)
        with self.assertRaises(ProjectError) as caught:
            self.service.get(2, 'Island')
        self.assertEqual(caught.exception.code, 'not_found')
        self.assertNotIn('guest_password_hash', self.project)
        self.assertEqual(self.service.list(1, limit=1, offset=1)['items'], [second])
        for operation in (lambda: self.service.create(2, {'folder': 'X', 'name': 'X'}),
                          lambda: self.service.set_status(2, self.project['id'], 'paused'),
                          lambda: self.service.assign(2, self.project['id'], 2),
                          lambda: self.service.members(2, self.project['id'])):
            with self.assertRaises(ProjectError) as error:
                operation()
            self.assertEqual(error.exception.code, 'forbidden')
        self.service.set_status(1, self.project['id'], 'paused')
        self.assertEqual(self.service.get(2, self.project['id'])['status'], 'paused')
        self.service.assign(1, self.project['id'], 2, remove=True)
        self.service.assign(1, self.project['id'], 2, remove=True)
        self.assertEqual(self.service.list(2)['total'], 0)

    def test_current_roles_and_activity_checked_in_each_transaction(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
        with self.assertRaises(ProjectError) as error:
            self.service.create(1, {'folder': 'X', 'name': 'X'})
        self.assertEqual(error.exception.code, 'forbidden')
        with connect(self.path) as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
        with self.assertRaises(ProjectError) as error:
            self.service.list(1)
        self.assertEqual(error.exception.code, 'unauthenticated')

    def test_access_and_roles_use_project_id_when_another_folder_equals_that_id(self):
        identity = self.project['id']
        other = self.service.create(1, {'folder': identity, 'name': 'ID-shaped folder'})
        self.service.assign(1, identity, 2, roles=['editor'])
        with self.work() as work:
            repo = work.projects
            self.assertEqual(repo.get(identity).id, identity)
            self.assertEqual(repo.at_location(identity).id, other['id'])
            self.assertIsNone(repo.get('Island'))
            self.assertTrue(repo.has_access(2, identity))
            self.assertFalse(repo.has_access(2, self.project['folder']))
            self.assertFalse(repo.has_access(2, other['id']))
            self.assertEqual(repo.members(identity), [{'id':2,'username':'member','role':'translator','is_active':True,
                'allow_ai_chat':False,'ai_chat_revision':0,
                'ai_chat_limits':{'daily_tokens':1000000,'daily_calls':200,'monthly_tokens':10000000}}])
            self.assertEqual(repo.members(other['id']), [])
            self.assertEqual(repo.roles(identity, 2), ['editor'])
            self.assertEqual(repo.roles(other['id'], 2), [])
        self.assertEqual([row['id'] for row in self.service.list(2)['items']], [identity])
        self.assertEqual(self.service.get(1, identity)['folder'], 'Island')
        self.assertEqual(self.service.members(1, identity)[0]['id'], 2)
        for operation in (lambda: self.service.members(1, self.project['folder']),
                          lambda: self.service.assign(1, self.project['folder'], 2)):
            with self.assertRaises(ProjectError) as error:
                operation()
            self.assertEqual(error.exception.code, 'not_found')
        self.service.assign(1, other['id'], 2, roles=['proofreader'])
        self.service.assign(1, other['id'], 2, remove=True, roles=[])
        self.assertEqual(self.service.roles(1, identity, 2), ['editor'])
        self.assertEqual(self.service.get(2, identity)['id'], identity)
        self.service.retire(1, other['id'], delete_folder=False)
        self.assertEqual(self.service.roles(1, identity, 2), ['editor'])
        self.assertEqual([row['id'] for row in self.service.list(2)['items']], [identity])

    def test_project_repository_identity_survives_changed_folder_and_retirement_keeps_other_acl(self):
        first = self.project['id']
        second = self.service.create(1, {'folder': 'Other', 'name': 'Other'})['id']
        self.service.assign(1, first, 2, roles=['editor'])
        self.service.assign(1, second, 2, roles=['proofreader'])
        # A synthetic catalog relocation is not a public rename operation.
        with self.work(write=True) as work:
            work.connection.execute('UPDATE projects SET folder=?,storage_key=? WHERE id=?', ('Relocated', 'relocated', first))
            work.commit()
        self.assertEqual(self.service.get(2, first)['id'], first)
        self.assertEqual(self.service.members(1, first)[0]['id'], 2)
        self.assertEqual(self.service.roles(1, first, 2), ['editor'])
        self.service.retire(1, first, delete_folder=False)
        with self.work() as work:
            self.assertFalse(work.projects.has_access(2, first))
            self.assertEqual(work.projects.roles(first, 2), [])
            self.assertTrue(work.projects.has_access(2, second))
            self.assertEqual(work.projects.roles(second, 2), ['proofreader'])

    def test_duplicate_and_invalid_requests_do_not_create_partial_records(self):
        for folder in ('../escape', 'A/B', 'CON', 'C:drive', 'x.', 'x '):
            with self.subTest(folder=folder), self.assertRaises(ProjectError):
                self.service.create(1, {'folder': folder, 'name': 'X'})
        with self.assertRaises(ProjectError) as error:
            self.service.create(1, {'folder': 'island', 'name': 'Duplicate on Windows'})
        self.assertEqual(error.exception.code, 'conflict')
        for status in ('unknown', [], None):
            with self.assertRaises(ProjectError):
                self.service.set_status(1, self.project['id'], status)
        for args in ({'limit': 101}, {'offset': -1}, {'limit': True}):
            with self.assertRaises(ProjectError):
                self.service.list(1, **args)
        self.assertEqual(self.service.list(1)['total'], 1)

    def test_storage_failure_rolls_back_catalog(self):
        with patch('scriptneko.adapters.project_creations.atomic_write', side_effect=OSError('synthetic full disk')):
            with self.assertRaises(ProjectError) as error:
                self.service.create(1, {'folder': 'Failed', 'name': 'Failed'})
        self.assertEqual(error.exception.code, 'unavailable')
        self.assertFalse((self.root / 'projects/Failed').exists())
        self.assertEqual(list(self.creations.directory.iterdir()), [])
        self.assertEqual(self.service.list(1)['total'], 1)

    def test_recipe_assignments_have_one_strict_model_at_service_and_repository(self):
        invalid = [{'template': 'First'}, {'template': 'First', 'templates': ['Second']}]
        invalid += [{'templates': value} for value in ('First', None, {}, [1], [{}], [''], [' '], [' First'], ['First', 'First'])]
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ProjectError):
                self.service.create(1, {'folder': 'Invalid', 'name': 'Invalid'} | values)
            with self.subTest(values=values), self.assertRaises(ProjectError):
                with self.work(write=True) as work:
                    work.projects.patch(self.project['id'], values)
                    work.commit()
        with self.work(write=True) as work:
            selected = work.projects.patch(self.project['id'], {'templates': ['Second', 'First']})
            public = selected.public()
            public['templates'].clear()
            self.assertEqual(selected.metadata['templates'], ['Second', 'First'])
            work.commit()
        self.assertEqual(self.service.get(1, self.project['id'])['templates'], ['Second', 'First'])

    def test_recipe_selection_preserves_priority_and_explicit_file_choice(self):
        from scriptneko.adapters.project_recipes import ProjectRecipes
        from scriptneko.formats.builtins import default_registry

        recipes = [dict(name=name, file_extension='.json', template_type='json', schema_version=2,
                        config={'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}})
                   for name in ('First', 'Second')]
        store = SimpleNamespace(lock=RLock(), registry=default_registry(), definitions=lambda: recipes)
        selector = ProjectRecipes(catalog=ProjectCatalog(self.work), store=store)
        source = self.root / 'source.json'
        source.write_text('{"entries":[{"id":"one","text":"Hello"}]}', encoding='utf-8')
        with self.work(write=True) as work:
            work.projects.patch(self.project['id'], {'templates': ['Second', 'First']})
            work.commit()
        self.assertEqual(selector.get_template_for_file(self.project['id'], source).name, 'Second')
        self.assertEqual(selector.get_template_for_file(self.project['id'], 'virtual.json').name, 'Second')
        names = selector.get_project_template_names(self.project['id'])
        names.clear()
        self.assertEqual(selector.get_project_template_names(self.project['id']), ['Second', 'First'])
        from scriptneko.adapters.format_files import GenericFileTemplate
        replacement = recipes[1] | {'config': {'mapping': recipes[1]['config']['mapping'] |
                                             {'sources': [{'pointer': '/absent'}]}}}
        selector.register_template('Second', GenericFileTemplate(replacement))
        # Same name and unchanged source bytes must not reuse the old match.
        self.assertEqual(selector.get_template_for_file(self.project['id'], source).name, 'First')
        selector.file_recipe = lambda project, path: 'First'
        self.assertEqual(selector.get_template_for_file(self.project['id'], source).name, 'First')
        with self.work(write=True) as work:
            work.projects.patch(self.project['id'], {'templates': []})
            work.commit()
        self.assertIsNone(selector.get_template_for_file(self.project['id'], source))

    def test_fixture_updates_are_atomic_and_catalog_snapshots_are_detached(self):
        catalog = ProjectCatalog(self.work)
        seed = FixtureData(self.path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(seed.patch_project_metadata, 'Island', {'info_text': 'new'})
            second = pool.submit(seed.patch_project_metadata, 'Island', {'allow_chat': False})
            first.result()
            second.result()
        record = catalog.get(self.project['id'])
        self.assertEqual(record['info_text'], 'new')
        self.assertFalse(record['allow_chat'])
        record['info_text'] = 'not saved'
        self.assertEqual(catalog.get(self.project['id'])['info_text'], 'new')
        self.service.assign(1, self.project['id'], 2)
        self.service.retire(1, self.project['id'], delete_folder=False)
        self.assertEqual(self.service.list(2)['total'], 0)
        self.assertIsNone(catalog.get(self.project['id']))
        self.assertEqual(catalog.list(), [])
        with self.assertRaises(ProjectError):
            self.service.create(1, {'folder': 'Island', 'name': 'Must explicitly restore historical project'})

    def test_document_identity_storage_and_legacy_import_are_consistent(self):
        with self.work(write=True) as work:
            docs = DocumentsRepository(work.connection)
            identity = docs.ensure(self.project['id'], 'chapter/dialogue.json')
            self.assertEqual(docs.ensure(self.project['id'], 'chapter/dialogue.json'), identity)
            insert_entry(work.connection, 'Island', 'chapter/dialogue.json', unit_id='54.660', source_text='hot')
            work.commit()
        self.assertEqual(self.storage.resolve(self.project['id'], identity), self.root / 'projects/Island/chapter/dialogue.json')
        with self.assertRaises(ProjectError):
            self.storage.resolve('other-project', identity)
        with self.work() as work:
            self.assertEqual(DocumentsRepository(work.connection).location(identity)['file_key'], 'chapter/dialogue.json')
        with self.assertRaises(sqlite3.ProgrammingError):
            work.connection.execute('SELECT 1')


if __name__ == '__main__':
    unittest.main()
