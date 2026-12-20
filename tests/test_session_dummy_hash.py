"""Startup saves dummy derivation; real and missing logins keep verification work."""
from functools import partial
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from werkzeug.security import check_password_hash, generate_password_hash

from scriptneko import create_app
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.sessions import SessionsWork
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.session_dummy import DUMMY_PASSWORD_HASH
from scriptneko.services.accounts import AccountError
from scriptneko.services.sessions import Sessions


class DummyHashPolicyTests(unittest.TestCase):
    def test_encoded_dummy_is_valid_for_its_public_noncredential(self):
        self.assertTrue(check_password_hash(DUMMY_PASSWORD_HASH, 'not-a-user-credential'))
        self.assertFalse(check_password_hash(DUMMY_PASSWORD_HASH, 'different-public-string'))

    def test_dummy_method_and_cost_match_current_dependency_default(self):
        # Inspect the real default hashing dispatch without paying a derivation.
        # A default method or scrypt-cost change must fail this policy guard.
        with patch('werkzeug.security.hashlib.scrypt', return_value=bytes(64)) as scrypt, \
                patch('werkzeug.security.hashlib.pbkdf2_hmac', return_value=bytes(32)):
            current = generate_password_hash('synthetic-default-policy-probe')
        self.assertEqual(current.split('$')[0], DUMMY_PASSWORD_HASH.split('$')[0])
        scrypt.assert_called_once()
        self.assertEqual({key: scrypt.call_args.kwargs[key] for key in ('n', 'r', 'p')},
                         dict(n=32768, r=8, p=1))
        self.assertEqual(len(DUMMY_PASSWORD_HASH.split('$')[1]), 16)
        self.assertEqual(len(bytes.fromhex(DUMMY_PASSWORD_HASH.split('$')[2])), 64)

    def test_factory_does_not_derive_a_password_during_composition(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plugins = root / 'empty-plugins'
            plugins.mkdir()
            with patch('werkzeug.security.generate_password_hash',
                       side_effect=AssertionError('Unexpected boot-time credential derivation')) as generate:
                app = create_app(root / 'data', testing=True, plugin_root=plugins, defer_workers=True)
                try:
                    runtime = app.extensions['scriptneko']
                    self.assertEqual(runtime.sessions.dummy_hash, DUMMY_PASSWORD_HASH)
                    self.assertIs(runtime.accounts.hash_password, generate)
                    self.assertIs(runtime.self_account.hash_password, generate)
                    self.assertEqual(app.test_client().get('/login').status_code, 200)
                    generate.assert_not_called()
                finally:
                    app.extensions['scriptneko'].close()


class DummyHashLoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real_hash = generate_password_hash('synthetic-real-account-password')

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'translator.db'
        migrate(self.database)
        with connect(self.database) as connection:
            connection.execute('''INSERT INTO translator_users(id,username,password_hash,role)
                VALUES (1,'synthetic-member',?,'translator')''', (self.real_hash,))
        self.verify = Mock(wraps=check_password_hash)
        self.service = Sessions(partial(SessionsWork, self.database), self.verify,
                                lambda user: 'synthetic-stamp', lambda tokens, peer: True,
                                DUMMY_PASSWORD_HASH)

    def login(self, username, password):
        return self.service.login(dict(username=username, password=password, challenges={}),
                                  'synthetic-form-nonce', 'synthetic-peer')

    def assert_no_sessions(self):
        with connect(self.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM browser_sessions').fetchone()[0], 0)

    def test_missing_account_cannot_authenticate_with_matching_dummy_password(self):
        with self.assertRaises(AccountError) as error:
            self.login('missing-member', 'not-a-user-credential')
        self.assertEqual(error.exception.code, 'unauthenticated')
        self.verify.assert_called_once_with(DUMMY_PASSWORD_HASH, 'not-a-user-credential')
        self.assert_no_sessions()

    def test_missing_account_still_verifies_wrong_password_once(self):
        with self.assertRaises(AccountError) as error:
            self.login('missing-member', 'incorrect-password')
        self.assertEqual(error.exception.code, 'unauthenticated')
        self.verify.assert_called_once_with(DUMMY_PASSWORD_HASH, 'incorrect-password')
        self.assert_no_sessions()

    def test_real_account_verifies_its_own_hash_and_creates_revocable_session(self):
        credentials = self.login('synthetic-member', 'synthetic-real-account-password')
        self.verify.assert_called_once_with(self.real_hash, 'synthetic-real-account-password')
        self.assertEqual(self.service.current(credentials)['id'], 1)
        self.service.logout(credentials['auth_session'])
        self.assertIsNone(self.service.current(credentials))

    def test_real_account_wrong_password_cannot_create_session(self):
        with self.assertRaises(AccountError) as error:
            self.login('synthetic-member', 'not-a-user-credential')
        self.assertEqual(error.exception.code, 'unauthenticated')
        self.verify.assert_called_once_with(self.real_hash, 'not-a-user-credential')
        self.assert_no_sessions()
