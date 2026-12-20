"""Installation bootstrap and secret migration use a separate synthetic database."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from config import Config
from fixture_data import FixtureData, context_snapshot, insert_entry
from tools.bootstrap_admin import bootstrap
from scriptneko.adapters.persistence.self_account import CredentialsUnitOfWork


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.file = self.root / 'config.json'
        self.database = self.root / 'translator.db'
        self.data = FixtureData(self.database)

    def test_first_admin_and_repeat_cannot_overwrite_password(self):
        self.file.write_text(json.dumps({'ADMIN_PASSWORD': 'legacy-value'}))
        uid = bootstrap('owner', 'synthetic-password-123', self.root)
        with CredentialsUnitOfWork(self.database) as work:
            original = work.credentials.get(uid)['password_hash']
        self.assertEqual(self.data.verify_password('owner', 'synthetic-password-123')['role'], 'admin')
        self.assertNotIn('ADMIN_PASSWORD', json.loads(self.file.read_text()))
        with self.assertRaises(ValueError):
            bootstrap('owner', 'replacement-password', self.root)
        with CredentialsUnitOfWork(self.database) as work:
            self.assertEqual(work.credentials.get(uid)['password_hash'], original)

    def test_secret_is_persistent_unique_and_legacy_default_rotates(self):
        first = Config(self.file).get('SECRET_KEY')
        self.assertGreaterEqual(len(first), 48)
        self.assertEqual(Config(self.file).get('SECRET_KEY'), first)
        self.file.write_text(json.dumps({'SECRET_KEY': 'change_this_secret_key'}))
        second = Config(self.file).get('SECRET_KEY')
        self.assertNotEqual(second, first)
        self.assertNotEqual(second, 'change_this_secret_key')

    def test_corrupt_configuration_is_not_replaced_with_defaults(self):
        self.file.write_text('{broken')
        with self.assertRaises(RuntimeError):
            Config(self.file)
        self.assertEqual(self.file.read_text(), '{broken')

    def test_configuration_keeps_its_explicit_location_after_working_directory_changes(self):
        from contextlib import chdir
        first = self.root / 'first'
        second = self.root / 'second'
        first.mkdir()
        second.mkdir()
        with chdir(first):
            settings = Config('config.json')
        with chdir(second):
            self.assertTrue(settings.update({'MAX_RETRIES': 7}))
        self.assertEqual(Config(first / 'config.json').get('MAX_RETRIES'), 7)
        self.assertFalse((second / 'config.json').exists())

    def test_missing_configuration_path_never_reads_an_implicit_installation(self):
        with patch.object(Config, 'load', side_effect=AssertionError('Implicit configuration read')):
            with self.assertRaises(TypeError):
                Config()
            for path in (None, ''):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    Config(path)

    def test_configuration_replacement_does_not_write_through_a_symlink(self):
        target = self.root / 'linked-source.json'
        target.write_text(json.dumps({'SECRET_KEY': 'fixture-only-secret', 'MAX_RETRIES': 2}))
        before = target.read_bytes()
        try:
            self.file.symlink_to(target)
        except OSError:
            self.skipTest('OS does not permit creating symlinks')
        settings = Config(self.file)
        self.assertTrue(settings.update({'MAX_RETRIES': 5}))
        self.assertFalse(self.file.is_symlink())
        self.assertEqual(Config(self.file).get('MAX_RETRIES'), 5)
        self.assertEqual(target.read_bytes(), before)

    def test_notification_history_respects_current_membership(self):
        admin = bootstrap('owner', 'synthetic-password-123', self.root)
        member = self.data.user('member', 'synthetic-password-456', 'translator', admin)
        from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
        with ProjectsUnitOfWork(self.database, write=True) as work:
            project = work.projects.create({'folder':'P','name':'P','templates':['fixture']})
            work.commit()
        self.data.grant(member, 'P', admin)
        from functools import partial
        from scriptneko.services.notifications import Notifications
        from scriptneko.adapters.persistence.notifications import NotificationsWork
        from scriptneko.adapters.notification_tokens import NotificationTokens
        project_id, document_id = self.data.document('P','a.json')
        self.assertEqual(project_id,project.id)
        with self.data.connection() as conn:
            entry_id = insert_entry(conn,'P','a.json',unit_id='unit',source_text='synthetic source').lastrowid
            conn.execute('''INSERT INTO translator_editor_notifications
                (user_id,project_id,document_id,entry_id,target_kind,context_snapshot,from_user_id,from_username,message)
                VALUES (?,?,?,?, 'entry', ?,?,'owner','synthetic')''',
                (member,project_id,document_id,entry_id,context_snapshot(conn,project_id,document_id,entry_id,notification=True),admin))
        notifications = Notifications(partial(NotificationsWork, self.database), NotificationTokens(lambda:'fixture-secret'))
        self.assertEqual(len(notifications.read(member)['notifications']), 1)
        self.assertEqual(notifications.read(member)['unread'], 1)
        self.data.revoke(member, 'P')
        self.assertEqual(notifications.read(member)['notifications'], [])
        self.assertEqual(notifications.read(member)['unread'], 0)


    def test_inactive_administrator_still_blocks_bootstrap(self):
        uid = bootstrap('owner', 'synthetic-password-123', self.root)
        self.data.active(uid, False)
        with self.assertRaisesRegex(ValueError, 'administrator already exists'):
            bootstrap('another', 'synthetic-password-456', self.root)
        self.assertEqual(len(self.data.users()), 1)

    def test_storage_lease_blocks_tool_and_is_released_on_failure(self):
        from scriptneko.bootstrap.locking import DataDirectoryLock, DataDirectoryBusy
        with DataDirectoryLock(self.root):
            with self.assertRaises(DataDirectoryBusy):
                bootstrap('owner', 'synthetic-password-123', self.root)
        with self.assertRaises(ValueError):
            bootstrap('owner', 'short', self.root)
        self.assertEqual(self.data.users(), [])
        self.assertEqual(bootstrap('owner', 'synthetic-password-123', self.root), 1)

    def test_legacy_secret_clear_failure_does_not_create_account(self):
        self.file.write_text(json.dumps({'ADMIN_PASSWORD': 'fixture-obsolete'}))
        with patch.object(Config, 'save', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'configuration upgrade'):
                bootstrap('owner', 'synthetic-password-123', self.root)
        self.assertFalse(self.database.exists())
        bootstrap('owner', 'synthetic-password-123', self.root)
        self.assertNotIn('ADMIN_PASSWORD', Config(self.file).get_all())

    def test_if_needed_checks_existing_account_before_prompting(self):
        from tools.bootstrap_admin import main
        bootstrap('owner', 'synthetic-password-123', self.root)
        with patch('sys.argv', ['bootstrap_admin', '--data-dir', str(self.root), '--if-needed']), patch('getpass.getpass') as prompt:
            main()
            prompt.assert_not_called()

    def test_concurrent_first_administrators_have_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        from functools import partial
        from threading import Barrier
        from werkzeug.security import generate_password_hash
        from scriptneko.adapters.persistence.accounts import AccountsUnitOfWork
        from scriptneko.adapters.persistence.migrations import migrate
        from scriptneko.services.first_administrator import FirstAdministrator
        from scriptneko.services.accounts import AccountError
        migrate(self.database)
        ready = Barrier(2)
        def encode(password):
            result = generate_password_hash(password)
            ready.wait(timeout=10)
            return result
        accounts = FirstAdministrator(partial(AccountsUnitOfWork, self.database), encode)
        def create(name):
            try:
                return accounts.create(name, 'synthetic-password-123')
            except AccountError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(create, ['first', 'second']))
        self.assertEqual(results.count('conflict'), 1)
        self.assertEqual(sum(type(result) is int for result in results), 1)
        self.assertTrue(accounts.exists())
        self.assertEqual(len(self.data.users()), 1)

    def test_standalone_tool_does_not_load_web_or_plugins(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        code = """
import sys
from tools.bootstrap_admin import bootstrap
def forbid(event, args):
    if event == 'import' and args[0].split('.')[0] in {'flask', 'plugin_manager', 'editor_bp'}:
        raise AssertionError('Bootstrap loaded application components')
sys.addaudithook(forbid)
bootstrap('offline-owner', 'synthetic-password-123', sys.argv[1])
"""
        result = subprocess.run([sys.executable, '-B', '-c', code, str(self.root)],
                                cwd=root, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.data.users()[0]['username'], 'offline-owner')

    def test_explicit_seed_storage_isolated_and_transactions_close(self):
        import sqlite3
        from scriptneko.adapters.persistence.migrations import migrate
        from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
        first = bootstrap('owner', 'synthetic-password-123', self.root)
        other = self.root / 'other.db'
        migrate(other)
        separate = FixtureData(other)
        self.assertEqual(separate.users(), [])
        member = self.data.user('member', 'synthetic-password-456', 'translator', first)
        with ProjectsUnitOfWork(self.database, write=True) as work:
            work.projects.create({'folder': 'P', 'name': 'Project', 'templates': []})
            work.commit()
        self.data.grant(member, 'P', first)
        self.data.assign_roles(member, 'P', ['editor', 'editor'])
        self.data.seed_global_roles(member, ['translator'])
        self.assertEqual(self.data.project_roles(member, 'P'), ['editor'])
        self.assertEqual(self.data.global_roles(member), ['translator'])
        self.data.account_role(member, 'admin')
        self.assertEqual(self.data.verify_password('member', 'synthetic-password-456')['role'], 'admin')
        self.data.active(member, False)
        self.assertIsNone(self.data.verify_password('member', 'synthetic-password-456'))
        with self.assertRaisesRegex(RuntimeError, 'rollback'):
            with self.data.connection() as conn:
                conn.execute('DELETE FROM translator_users WHERE id=?', (member,))
                raise RuntimeError('rollback')
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute('SELECT 1')
        self.assertEqual(len(self.data.users()), 2)
        self.assertEqual(separate.users(), [])
