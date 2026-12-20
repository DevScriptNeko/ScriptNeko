"""Canonical character portrait HTTP/ACL contracts in disposable local/team apps."""
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

from jsonschema import Draft202012Validator
from werkzeug.datastructures import MultiDict
import test_plugin_app as fixture
from fixture_data import FixtureData
from scriptneko.adapters.persistence.project_enrichment import EnrichmentWork
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.speakers import speaker_id
from test_collaboration_http import PNG


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin, self.member = self.app.test_client(), self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, 'Fixture', 1)
        self.pid = fixture.project_id()
        self.base = '/api/v1/projects/' + self.pid
        self.names = ['Alice', "Bob's", 'Bob_s', '日本語', 'A.B', 'CON', 'alice', '../../outside', 'a/b\\c', 'é', 'e\u0301', '']
        self.runtime.editing.import_units(Actor(1), *FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'),
            [dict(unit_id=str(index), source_text='Hello', speaker=name, order=index) for index, name in enumerate(self.names)])
        self.characters = [dict(id=uuid4().hex, name=name, gender='N', desc='', aliases=[], speakers=[name], external_refs=[]) for name in self.names]
        config = self.admin.get(self.base + '/configuration').json
        result = self.admin.patch(self.base + '/configuration', json=dict(revision=config['revision'], characters=self.characters))
        self.assertEqual(result.status_code, 200, result.json)
        self.ids = {row['name']: row['id'] for row in self.characters}

    def url(self, name):
        return self.base + '/characters/' + self.ids[name] + '/portrait'

    def upload(self, name, data=PNG, client=None, revision=None, operation=None):
        client = client or self.admin
        if revision is None:
            response = self.admin.get(self.url(name))
            revision = response.json.get('revision', '0' * 64)
        result = client.put(self.url(name), data=dict(revision=revision, operation_id=operation or uuid4().hex,
            file=(BytesIO(data), 'ignored.exe')))
        result.request.environ['wsgi.input'].close()
        return result

    def test_exact_source_names_share_only_explicit_character_mapping_and_no_old_routes(self):
        for index, name in enumerate(self.names):
            self.assertEqual(self.upload(name, PNG + bytes([index])).status_code, 200)
            content = self.member.get(self.url(name) + '/content')
            self.assertEqual(content.data, PNG + bytes([index]))
            self.assertEqual(content.headers['Cache-Control'], 'no-store')
            self.assertEqual(content.headers['X-Content-Type-Options'], 'nosniff')
        speakers = self.member.get(self.base + '/speakers').json
        self.assertEqual({row['speaker']: row['character_id'] for row in speakers['speakers']}, self.ids)
        self.assertTrue(all(row['has_avatar'] and row['portrait'] for row in speakers['speakers']))
        for method in ('GET', 'PUT'):
            self.assertEqual(self.admin.open(self.base + '/speakers/' + speaker_id('Alice') + '/avatar', method=method).status_code, 404)

    def test_access_member_guest_revocation_password_rotation_and_retirement(self):
        self.assertEqual(self.upload('Alice').status_code, 200)
        self.assertEqual(self.upload('Alice', client=self.member).status_code, 403)
        guest = self.app.test_client()
        fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True, password='first-fixture-password')
        self.assertEqual(guest.get(self.url('Alice') + '/content').status_code, 401)
        self.assertEqual(guest.post(fixture.guest_entry_url(), json=dict(password='first-fixture-password')).status_code, 200)
        self.assertEqual(guest.get(self.url('Alice') + '/content').data, PNG)
        fixture.patch_guest_policy(self.admin, 'Fixture', password='second-fixture-password')
        self.assertEqual(guest.get(self.url('Alice') + '/content').status_code, 401)
        fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=False)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.member.get(self.url('Alice') + '/content').status_code, 403)
        with fixture.data().connection() as connection:
            connection.execute('UPDATE projects SET metadata=NULL WHERE id=?', (self.pid,))
        self.assertEqual(self.admin.get(self.url('Alice') + '/content').status_code, 404)

    def test_contract_schema_multipart_csrf_query_and_missing_character(self):
        metadata = self.admin.get(self.url('Alice')).json
        revision = metadata['revision']
        for data in [dict(file=(BytesIO(PNG), 'a.png')),
                     MultiDict([('revision', revision), ('operation_id', uuid4().hex), ('file', (BytesIO(PNG), 'a.png')), ('file', (BytesIO(PNG), 'b.png'))])]:
            self.assertEqual(self.admin.put(self.url('Alice'), data=data).status_code, 400)
        self.assertEqual(self.admin.put(self.url('Alice'), data=dict(revision=revision, operation_id=uuid4().hex, file=(BytesIO(PNG), 'a.png')),
            headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        self.assertEqual(self.admin.get(self.url('Alice') + '?unexpected=1').status_code, 400)
        self.assertEqual(self.admin.get(self.url('Alice') + '/content?revision=a&revision=b').status_code, 400)
        self.assertEqual(self.admin.get(self.base + '/characters/not-an-id/portrait').status_code, 400)
        self.assertEqual(self.admin.get(self.base + '/characters/' + '0' * 32 + '/portrait').status_code, 404)
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/character-portraits.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema['components']['schemas']['PortraitState']).validate(metadata)
        self.assertEqual(self.upload('Alice').status_code, 200)
        Draft202012Validator(schema['components']['schemas']['PortraitState']).validate(self.admin.get(self.url('Alice')).json)
        speakers = json.loads((Path(__file__).resolve().parents[1] / 'schemas/speakers.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator(speakers['components']['schemas']['SpeakerList']).validate(self.member.get(self.base + '/speakers').json)

    def test_decode_limits_failed_transaction_and_conditional_upload_preserve_image(self):
        original = self.upload('Alice').json
        for data, status in [(b'bad image', 400), (PNG[:-10], 400), (b'x' * (5 * 1024 * 1024 + 1), 413)]:
            self.assertEqual(self.upload('Alice', data).status_code, status)
        with patch.object(EnrichmentWork, 'commit', side_effect=__import__('sqlite3').OperationalError('private path')):
            response = self.upload('Alice', PNG + b'changed')
            self.assertEqual(response.status_code, 503)
            self.assertNotIn('private path', response.get_data(as_text=True))
        self.assertEqual(self.member.get(self.url('Alice') + '/content').data, PNG)
        self.upload('Alice', PNG + b'next')
        self.assertEqual(self.upload('Alice', revision=original['revision']).status_code, 409)

    def test_portrait_thumbnail_prepared_and_historical_original_lazily_regenerated(self):
        output = BytesIO()
        Image.new('RGBA', (800, 1200), (255, 80, 40, 100)).save(output, 'PNG')
        original = output.getvalue()
        saved = self.upload('Alice', original).json
        url = self.url('Alice') + '/thumbnail'
        with patch.object(self.runtime.image_derivatives, '_render', side_effect=AssertionError('Upload must prepare thumbnail')):
            thumbnail = self.member.get(url + '?revision=' + saved['revision'])
        self.assertEqual(thumbnail.status_code, 200)
        with Image.open(BytesIO(thumbnail.data)) as image:
            self.assertEqual(image.size, (171, 256))
            self.assertEqual(image.mode, 'RGBA')
        self.assertEqual(thumbnail.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.member.get(self.url('Alice') + '/content').data, original)
        # Safe backfill: discard only the expendable cache, never project data.
        with self.runtime.image_derivatives._cache() as connection:
            connection.execute('DELETE FROM derivatives')
        self.assertEqual(self.member.get(url).data, thumbnail.data)
        self.upload('Alice', PNG)
        self.assertEqual(self.member.get(url + '?revision=' + saved['revision']).status_code, 409)
        self.assertEqual(self.member.get(url + '?revision=invalid').status_code, 400)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.member.get(url).status_code, 403)

    def test_character_ownership_outlives_source_spelling_and_unmapped_reads_have_no_side_effect(self):
        self.assertEqual(self.upload('Alice').status_code, 200)
        config = self.admin.get(self.base + '/configuration').json
        config['characters'][0]['speakers'].append("Bob's")
        config['characters'][1]['speakers'] = []
        self.assertEqual(self.admin.patch(self.base + '/configuration', json=dict(revision=config['revision'], characters=config['characters'])).status_code, 200)
        speakers = self.member.get(self.base + '/speakers').json['speakers']
        self.assertEqual(next(row for row in speakers if row['speaker'] == "Bob's")['character_id'], self.ids['Alice'])
        self.assertEqual(self.member.get(self.url('Alice') + '/content').data, PNG)
        config = self.admin.get(self.base + '/configuration').json
        self.admin.patch(self.base + '/configuration', json=dict(revision=config['revision'], characters=[]))
        self.assertTrue(all(row['character_id'] is None and not row['has_avatar'] for row in self.member.get(self.base + '/speakers').json['speakers']))
        self.assertEqual(self.admin.get(self.base + '/characters').json['characters'], [])


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
