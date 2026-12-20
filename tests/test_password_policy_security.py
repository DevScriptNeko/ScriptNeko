"""One new-password policy, with real HTTP and existing-credential regressions."""

from unittest.mock import MagicMock, patch
import json
import unittest
from werkzeug.security import check_password_hash, generate_password_hash
import test_plugin_app as fixture
from scriptneko.services.accounts import AccountError
from scriptneko.services.first_administrator import FirstAdministrator
from scriptneko.services.password_policy import validate_new_password


class NewPasswordPolicyTests(unittest.TestCase):
    def test_published_schemas_enforce_new_minimum_and_explicit_guest_clear(self):
        from jsonschema import Draft202012Validator

        contracts = (
            ('accounts', 'CreateUser', 'password'),
            ('accounts', 'Password', 'password'),
            ('self-account', 'PasswordChange', 'new_password'),
        )
        for file_name, schema_name, field in contracts:
            document = json.loads((fixture.ROOT / 'schemas' / (file_name + '.openapi.json')).read_text(encoding='utf-8'))
            # Validate the password property independently of command fields:
            # it is also the contract consumed by API documentation/clients.
            schema = document['components']['schemas'][schema_name]['properties'][field]
            validator = Draft202012Validator(schema)
            self.assertFalse(validator.is_valid('a' * 14))
            self.assertTrue(validator.is_valid('a' * 15))
            self.assertTrue(validator.is_valid('\U0001f431' * 15))
            self.assertFalse(validator.is_valid('a' * 1025))
        document = json.loads((fixture.ROOT / 'schemas/guest-access.openapi.json').read_text(encoding='utf-8'))
        validator = Draft202012Validator(document['components']['schemas']['UpdatePolicy']['properties']['password'])
        for value, valid in (('', True), (' ' * 14, False), ('a' * 15, True), ('a' * 1025, False)):
            self.assertEqual(validator.is_valid(value), valid)

    def test_exact_unicode_length_and_no_composition_or_trimming(self):
        for value in ('a' * 15, ' ' * 15, 'a' * 1024, '\U0001f431' * 15):
            validate_new_password(value)
        for value in (None, [], 15, '', 'a' * 14, '\U0001f431' * 14, 'a' * 1025,
                      '\ud800' * 15):
            with self.subTest(kind=type(value).__name__), self.assertRaises(ValueError):
                validate_new_password(value)

    def test_bootstrap_uses_same_policy_before_hashing(self):
        repository = MagicMock()
        repository.has_admin.return_value = False
        repository.create.return_value = 42
        work = MagicMock()
        work.__enter__.return_value = work
        work.accounts = repository
        hashing = MagicMock(return_value='synthetic-hash')
        bootstrap = FirstAdministrator(lambda **kwargs: work, hashing)
        for password in ('a' * 14, '\ud800' * 15):
            with self.assertRaises(AccountError):
                bootstrap.create('owner', password)
        with self.assertRaises(AccountError):
            bootstrap.create('bad\ud800name', 'a' * 15)
        hashing.assert_not_called()
        self.assertEqual(bootstrap.create('owner', ' aaaaaaaaaaaaa '), 42)
        hashing.assert_called_once_with(' aaaaaaaaaaaaa ')


class PasswordHttpScenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)

    def guest_body(self, password):
        value = self.admin.get(fixture.guest_access_url('Fixture')).json
        return {key: value[key] for key in (
            'revision', 'allow_guest_edit', 'download_allow_user', 'download_allow_guest',
        )} | {'password': password}

    def test_all_new_password_endpoints_reject_fourteen_before_hash_or_write(self):
        before = fixture.credential_user(2)['password_hash']
        with patch.object(self.runtime.accounts, 'hash_password') as account_hash, \
             patch.object(self.runtime.self_account, 'hash_password') as self_hash, \
             patch.object(self.runtime.guest_access, 'hash_password') as guest_hash:
            actions = (
                lambda: self.admin.post('/api/v1/users', json={
                    'username': 'rejected-account', 'password': 'a' * 14,
                }),
                lambda: self.admin.put('/api/v1/users/2/password', json={'password': 'a' * 14}),
                lambda: self.member.post('/api/v1/account/password', json={
                    'current_password': 'fixture-only-member-password', 'new_password': 'a' * 14,
                }),
                lambda: self.admin.patch(fixture.guest_access_url('Fixture'), json=self.guest_body('a' * 14)),
            )
            for action in actions:
                response = action()
                self.assertEqual(response.status_code, 400, response.json)
                self.assertIn('15', response.json['error'])
            account_hash.assert_not_called()
            self_hash.assert_not_called()
            guest_hash.assert_not_called()
        self.assertEqual(fixture.credential_user(2)['password_hash'], before)
        self.assertEqual(self.admin.get('/api/v1/users').json['total'], 2)
        self.assertFalse(self.admin.get(fixture.guest_access_url('Fixture')).json['has_password'])

    def test_minimum_plain_lowercase_password_works_for_all_creation_paths(self):
        password = 'a' * 15
        self.assertEqual(self.admin.post('/api/v1/users', json={
            'username': 'accepted-account', 'password': password,
        }).status_code, 201)
        self.assertEqual(self.admin.put('/api/v1/users/2/password',
                                        json={'password': password}).status_code, 200)
        self.assertTrue(check_password_hash(fixture.credential_user(2)['password_hash'], password))
        fixture.authenticate(self.member, admin=False)
        self.assertEqual(self.member.post('/api/v1/account/password', json={
            'current_password': password, 'new_password': 'b' * 15,
        }).status_code, 200)
        self.assertEqual(self.admin.patch(fixture.guest_access_url('Fixture'),
                                          json=self.guest_body(password)).status_code, 200)
        guest = self.app.test_client()
        self.assertEqual(guest.post(fixture.guest_entry_url(),
                                   json={'password': password}).status_code, 200)

    def test_existing_short_hashes_still_authenticate_without_rewriting_them(self):
        fixture.data().user('historical-member', 'short', 'translator')
        client = self.app.test_client()
        client.get('/login')
        self.assertEqual(client.post('/api/v1/session/login', json={
            'username': 'historical-member', 'password': 'short', 'challenges': {},
        }).status_code, 200)
        encoded = generate_password_hash('short')
        fixture.data().patch_project_metadata('Fixture', {
            'allow_guest_edit': True, 'guest_password_hash': encoded,
        })
        guest = self.app.test_client()
        self.assertEqual(guest.post(fixture.guest_entry_url(),
                                   json={'password': 'short'}).status_code, 200)
        self.assertEqual(self.runtime.project_catalog.get(fixture.project_id())['guest_password_hash'], encoded)

    def test_guest_password_spaces_are_kept_and_only_empty_text_clears(self):
        password = '  first password  '
        self.assertEqual(self.admin.patch(fixture.guest_access_url('Fixture'),
                                          json=self.guest_body(password)).status_code, 200)
        guest = self.app.test_client()
        self.assertEqual(guest.post(fixture.guest_entry_url(),
                                   json={'password': password}).status_code, 200)
        self.assertEqual(guest.post(fixture.guest_entry_url(),
                                   json={'password': password.strip()}).status_code, 401)
        self.assertEqual(self.admin.patch(fixture.guest_access_url('Fixture'),
                                          json=self.guest_body(' ' * 14)).status_code, 400)
        result = self.admin.patch(fixture.guest_access_url('Fixture'), json=self.guest_body(''))
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json['has_password'])


class LocalPasswordHttpTests(PasswordHttpScenarios, fixture.AppTestCase):
    profile = 'local'


class TeamPasswordHttpTests(PasswordHttpScenarios, fixture.AppTestCase):
    profile = 'team'
