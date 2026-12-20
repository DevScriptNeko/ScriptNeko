"""Fixture seed reuse preserves real default password hashing and verification."""
import unittest

from werkzeug.security import check_password_hash
import fixture_data


class FixtureCredentialTests(unittest.TestCase):
    def tearDown(self):
        fixture_data._seed_password_hash.cache_clear()

    def test_static_seed_credentials_use_real_default_scrypt_and_verify(self):
        fixture_data._seed_password_hash.cache_clear()
        for password in ('fixture-only-password', 'fixture-only-member-password'):
            with self.subTest(password=password):
                encoded = fixture_data._password_hash(password)
                self.assertTrue(encoded.startswith('scrypt:'), encoded.split('$')[0])
                self.assertTrue(check_password_hash(encoded, password))
                self.assertFalse(check_password_hash(encoded, password + '-wrong'))
                self.assertEqual(fixture_data._password_hash(password), encoded)

    def test_other_fixture_credentials_keep_independent_salted_hashes(self):
        password = 'separate-synthetic-test-credential'
        first, second = fixture_data._password_hash(password), fixture_data._password_hash(password)
        self.assertNotEqual(first, second)
        self.assertTrue(check_password_hash(first, password))
        self.assertTrue(check_password_hash(second, password))


if __name__ == '__main__':
    unittest.main()
