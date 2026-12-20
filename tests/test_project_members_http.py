"""Membership migration acceptance on isolated local/team databases."""
import sqlite3
import json
from pathlib import Path
from jsonschema import Draft202012Validator, ValidationError
import test_plugin_app as fixture


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.url = fixture.project_member_url(self.admin, 'Fixture', 2)
        self.project = self.url.split('/members/')[0]

    def test_idempotent_membership_revokes_access_and_preserves_explicit_roles(self):
        self.assertEqual(self.admin.put(self.url + '/roles', json={'roles':['editor']}).status_code, 200)
        for _ in range(2):
            response = self.admin.put(self.url)
            self.assertEqual((response.status_code, response.data), (204, b''))
        self.assertEqual(self.member.get(self.project).status_code, 200)
        self.assertEqual(len(self.admin.get(self.project + '/members').json['items']), 1)
        for _ in range(2):
            self.assertEqual(self.admin.delete(self.url).status_code, 204)
        self.assertEqual(self.admin.get(self.project + '/members').json['items'], [])
        self.assertEqual(self.member.get(self.project).status_code, 404)
        self.assertEqual(self.member.get('/editor/Fixture/').status_code, 403)
        self.assertEqual(self.admin.get(self.url + '/roles').json['roles'], ['editor'])
        self.assertEqual(self.admin.put(self.url).status_code, 204)
        self.assertEqual(self.member.get(self.project).status_code, 200)
        self.assertEqual(self.admin.get(self.url + '/roles').json['roles'], ['editor'])

    def test_admin_guest_csrf_and_removed_routes(self):
        for client, status in [(self.member,403), (self.app.test_client(),401)]:
            self.assertEqual(client.get(self.project + '/members').status_code, status)
            self.assertEqual(client.put(self.url).status_code, status)
            self.assertEqual(client.delete(self.url).status_code, status)
        self.assertEqual(self.admin.put(self.url, headers={'X-CSRF-Token':'wrong'}).status_code,403)
        self.assertEqual(self.admin.delete(self.url, headers={'Origin':'https://untrusted.invalid'}).status_code,403)
        self.assertEqual(self.admin.get(self.project + '/members').json['items'], [])
        routes = {r.rule for r in self.app.url_map.iter_rules()}
        for suffix in ['', '/grant', '/revoke']:
            self.assertNotIn('/admin/access/<folder>' + suffix, routes)
            response = self.admin.get('/admin/access/Fixture') if not suffix else self.admin.post('/admin/access/Fixture' + suffix, json={'user_id':2})
            self.assertEqual(response.status_code,404)

    def test_inactive_user_can_be_revoked_but_not_granted_and_admin_access_is_implicit(self):
        self.assertEqual(self.admin.put(self.url).status_code,204)
        fixture.data().active(2, False)
        self.assertEqual(self.admin.put(self.url).status_code,404)
        self.assertEqual(self.admin.get(self.project + '/members').json['items'][0]['id'],2)
        self.assertEqual(self.admin.delete(self.url).status_code,204)
        self.assertEqual(self.admin.delete(self.project + '/members/1').status_code,204)
        self.assertEqual(self.admin.get(self.project).status_code,200)
        fixture.data().active(1, False)
        self.assertEqual(self.admin.put(self.url).status_code,401)

    def test_member_activity_is_the_current_account_state_and_a_required_boolean(self):
        self.assertEqual(self.admin.put(self.url).status_code, 204)
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/projects.openapi.json').read_text(encoding='utf-8'))
        validator = Draft202012Validator({'$ref': '#/components/schemas/Members', 'components': document['components']})
        for active in (True, False, True):
            fixture.data().active(2, active)
            response = self.admin.get(self.project + '/members')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json['items']), 1)
            member = response.json['items'][0]
            self.assertEqual(member['id'], 2)
            self.assertIs(member['is_active'], active)
            validator.validate(response.json)
        member = response.json['items'][0]
        without_status = {key: value for key, value in member.items() if key != 'is_active'}
        for invalid in (without_status, member | {'is_active': 1}, member | {'is_active': 'active'}, member | {'is_active': None}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValidationError):
                    validator.validate({'items': [invalid]})

    def test_missing_targets_and_retired_project(self):
        for method in [self.admin.put, self.admin.delete]:
            self.assertEqual(method(self.project + '/members/9999').status_code,404)
            self.assertEqual(method(self.project + '/members/0').status_code,400)
            self.assertEqual(method('/api/v1/projects/missing/members/2').status_code,404)
        fixture.application.projects.retire(1,self.project.rsplit('/',1)[1],delete_folder=False)
        self.assertEqual(self.admin.get(self.project + '/members').status_code,404)
        self.assertEqual(self.admin.put(self.url).status_code,404)
        self.assertEqual(self.admin.delete(self.url).status_code,404)

    def test_failed_grant_and_revoke_preserve_membership(self):
        with fixture.data().connection() as conn:
            conn.execute("CREATE TRIGGER fail_grant BEFORE INSERT ON translator_project_access BEGIN SELECT RAISE(ABORT, 'synthetic grant failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.admin.put(self.url)
        self.assertEqual(self.admin.get(self.project + '/members').json['items'],[])
        with fixture.data().connection() as conn:
            conn.execute('DROP TRIGGER fail_grant')
        self.assertEqual(self.admin.put(self.url).status_code,204)
        with fixture.data().connection() as conn:
            conn.execute("CREATE TRIGGER fail_revoke BEFORE DELETE ON translator_project_access BEGIN SELECT RAISE(ABORT, 'synthetic revoke failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.admin.delete(self.url)
        self.assertEqual(self.member.get(self.project).status_code,200)
        self.assertEqual(self.admin.get(self.project + '/members').json['items'][0]['id'],2)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
