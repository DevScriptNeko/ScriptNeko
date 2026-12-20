"""Real disposable local/team cover resources, atomic commands and access rules."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch
from uuid import uuid4
from itsdangerous.timed import TimestampSigner

from jsonschema import Draft202012Validator
from PIL import Image
import test_plugin_app as fixture
from scriptneko.adapters.persistence.project_covers import CoverWork
from scriptneko.services.edits import Actor, EditError


def png(color):
    output = BytesIO()
    Image.new('RGB', (3, 2), color).save(output, 'PNG')
    return output.getvalue()


class Scenarios:
    def setUp(self):
        # Cover/revocation cases do not test cookie age. Keep their signer
        # instant stable after an observed future-cookie SignatureExpired;
        # real authority/session clocks and age-security tests stay unchanged.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = fixture.project_id()
        self.runtime.projects.assign(1, self.project, 2)
        self.url = '/api/v1/projects/' + self.project + '/cover'
        self.red, self.blue = png('red'), png('blue')

    def upload(self, data=None, revision=None, operation=None, client=None):
        if revision is None:
            current = self.admin.get(self.url)
            self.assertEqual(current.status_code, 200, current.json)
            revision = current.json['revision']
        response = (client or self.admin).put(self.url, data={
            'revision': revision, 'operation_id': operation or uuid4().hex,
            'file': (BytesIO(self.red if data is None else data), '../ignored.exe')})
        response.request.environ['wsgi.input'].close()
        return response

    def test_upload_read_projection_remove_and_unrelated_configuration(self):
        before = self.admin.get(self.url).json
        configuration_url = '/api/v1/projects/' + self.project + '/configuration'
        configuration = self.admin.get(configuration_url).json
        self.assertIsNone(before['cover'])
        saved = self.upload().json
        self.assertEqual(saved['cover']['sha256'], sha256(self.red).hexdigest())
        self.assertEqual(saved['cover']['mime'], 'image/png')
        self.assertEqual(saved['cover']['size'], len(self.red))
        self.assertEqual(self.admin.get(configuration_url).json['revision'], configuration['revision'])
        self.assertEqual(self.member.get(self.url).json['cover'], saved['cover'])
        content = self.member.get(self.url + '/content?revision=' + saved['revision'])
        self.assertEqual(content.data, self.red)
        self.assertEqual(content.headers['Content-Type'], 'image/png')
        self.assertEqual(content.headers['Cache-Control'], 'no-store')
        self.assertEqual(content.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(content.headers['ETag'], '"' + saved['revision'] + '"')
        public = self.admin.get('/api/v1/projects/' + self.project).json
        self.assertEqual(public['cover'], saved['cover'])
        self.assertIn('/cover/content?revision=' + saved['revision'], self.member.get('/my-projects').get_data(as_text=True))
        dashboard = self.runtime.dashboard.snapshot(1)
        self.assertEqual(dashboard['projects'][self.project]['cover'], saved['cover'])
        removed = self.admin.delete(self.url, json={'revision': saved['revision'], 'operation_id': uuid4().hex})
        self.assertEqual(removed.status_code, 200)
        self.assertIsNone(removed.json['cover'])
        self.assertNotEqual(removed.json['revision'], before['revision'])
        self.assertEqual(self.admin.get(self.url + '/content').status_code, 404)

    def test_receipts_replay_bind_bytes_revision_and_project_after_later_changes(self):
        initial = self.admin.get(self.url).json['revision']
        operation = uuid4().hex
        first = self.upload(revision=initial, operation=operation)
        self.assertEqual(first.status_code, 200)
        second = self.upload(self.blue)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.upload(revision=initial, operation=operation).json, first.json)
        conflict = self.upload(self.blue, revision=initial, operation=operation)
        self.assertEqual((conflict.status_code, conflict.json['code']), (409, 'operation_conflict'))
        self.assertEqual(self.upload(revision=initial).status_code, 409)
        self.assertEqual(self.admin.get(self.url + '/content').data, self.blue)

    def test_revision_prevents_a_b_a_and_stale_content_read(self):
        first = self.upload().json
        self.upload(self.blue)
        third = self.upload().json
        self.assertEqual(first['cover']['sha256'], third['cover']['sha256'])
        self.assertNotEqual(first['revision'], third['revision'])
        self.assertEqual(self.upload(self.blue, revision=first['revision']).status_code, 409)
        self.assertEqual(self.member.get(self.url + '/content?revision=' + first['revision']).status_code, 409)

    def test_thumbnail_is_prepared_bounded_revisioned_and_uses_current_access(self):
        output = BytesIO()
        Image.new('RGB', (1600, 1000), 'purple').save(output, 'PNG')
        original = output.getvalue()
        saved = self.upload(original).json
        with patch.object(self.runtime.image_derivatives, '_render', side_effect=AssertionError('Upload must prepare thumbnail')):
            thumbnail = self.member.get(self.url + '/thumbnail?revision=' + saved['revision'])
        self.assertEqual(thumbnail.status_code, 200)
        with Image.open(BytesIO(thumbnail.data)) as image:
            self.assertEqual(image.size, (640, 400))
        self.assertEqual(thumbnail.content_type, 'image/webp')
        self.assertEqual(thumbnail.headers['ETag'], '"' + sha256(thumbnail.data).hexdigest() + '"')
        self.assertEqual(thumbnail.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.member.get(self.url + '/content').data, original)
        for query in ('?revision=bad', '?revision=a&revision=b', '?variant=original'):
            self.assertEqual(self.member.get(self.url + '/thumbnail' + query).status_code, 400)
        self.upload(self.blue)
        self.assertEqual(self.member.get(self.url + '/thumbnail?revision=' + saved['revision']).status_code, 409)
        self.assertEqual(self.guest.get(self.url + '/thumbnail').status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(self.url + '/thumbnail').status_code, 403)
        latest = self.admin.get(self.url).json
        self.admin.delete(self.url, json={'revision': latest['revision'], 'operation_id': uuid4().hex})
        self.assertEqual(self.admin.get(self.url + '/thumbnail').status_code, 404)

    def test_two_writers_from_one_revision_have_one_winner(self):
        revision = self.admin.get(self.url).json['revision']
        def write(data):
            try:
                return self.runtime.project_covers.upload(Actor(1), self.project,
                    {'revision': revision, 'operation_id': uuid4().hex}, BytesIO(data))
            except EditError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, (self.red, self.blue)))
        self.assertEqual(sum(isinstance(result, dict) for result in results), 1)
        self.assertIn('conflict', results)

    def test_uncertain_commit_replay_and_rollback_do_not_duplicate_or_destroy_cover(self):
        initial = self.admin.get(self.url).json['revision']
        operation = uuid4().hex
        original = CoverWork.commit
        def committed_then_lost(work):
            original(work)
            raise sqlite3.OperationalError('private file location')
        with patch.object(CoverWork, 'commit', committed_then_lost):
            result = self.upload(revision=initial, operation=operation)
            self.assertEqual(result.status_code, 503)
            self.assertNotIn('private file location', result.get_data(as_text=True))
        confirmed = self.upload(revision=initial, operation=operation)
        self.assertEqual(confirmed.status_code, 200)
        with self.runtime.project_covers.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_cover_operations').fetchone()[0], 1)
        with patch.object(CoverWork, 'commit', side_effect=sqlite3.OperationalError('private')):
            self.assertEqual(self.upload(self.blue).status_code, 503)
        self.assertEqual(self.admin.get(self.url + '/content').data, self.red)
        self.assertEqual(self.admin.get(self.url).json['revision'], confirmed.json['revision'])

    def test_full_decoder_limits_and_invalid_payloads_preserve_existing_cover(self):
        saved = self.upload().json
        for data, status in ((b'', 400), (b'<svg/>', 400), (self.blue[:-10], 400),
                             (b'x' * (5242880 + 1), 413), (b'x' * (5242880 + 65537), 413)):
            result = self.upload(data)
            self.assertEqual(result.status_code, status, result.json)
        wide = BytesIO()
        Image.new('RGB', (8193, 1)).save(wide, 'PNG')
        self.assertEqual(self.upload(wide.getvalue()).status_code, 413)
        huge = BytesIO()
        Image.new('1', (4001, 4000)).save(huge, 'PNG')
        self.assertEqual(self.upload(huge.getvalue()).status_code, 413)
        self.assertEqual(self.admin.get(self.url).json['revision'], saved['revision'])
        self.assertEqual(self.admin.get(self.url + '/content').data, self.red)
        self.assertEqual(self.admin.get(self.url + '?unexpected=1').status_code, 400)
        self.assertEqual(self.admin.get(self.url + '/content?revision=a&revision=b').status_code, 400)
        self.assertEqual(self.admin.get(self.url + '/content?revision=invalid').status_code, 400)
        self.assertEqual(self.admin.delete(self.url, json={'revision': saved['revision']}).status_code, 400)

    def test_read_and_write_access_revocation_guests_csrf_and_retirement(self):
        saved = self.upload().json
        self.assertEqual(self.upload(client=self.member).status_code, 403)
        self.assertEqual(self.guest.get(self.url + '/content').status_code, 401)
        fixture.set_guest_policy('Fixture', allow_guest_edit=True, password='fixture-cover-secret')
        self.assertEqual(self.guest.post(fixture.guest_entry_url(), json={'password': 'fixture-cover-secret'}).status_code, 200)
        self.assertEqual(self.guest.get(self.url + '/content').data, self.red)
        self.assertEqual(self.upload(client=self.guest).status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(self.url + '/content').status_code, 403)
        fixture.set_guest_policy('Fixture', allow_guest_edit=False)
        self.assertEqual(self.guest.get(self.url + '/content').status_code, 401)
        for headers in ({'X-CSRF-Token': 'invalid'}, {'Origin': 'https://foreign.example'}):
            response = self.admin.delete(self.url, json={'revision': saved['revision'], 'operation_id': uuid4().hex}, headers=headers)
            self.assertEqual(response.status_code, 403)
        self.runtime.projects.retire(1, self.project, delete_folder=False)
        self.assertEqual(self.admin.get(self.url + '/content').status_code, 404)
        with self.runtime.project_covers.work() as work:
            self.assertIsNone(work.covers.get(self.project))

    def test_openapi_state_command_descriptor_and_routes(self):
        schema = json.loads((Path(__file__).parents[1] / 'schemas/project-covers.openapi.json').read_text(encoding='utf-8'))
        response = self.upload().json
        for name, value in (('State', self.admin.get(self.url).json), ('State', response), ('Cover', response['cover']),
                            ('Command', {'revision': response['revision'], 'operation_id': uuid4().hex})):
            Draft202012Validator(schema['components']['schemas'][name]).validate(value)
        confirmation = Draft202012Validator({'$ref': '#/components/schemas/Confirmation', 'components': schema['components']})
        confirmation.validate(response)
        self.assertFalse(confirmation.is_valid({key: value for key, value in response.items() if key != 'operation_id'}))
        for method in ('put', 'delete'):
            self.assertEqual(schema['paths']['/api/v1/projects/{project_id}/cover'][method]['responses']['200']['content']['application/json']['schema'],
                             {'$ref': '#/components/schemas/Confirmation'})
        for path, methods in schema['paths'].items():
            rule = path.replace('{project_id}', '<project_id>')
            actual = next(item for item in self.app.url_map.iter_rules() if item.rule == rule)
            self.assertTrue(set(methods) - {'parameters'} <= {method.lower() for method in actual.methods})

    def test_storage_rejects_incomplete_image_metadata_and_noncanonical_values(self):
        digest = sha256(self.red).hexdigest()
        invalid = [(1, None, 'image/png', digest), (1, self.red, None, digest),
                   (1, self.red, 'image/png', None), (1, None, None, digest),
                   (1, None, 'image/png', None), (1, self.red, None, None),
                   (1, b'', 'image/png', digest), (1, 'text is not image bytes', 'image/png', digest),
                   (1, self.red, 'image/svg+xml', digest), (1, self.red, 'image/png', 'g' * 64),
                   (0, self.red, 'image/png', digest), (1.5, self.red, 'image/png', digest)]
        with self.runtime.project_covers.work(write=True) as work:
            for index, values in enumerate(invalid):
                with self.subTest(case=index):
                    with self.assertRaises(sqlite3.IntegrityError):
                        work.covers.set(self.project, *values)
                    self.assertIsNone(work.covers.get(self.project))
            work.covers.set(self.project, 1, None, None, None)
            self.assertIsNone(work.covers.get(self.project)['mime'])
            work.covers.set(self.project, 2, self.red, 'image/png', digest)
            self.assertEqual(work.covers.get(self.project)['size'], len(self.red))
            work.commit()


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
