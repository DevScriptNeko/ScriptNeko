"""Account hashing owns no connection; publication rechecks current authority."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import Event
import tempfile
import unittest
from werkzeug.security import generate_password_hash, check_password_hash

from scriptneko.adapters.persistence.accounts import AccountsUnitOfWork
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.accounts import AccountsService, AccountError


class AccountHashBoundaryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'translator.db'
        migrate(self.database)
        with connect(self.database) as connection:
            connection.executescript("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'Owner','original','admin'),(2,'Member','original','translator');")
        self.work = partial(AccountsUnitOfWork, self.database)

    def test_create_and_reset_hash_after_every_connection_is_closed(self):
        opened = set()

        class TrackedWork(AccountsUnitOfWork):
            def __enter__(self):
                super().__enter__()
                opened.add(self)
                return self
            def __exit__(self, *args):
                try:
                    return super().__exit__(*args)
                finally:
                    opened.remove(self)

        def hash_password(password):
            self.assertEqual(opened, set())
            return generate_password_hash(password)

        service = AccountsService(partial(TrackedWork, self.database), hash_password)
        created = service.create(1, 'New account', 'synthetic-password')
        service.password(1, 2, 'replacement-password')
        self.assertEqual(opened, set())
        with connect(self.database) as connection:
            for identity, password in [(created['id'], 'synthetic-password'), (2, 'replacement-password')]:
                row = connection.execute('SELECT password_hash FROM translator_users WHERE id=?', (identity,)).fetchone()
                self.assertTrue(check_password_hash(row['password_hash'], password))

    def test_actor_change_during_hash_prevents_create_or_password_publication(self):
        for operation in ('create', 'password'):
            for change, code in [("role='translator'", 'forbidden'), ('is_active=0', 'unauthenticated')]:
                with self.subTest(operation=operation, change=change):
                    with connect(self.database) as connection:
                        connection.execute("UPDATE translator_users SET role='admin',is_active=1 WHERE id=1")
                    entered, release = Event(), Event()

                    def hash_password(password):
                        entered.set()
                        if not release.wait(10):
                            raise AssertionError('Hash boundary timed out')
                        return generate_password_hash(password)

                    service = AccountsService(self.work, hash_password)
                    action = (lambda: service.create(1, 'Rejected account', 'synthetic-password')) if operation == 'create' else (
                        lambda: service.password(1, 2, 'rejected-password'))
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        pending = pool.submit(action)
                        try:
                            self.assertTrue(entered.wait(10))
                            with connect(self.database) as connection:
                                connection.execute('UPDATE translator_users SET ' + change + ' WHERE id=1')
                        finally:
                            release.set()
                        with self.assertRaises(AccountError) as error:
                            pending.result(timeout=10)
                        self.assertEqual(error.exception.code, code)
                    with connect(self.database) as connection:
                        self.assertEqual(connection.execute("SELECT COUNT(*) FROM translator_users WHERE username='Rejected account'").fetchone()[0], 0)
                        self.assertEqual(connection.execute('SELECT password_hash FROM translator_users WHERE id=2').fetchone()[0], 'original')

    def test_target_is_rechecked_after_hash_and_reset_does_not_reactivate(self):
        def deactivate(password):
            with connect(self.database) as connection:
                connection.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
            return generate_password_hash(password)

        service = AccountsService(self.work, deactivate)
        service.password(1, 2, 'disabled-new-password')
        with connect(self.database) as connection:
            target = connection.execute('SELECT * FROM translator_users WHERE id=2').fetchone()
            self.assertEqual(target['is_active'], 0)
            self.assertTrue(check_password_hash(target['password_hash'], 'disabled-new-password'))

        def remove(password):
            with connect(self.database) as connection:
                connection.execute('DELETE FROM translator_users WHERE id=2')
            return generate_password_hash(password)

        with self.assertRaises(AccountError) as error:
            AccountsService(self.work, remove).password(1, 2, 'removed-new-password')
        self.assertEqual(error.exception.code, 'not_found')
