"""Project v1 HTTP contract, with real ACL/CSRF."""
from fixture_data import fixture_project_id

import test_plugin_app as fixture
import sqlite3
from unittest.mock import patch
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork


class ProjectsHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.client = fixture.application.app.test_client()
        fixture.authenticate(self.client)

    def test_invalid_unicode_is_json_400_without_catalog_or_storage_changes(self):
        baseline = self.client.get('/api/v1/projects').json
        root = fixture.TMP / 'projects'
        folders = set(root.iterdir())
        for invalid in ('\ud800', '\udfff'):
            for field, value in [('folder', invalid), ('name', invalid),
                                 ('engine', invalid), ('templates', [invalid])]:
                with self.subTest(field=field, invalid=repr(invalid)):
                    request = {'folder': 'UnicodeInvalid', 'name': 'Valid'} | {field: value}
                    response = self.client.post('/api/v1/projects', json=request)
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.json['code'], 'invalid')
                    self.assertEqual(self.client.get('/api/v1/projects').json, baseline)
                    self.assertEqual(set(root.iterdir()), folders)
        value = 'Zażółć 🐈\n第二章'
        created = self.client.post('/api/v1/projects', json={
            'folder': 'UnicodeValid', 'name': value, 'engine': 'provider🐈', 'templates': ['Receptura🐈']})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json['name'], value)
        self.assertEqual(self.client.get(created.headers['Location']).json, created.json)

    def test_create_commit_fault_is_json_503_and_uncertain_commit_remains_discoverable(self):
        values = {'folder': 'CommitFault', 'name': 'Commit fault'}
        before = self.client.get('/api/v1/projects').json
        with patch.object(ProjectsUnitOfWork, 'commit', side_effect=sqlite3.OperationalError('synthetic private detail')):
            response = self.client.post('/api/v1/projects', json=values)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json['code'], 'unavailable')
        self.assertNotIn('synthetic private detail', response.get_data(as_text=True))
        self.assertEqual(self.client.get('/api/v1/projects').json, before)
        self.assertFalse((fixture.TMP / 'projects/CommitFault').exists())
        commit = ProjectsUnitOfWork.commit

        def uncertain(work):
            commit(work)
            raise sqlite3.OperationalError('synthetic lost ACK')

        with patch.object(ProjectsUnitOfWork, 'commit', uncertain):
            response = self.client.post('/api/v1/projects', json=values)
        self.assertEqual(response.status_code, 503)
        projects = self.client.get('/api/v1/projects').json['items']
        created = next(project for project in projects if project['folder'] == 'CommitFault')
        self.assertEqual(self.client.get('/api/v1/projects/' + created['id']).status_code, 200)
        self.assertTrue((fixture.TMP / 'projects/CommitFault').is_dir())
        self.assertEqual(self.client.post('/api/v1/projects', json=values).status_code, 409)

    def test_v1_records_status_and_access(self):
        response = self.client.post('/api/v1/projects', json={'folder': 'New', 'name': 'New'})
        self.assertEqual(response.status_code, 201, response.json)
        identity = response.json['id']
        self.assertEqual(self.client.get(response.headers['Location']).json['folder'], 'New')
        self.assertTrue((fixture.TMP / 'projects/New').is_dir())
        self.assertEqual(self.client.patch(f'/api/v1/projects/{identity}/status', json={'status':'paused'}).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/projects/' + identity).json['status'], 'paused')
        self.assertEqual(self.client.patch(f'/api/v1/projects/{identity}/status', json={'status': 'active'}).status_code, 200)
        self.assertEqual(fixture.application.templates.get_project(fixture_project_id(fixture.application, 'New'))['status'], 'active')
        self.assertEqual(self.client.put(f'/api/v1/projects/{identity}/members/2').status_code, 204)
        self.assertEqual(self.client.get(f'/api/v1/projects/{identity}/members').json['items'][0]['id'], 2)
        self.assertEqual(self.client.delete(f'/api/v1/projects/{identity}/members/2').status_code, 204)
        self.assertEqual(self.client.get(f'/api/v1/projects/{identity}/members').json['items'], [])
        self.assertEqual(self.client.post('/api/v1/projects', json={'folder': 'Legacy', 'name': 'Legacy'}).status_code, 201)
        self.assertEqual({p['folder'] for p in self.client.get('/api/v1/projects').json['items']}, {'Fixture', 'New', 'Legacy'})

    def test_policy_csrf_validation_and_safe_errors(self):
        identity = self.client.get('/api/v1/projects').json['items'][0]['id']
        for values in ({'template': 'fixture'}, {'templates': 'fixture'}, {'templates': ['fixture', 'fixture']}, {'templates': [' fixture']}):
            with self.subTest(values=values):
                self.assertEqual(self.client.post('/api/v1/projects', json={'folder': 'BadRecipe', 'name': 'Invalid'} | values).status_code, 400)
        self.assertEqual(self.client.get('/api/v1/projects?limit=101').status_code, 400)
        self.assertEqual(self.client.patch(f'/api/v1/projects/{identity}/status', json={'status': []}).status_code, 400)
        self.assertEqual(self.client.post('/api/v1/projects', json={'folder': 'Fixture', 'name': 'Dup'}).status_code, 409)
        self.assertEqual(self.client.post('/api/v1/projects', json={'folder': 'X', 'name': 'X'}, headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        fixture.authenticate(self.client, admin=False)
        self.assertEqual(self.client.get('/api/v1/projects').json['items'], [])
        self.assertEqual(self.client.get('/api/v1/projects/' + identity).status_code, 404)
        self.assertEqual(self.client.put(f'/api/v1/projects/{identity}/members/2').status_code, 403)
        self.assertEqual(self.client.post('/api/v1/projects', json={'folder': 'X', 'name': 'X'}).status_code, 403)
        client = fixture.application.app.test_client()
        self.assertEqual(client.get('/api/v1/projects').status_code, 401)

    def test_json_is_preserved_and_recipe_catalog_uses_database(self):
        before = (fixture.TMP / 'projects.json').read_bytes()
        self.client.post('/api/v1/projects', json={'folder': 'DBOnly', 'name': 'Database'})
        self.assertEqual(fixture.application.templates.get_project(fixture_project_id(fixture.application, 'DBOnly'))['name'], 'Database')
        self.assertEqual((fixture.TMP / 'projects.json').read_bytes(), before)

    def test_published_schema_matches_requests_responses_and_routes(self):
        import json
        from pathlib import Path
        from jsonschema import Draft202012Validator
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/projects.openapi.json').read_text(encoding='utf-8'))
        def validate(name, value):
            schema = {'$ref': '#/components/schemas/' + name, 'components': document['components']}
            Draft202012Validator(schema).validate(value)
        request = {'folder': 'Contract', 'name': 'Contract'}
        validate('CreateProject', request)
        created = self.client.post('/api/v1/projects', json=request)
        validate('Project', created.json)
        validate('ProjectPage', self.client.get('/api/v1/projects').json)
        validate('Members', self.client.get(created.headers['Location'] + '/members').json)
        roles_url = created.headers['Location'] + '/members/2/roles'
        validate('ProjectRoles', self.client.put(roles_url, json={'roles':['editor']}).json)
        validate('ProjectRoles', self.client.get(roles_url).json)
        validate('Error', self.client.post('/api/v1/projects', json=request).json)
        rules = {rule.rule.replace('<project_id>', '{project_id}').replace('<int:user_id>', '{user_id}'): rule.methods
                 for rule in fixture.application.app.url_map.iter_rules() if rule.endpoint.startswith('projects_v1.')}
        # Some paths have multiple Flask rules (one for each method).
        for path, operations in document['paths'].items():
            self.assertIn(path, rules)
            actual = set().union(*(rule.methods for rule in fixture.application.app.url_map.iter_rules()
                if rule.rule.replace('<project_id>', '{project_id}').replace('<int:user_id>', '{user_id}') == path))
            for method in operations.keys() - {'parameters'}:
                self.assertIn(method.upper(), actual)

    def test_wizard_and_role_assignments_use_service_transactions(self):
        self.assertEqual(self.client.post('/api/v1/projects', json={'folder': 'Wizard', 'name': 'Wizard', 'status':'draft'}).status_code, 201)
        projects = self.client.get('/api/v1/projects').json['items']
        project = next(p for p in projects if p['folder'] == 'Wizard')
        self.assertEqual(project['status'], 'draft')
        self.assertEqual(self.client.post('/api/v1/projects/' + project['id'] + '/finalize', json={'templates': ['fixture']}).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/projects/' + project['id']).json['status'], 'active')
        self.assertEqual(self.client.put('/api/v1/projects/' + project['id'] + '/members/2/roles', json={'roles': ['editor']}).status_code, 200)
        self.assertTrue(fixture.project_member(2, 'Wizard'))
        self.assertEqual(fixture.data().project_roles(2, 'Wizard'), ['editor'])
        self.assertEqual(self.client.put('/api/v1/projects/' + project['id'] + '/members/2/roles', json={'roles': ['invalid']}).status_code, 400)
        self.assertTrue(fixture.project_member(2, 'Wizard'))
        self.assertEqual(self.client.put('/api/v1/projects/' + project['id'] + '/members/2/roles', json={'roles': []}).status_code, 200)
        self.assertFalse(fixture.project_member(2, 'Wizard'))
