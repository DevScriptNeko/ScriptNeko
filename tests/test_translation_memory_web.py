"""Canonical TM suggestions: current ACL, locale isolation and transport contracts."""
from fixture_data import fixture_project_id
import json
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from memory_fixture import seed_memory
from scriptneko.adapters.persistence.translation_memory import MemoryRepository
from scriptneko.services.edits import Actor, EditError


class TranslationMemoryScenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = (self.app.test_client() for _ in range(3))
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.assertEqual(self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2)).status_code, 204)
        self.project_id = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))['id']
        self.other_id = self.runtime.projects.create(1, {'folder': 'Other', 'name': 'Other'})['id']
        self.urls = [f'/api/v1/projects/{self.project_id}/{prefix}translation-memory/suggestions' for prefix in ('', 'review/')]

    def test_full_source_round_trip_contract_and_no_read_side_effects(self):
        source = 'A long sentence with distinct ending. ' * 10 + 'OPEN'
        seed_memory('Fixture', source, 'Otwarte')
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/frontend.openapi.json').read_text(encoding='utf-8'))
        for url in self.urls:
            for _ in range(2):
                response = self.member.post(url, json={'source': source})
                self.assertEqual(response.status_code, 200, response.json)
                Draft202012Validator({'$ref': '#/components/schemas/TMResponse', 'components': schema['components']}).validate(response.json)
                self.assertEqual(response.json['suggestions'][0], dict(source_text=source, target_text='Otwarte', usage_count=1, similarity=1.0, match_type='exact'))
                self.assertEqual((response.json['source_locale'], response.json['target_locale']), ('en', 'pl'))
                self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_cross_project_and_revoked_members_do_not_use_cached_authority(self):
        seed_memory('Fixture', 'Hello', 'Hej')
        for url in self.urls:
            self.assertEqual(self.member.post(url, json={'source': 'HELLO'}).status_code, 200)
            self.assertEqual(self.member.post(url.replace(self.project_id, self.other_id), json={'source': 'Hello'}).status_code, 403)
        self.admin.delete(fixture.project_member_url(self.admin, 'Fixture', 2))
        for url in self.urls:
            self.assertEqual(self.member.post(url, json={'source': 'HELLO'}).status_code, 403)
        with self.assertRaises(EditError):
            self.runtime.translation_memory.suggest(Actor(2), self.project_id, {'source': 'HELLO'})

    def test_folder_equal_to_other_project_id_cannot_redirect_memory_or_locales(self):
        collision = self.runtime.projects.create(1, {'folder': self.project_id, 'name': 'Collision',
                                                    'source_locale': 'ja', 'target_locale': 'de'})
        seed_memory('Fixture', 'Hello', 'Original project')
        seed_memory(self.project_id, 'Hello', 'Collision project')
        for url in self.urls:
            original = self.admin.post(url, json={'source': 'HELLO'})
            self.assertEqual(original.status_code, 200, original.json)
            self.assertEqual((original.json['project_id'], original.json['source_locale'],
                              original.json['target_locale'], original.json['suggestions'][0]['target_text']),
                             (self.project_id, 'en', 'pl', 'Original project'))
            other = self.admin.post(url.replace(self.project_id, collision['id']), json={'source': 'HELLO'})
            self.assertEqual(other.status_code, 200, other.json)
            self.assertEqual((other.json['project_id'], other.json['source_locale'],
                              other.json['target_locale'], other.json['suggestions'][0]['target_text']),
                             (collision['id'], 'ja', 'de', 'Collision project'))
            self.assertEqual(self.member.post(url.replace(self.project_id, collision['id']),
                                              json={'source': 'HELLO'}).status_code, 403)
            self.assertEqual(self.admin.post(url.replace(self.project_id, 'Fixture'),
                                             json={'source': 'Hello'}).status_code, 404)

    def test_location_change_keeps_cached_memory_and_retirement_denies_it(self):
        seed_memory('Fixture', 'Hello', 'Retained memory')
        for url in self.urls:
            self.assertEqual(self.member.post(url, json={'source': 'HELLO'}).status_code, 200)
        with fixture.data().connection() as conn:
            row = conn.execute('SELECT metadata FROM projects WHERE id=?', (self.project_id,)).fetchone()
            metadata = json.loads(row[0]) | {'folder': 'Moved'}
            conn.execute('UPDATE projects SET folder=?,storage_key=storage_key(?),metadata=? WHERE id=?',
                         ('Moved', 'Moved', json.dumps(metadata), self.project_id))
        with patch.object(MemoryRepository, 'rows', side_effect=AssertionError('unchanged cache')):
            for url in self.urls:
                response = self.member.post(url, json={'source': 'HELLO'})
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json['suggestions'][0]['target_text'], 'Retained memory')
        with self.runtime.project_work(write=True) as work:
            work.projects.retire(work.projects.get(self.project_id))
            work.commit()
        for url in self.urls:
            self.assertEqual(self.admin.post(url, json={'source': 'HELLO'}).status_code, 404)
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT target_text FROM translator_translation_memory WHERE project_id=?',
                                          (self.project_id,)).fetchone()[0], 'Retained memory')

    def test_guest_policy_password_rotation_and_review_requires_membership(self):
        seed_memory('Fixture', 'Hello', 'Hej')
        for url in self.urls:
            self.assertEqual(self.guest.post(url, json={'source': 'HELLO'}).status_code, 401)
        fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True, password='fixture-password')
        self.assertEqual(self.guest.post(self.urls[0], json={'source': 'Hello'}).status_code, 401)
        self.assertEqual(self.guest.post(fixture.guest_entry_url(), json={'password': 'fixture-password'}).status_code, 200)
        self.assertEqual(self.guest.post(self.urls[0], json={'source': 'HELLO'}).json['suggestions'][0]['target_text'], 'Hej')
        self.assertEqual(self.guest.post(self.urls[1], json={'source': 'HELLO'}).status_code, 401)
        fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True, password='rotated-password')
        self.assertEqual(self.guest.post(self.urls[0], json={'source': 'HELLO'}).status_code, 401)

    def test_malformed_bounds_csrf_query_and_removed_routes(self):
        invalid = [[], {}, {'source': 1}, {'source': []}, {'source': None}, {'source': '\ud800'},
                   {'source': 'x' * 10001}, {'source': 'Hello', 'folder': 'Other'},
                   *({'source': 'Hello', 'limit': n} for n in (0, 21, True, 1.5, '5', None))]
        for url in self.urls:
            for body in invalid:
                self.assertEqual(self.admin.post(url, json=body).status_code, 400, repr(body)[:120])
            self.assertEqual(self.admin.post(url+'?source=Hello', json={'source': 'Hello'}).status_code, 400)
            self.assertEqual(self.admin.post(url, data='{', content_type='application/json').status_code, 400)
            self.assertEqual(self.admin.post(url, json={'source': 'Hello'}, headers={'X-CSRF-Token': ''}).status_code, 403)
            self.assertEqual(self.admin.get(url).status_code, 405)
            self.assertEqual(self.admin.post(url, json={'source': '  '}).json['suggestions'], [])
        for url in ('/tm/Fixture/save', '/tm/Fixture/suggest', '/editor/Fixture/api/tm'):
            self.assertEqual(self.admin.post(url, json={'source': 'Hello', 'target': 'Hej'}).status_code, 404)
        self.assertEqual(self.admin.get('/editor/Fixture/api/tm?q=Hello').status_code, 404)

    def test_database_failure_is_not_success_or_internal_details(self):
        with patch.object(MemoryRepository, 'context', side_effect=sqlite3.OperationalError('internal detail')):
            for url in self.urls:
                response = self.admin.post(url, json={'source': 'Hello'})
                self.assertEqual(response.status_code, 503)
                self.assertFalse(response.json['success'])
                self.assertNotIn('internal detail', response.get_data(as_text=True))

    def test_inactive_account_and_native_bearer_cannot_read(self):
        token = self.runtime.device_credentials.issue(2, fixture.project_id('Fixture'), 'hook')
        for url in self.urls:
            self.assertEqual(self.guest.post(url, json={'source': 'Hello'}, headers={'Authorization': 'Bearer '+token}).status_code, 401)
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        for url in self.urls:
            self.assertIn(self.member.post(url, json={'source': 'Hello'}).status_code, (401, 403))


class LocalTranslationMemoryTests(TranslationMemoryScenarios, fixture.AppTestCase):
    profile = 'local'

    def setUp(self):
        # These concrete tests cover live ACLs and memory isolation, not cookie
        # age. The original verifier observed a future-signed cookie in WSL;
        # leave service, session, password-rotation and revocation clocks real.
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        TranslationMemoryScenarios.setUp(self)


class TeamTranslationMemoryTests(TranslationMemoryScenarios, fixture.AppTestCase):
    profile = 'team'

    def setUp(self):
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        TranslationMemoryScenarios.setUp(self)
