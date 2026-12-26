"""First-run authority, safe recovery and launcher behavior on synthetic data."""
from contextlib import closing
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scriptneko import create_app
from scriptneko.adapters.persistence.sqlite import connect
from tools.bootstrap_admin import bootstrap
from tools.reset_admin_password import reset
from werkzeug.security import check_password_hash

PASSWORD = 'synthetic-owner-passphrase'


class SetupHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.app = create_app(self.root, testing=True, environ={})
        self.runtime = self.app.extensions['scriptneko']
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.runtime.close)
        self.client = self.app.test_client()
        self.token = self.runtime.installation_setup.arm()

    def nonce(self, client=None):
        client = client or self.client
        result = client.get('/setup')
        self.assertEqual(result.status_code, 200)
        with client.session_transaction() as session:
            return session['csrf_token']

    def data(self, **changes):
        return dict(username='owner', password=PASSWORD, confirm_password=PASSWORD,
                    language='pl', color_preset='ocean', theme_mode='dark') | changes

    def post(self, data=None, *, token=None, csrf=None, **options):
        nonce = csrf or self.nonce()
        return self.client.post('/api/v1/setup', json=data or self.data(),
            headers={'X-ScriptNeko-Setup': self.token if token is None else token,
                     'X-CSRF-Token': nonce}, **options)

    def test_unarmed_or_missing_capability_cannot_bootstrap(self):
        self.nonce()
        result = self.client.get('/api/v1/setup')
        self.assertEqual(result.status_code, 403)
        self.assertEqual(self.post(token='wrong').status_code, 403)
        self.assertFalse(self.runtime.first_administrator.exists())

    def test_cross_site_lan_proxy_and_rebinding_are_denied(self):
        nonce = self.nonce()
        for options in [dict(environ_overrides={'REMOTE_ADDR': '192.0.2.44'}),
                        dict(base_url='http://attacker.invalid')]:
            with self.subTest(options=options):
                self.assertEqual(self.post(csrf=nonce, **options).status_code, 403)
        for name in ('X-Forwarded-For', 'X-Forwarded-Proto', 'Forwarded', 'CF-Connecting-IP'):
            result = self.client.get('/api/v1/setup', headers={'X-ScriptNeko-Setup': self.token, name:'127.0.0.1'})
            self.assertEqual(result.status_code, 403)
        result = self.client.post('/api/v1/setup', json=self.data(), headers={
            'X-ScriptNeko-Setup': self.token, 'X-CSRF-Token': nonce, 'Origin':'https://attacker.invalid'})
        self.assertEqual(result.status_code, 403)
        self.assertFalse(self.runtime.first_administrator.exists())

    def test_capability_and_csrf_before_json_body_and_password_hash(self):
        self.nonce()
        with patch.object(self.runtime.first_administrator, 'create', side_effect=AssertionError('Must not hash')):
            self.assertEqual(self.client.post('/api/v1/setup', data='not json', content_type='application/json',
                headers={'X-ScriptNeko-Setup': self.token}).status_code, 403)
            self.assertEqual(self.post(token='wrong').status_code, 403)
        self.assertFalse(self.runtime.first_administrator.exists())

    def test_success_creates_one_owner_saves_palette_and_signs_in(self):
        nonce = self.nonce()
        response = self.post(csrf=nonce)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.json['redirect'], '/')
        self.assertFalse(response.json['preferences_warning'])
        self.assertTrue(any(value.startswith('scriptneko_ui_language=pl;') for value in response.headers.getlist('Set-Cookie')))
        with self.client.session_transaction() as session:
            self.assertEqual(session['user_role'], 'admin')
            self.assertEqual(session['username'], 'owner')
        self.assertNotEqual(self.runtime.config.get('APPEARANCE_CUSTOMIZATION')['palettes']['dark'], {})
        self.assertIsNone(self.runtime.installation_setup.arm())
        self.assertEqual(self.client.get('/setup').status_code, 302)
        self.assertEqual(self.client.post('/api/v1/setup', json=self.data(),
            headers={'X-ScriptNeko-Setup': self.token, 'X-CSRF-Token': nonce}).status_code, 403)
        with connect(self.runtime.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 1)

    def test_expiry_wrong_preferences_and_confirmation_do_not_create_owner(self):
        with patch.object(self.runtime.installation_setup, 'clock', return_value=time.monotonic()+4000):
            self.assertEqual(self.post().status_code, 410)
        for data in [self.data(confirm_password='different'), self.data(language='not-installed'),
                     self.data(color_preset='hostile'), self.data(theme_mode='javascript:bad'), self.data(password='short', confirm_password='short')]:
            self.assertEqual(self.post(data).status_code, 400)
            self.assertFalse(self.runtime.first_administrator.exists())

    def test_preference_failure_keeps_created_account_and_never_reopens_setup(self):
        with patch.object(self.runtime.installation_setup, 'preferences', side_effect=OSError('synthetic write failure')):
            response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json['preferences_warning'])
        self.assertTrue(self.runtime.first_administrator.exists())
        self.assertIsNone(self.runtime.installation_setup.arm())

    def test_oversized_body_is_bounded_and_signin_failure_does_not_undo_owner(self):
        nonce=self.nonce()
        response=self.client.post('/api/v1/setup', data='x'*9000, content_type='application/json',
            headers={'X-ScriptNeko-Setup':self.token,'X-CSRF-Token':nonce})
        self.assertEqual(response.status_code,413)
        self.assertFalse(self.runtime.first_administrator.exists())
        with patch.object(self.runtime.sessions,'login',side_effect=OSError('synthetic session failure')):
            response=self.post(csrf=nonce)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['redirect'],'/login')
        self.assertTrue(self.runtime.first_administrator.exists())
        self.assertIsNone(self.runtime.installation_setup.arm())


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.uid = bootstrap('owner', PASSWORD, self.root)
        self.database = self.root/'translator.db'

    def test_reset_replaces_password_revokes_sessions_and_preserves_role(self):
        from scriptneko.adapters.persistence.sessions import SessionsWork
        with SessionsWork(self.database, write=True) as work:
            work.sessions.create('synthetic-token', self.uid, 'old-stamp', 'synthetic-login', time.time()+3600)
            work.commit()
        with connect(self.database) as connection:
            connection.execute('INSERT INTO mcp_oauth_grants (id,user_id,client_id,client_name,issuer,resource,epoch,stamp,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?)', ('synthetic-grant',self.uid,'client','Client','https://example.invalid','https://example.invalid/mcp','epoch','old-stamp',time.time(),time.time()+3600))
            connection.commit()
        self.assertEqual(reset('owner', 'a-new-synthetic-passphrase', self.root), self.uid)
        with connect(self.database) as connection:
            user = connection.execute('SELECT * FROM translator_users WHERE id=?', (self.uid,)).fetchone()
            self.assertEqual(user['role'], 'admin')
            self.assertTrue(check_password_hash(user['password_hash'], 'a-new-synthetic-passphrase'))
            self.assertEqual(connection.execute('SELECT revoked FROM browser_sessions').fetchone()[0], 1)
            self.assertEqual(connection.execute('SELECT revoked FROM mcp_oauth_grants').fetchone()[0], 1)

    def test_reset_fails_for_member_missing_directory_and_active_data_lease(self):
        from scriptneko.bootstrap.locking import DataDirectoryLock, DataDirectoryBusy
        from fixture_data import FixtureData
        FixtureData(self.database).user('member', PASSWORD, 'translator', self.uid)
        with self.assertRaisesRegex(ValueError, 'No administrator'):
            reset('member', 'a-new-synthetic-passphrase', self.root)
        with self.assertRaisesRegex(ValueError, 'No existing database'):
            reset('owner', PASSWORD, self.root/'not-existing')
        with DataDirectoryLock(self.root):
            with self.assertRaises(DataDirectoryBusy):
                reset('owner', 'a-new-synthetic-passphrase', self.root)

    def test_inactive_owner_requires_explicit_reactivation_and_weak_password_is_rejected(self):
        with connect(self.database) as connection:
            connection.execute('UPDATE translator_users SET is_active=0 WHERE id=?', (self.uid,))
            connection.commit()
        with self.assertRaisesRegex(ValueError, 'inactive'):
            reset('owner', 'a-new-synthetic-passphrase', self.root)
        self.assertEqual(reset('owner', 'a-new-synthetic-passphrase', self.root, reactivate=True), self.uid)
        with self.assertRaises(ValueError):
            reset('owner', 'short', self.root)

    def test_unrelated_database_is_not_initialized_or_changed(self):
        import sqlite3
        wrong = self.root / 'other';wrong.mkdir()
        database=wrong/'translator.db'
        with closing(sqlite3.connect(database)) as connection:
            connection.execute('CREATE TABLE unrelated(value TEXT)')
        before=database.read_bytes()
        with self.assertRaisesRegex(ValueError,'Not a ScriptNeko'):
            reset('owner', PASSWORD, wrong)
        self.assertEqual(database.read_bytes(), before)
        self.assertFalse((wrong/'config.json').exists())


class BrowserLaunchTests(unittest.TestCase):
    def runtime(self):
        return SimpleNamespace(settings=SimpleNamespace(host='127.0.0.1', port=20134),
            closing=threading.Event(), threads=[], error_logger=Mock())

    def test_opens_only_after_healthy_listener_and_not_after_shutdown(self):
        from scriptneko.bootstrap.browser_start import open_when_ready
        runtime = self.runtime(); opener = Mock(); observed=[]
        def probe(origin):
            observed.append(origin)
            return len(observed)==2
        thread=open_when_ready(runtime, 'http://127.0.0.1:20134/setup#token=synthetic', probe=probe, opener=opener)
        thread.join(2)
        opener.assert_called_once_with('http://127.0.0.1:20134/setup#token=synthetic', new=2)
        runtime=self.runtime();runtime.closing.set();opener=Mock()
        open_when_ready(runtime,'http://127.0.0.1:20134/',probe=lambda origin:True,opener=opener).join(2)
        opener.assert_not_called()

    def test_failed_readiness_never_opens_browser(self):
        from scriptneko.bootstrap.browser_start import open_when_ready
        runtime=self.runtime();opener=Mock()
        open_when_ready(runtime,'http://127.0.0.1:20134/',probe=lambda origin:False,opener=opener,timeout=.01).join(2)
        opener.assert_not_called()

    def test_browser_discovery_cannot_hold_restart_or_launch_after_close(self):
        from scriptneko.bootstrap.browser_start import open_when_ready
        runtime = self.runtime()
        discovering, release = threading.Event(), threading.Event()

        def delayed_lookup():
            discovering.set()
            release.wait(5)

        with patch('webbrowser.get', side_effect=delayed_lookup), patch('webbrowser.open') as browser:
            worker = open_when_ready(runtime, 'http://127.0.0.1:20134/', probe=lambda _: True)
            try:
                self.assertTrue(discovering.wait(2))
                runtime.closing.set()
                for thread in runtime.threads:
                    thread.join(0.2)
                    self.assertFalse(thread.is_alive(), 'Browser discovery blocked runtime shutdown')
            finally:
                release.set()
                worker.join(2)
            self.assertFalse(worker.is_alive())
            browser.assert_not_called()
            runtime.error_logger.error.assert_not_called()

    def test_browser_respects_deadline_after_probe_and_after_discovery(self):
        from scriptneko.bootstrap.browser_start import open_when_ready
        for slow_step in ('probe', 'discovery'):
            runtime = self.runtime()
            now = [0]
            def finish(step):
                if step == slow_step:
                    now[0] = 31
                return True
            with self.subTest(step=slow_step), \
                    patch('scriptneko.bootstrap.browser_start.time', monotonic=lambda: now[0]), \
                    patch('webbrowser.get', side_effect=lambda: finish('discovery')) as discover, \
                    patch('webbrowser.open') as browser:
                open_when_ready(runtime, 'http://127.0.0.1:20134/', probe=lambda _: finish('probe')).join(2)
                self.assertEqual(discover.call_count, int(slow_step == 'discovery'))
                browser.assert_not_called()

    def test_normal_browser_launch_keeps_system_fallbacks(self):
        from scriptneko.bootstrap.browser_start import open_when_ready
        runtime = self.runtime()
        url = 'http://127.0.0.1:20134/'
        with patch('webbrowser.get') as discover, patch('webbrowser.open') as browser:
            open_when_ready(runtime, url, probe=lambda _: True).join(2)
            discover.assert_called_once_with()
            browser.assert_called_once_with(url, new=2)
            discover.return_value.open.assert_not_called()
            runtime.error_logger.error.assert_not_called()

    def test_cli_headless_and_team_suppress_browser(self):
        from scriptneko.bootstrap.cli import main
        runtime=self.runtime();runtime.close=Mock();runtime.start=Mock()
        runtime.resume_workers_after=Mock();runtime.cancel_worker_startup=Mock()
        runtime.process_control=Mock();runtime.installation_setup=Mock();runtime.installation_setup.arm.return_value=None
        app=SimpleNamespace(extensions={'scriptneko':runtime},config={},logger=Mock())
        for args in (['--no-browser'],['--profile','team']):
            with patch('scriptneko.bootstrap.cli.create_app',return_value=app), \
                 patch('scriptneko.bootstrap.server.make_server',return_value=Mock()), \
                 patch('scriptneko.bootstrap.server.close_server'), \
                 patch('scriptneko.adapters.process_control.SourceRestartScheduler') as restart, \
                 patch('scriptneko.bootstrap.browser_start.open_when_ready') as opener:
                restart.return_value.wait.return_value=None
                main(args+['--data-dir', str(Path(tempfile.gettempdir())/'scriptneko-cli-browser-fixture')])
                opener.assert_not_called()
