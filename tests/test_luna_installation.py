"""Disposable Luna folders only; native dialogs and Luna are never executed."""
import json
import os
from pathlib import Path
import tempfile
from threading import Event, Thread
import unittest
from unittest.mock import Mock, patch

from itsdangerous import SignatureExpired
from jsonschema import Draft202012Validator
from scriptneko.adapters.luna_installation import LunaInstallation
from scriptneko.services.edits import EditError
from test_local_game_launcher import pe_bytes
import test_plugin_app as fixture

PROJECT = 'a' * 32


class Picker:
    def __init__(self, folder):
        self.folder, self.initial = folder, []
        self.context = object()
        self.after_pick = lambda: None

    def capture_context(self):
        return self.context

    def __call__(self, *, initial_directory, context):
        if context is not self.context:
            raise AssertionError('Captured browser context was lost')
        self.initial.append(initial_directory)
        self.after_pick()
        return self.folder

    def cancel(self):
        pass


class Credentials:
    def __init__(self):
        self.tokens, self.revoked, self.expired = [], set(), set()

    def issue(self, actor, project, scope):
        token = 'private-token-' + str(len(self.tokens))
        self.tokens.append(token)
        return token

    def validate(self, token, project, scope):
        return None if token in self.revoked | self.expired else {'id': 1}

    def serializer(self):
        def loads(token, max_age):
            if token in self.expired:
                raise SignatureExpired('expired')
        return type('Signer', (), {'loads': staticmethod(loads)})()


class LunaInstallationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.tmp)
        self.folder = self.root / 'Luna'
        self.folder.mkdir()
        (self.folder / 'userconfig').mkdir()
        (self.folder / 'LunaTranslator.exe').write_bytes(pe_bytes())
        self.plugin = self.folder / 'userconfig/selfbuild.py'
        self.picker, self.credentials = Picker(self.folder), Credentials()
        self.authorized = True
        self.source = Mock(side_effect=lambda base, project, token: f'TOKEN = {token!r}\nPROJECT = {project!r}\n')
        self.service = self.make()

    def authorize(self, actor, project):
        if not self.authorized:
            raise EditError('forbidden', 'Synthetic access revoked')

    def make(self):
        return LunaInstallation(self.root / 'private', self.credentials, self.source,
                                lambda: 'http://127.0.0.1:20134', authorize=self.authorize,
                                picker=self.picker, supported=True)

    def test_install_reuse_restart_and_status_without_exposing_credential(self):
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'not_installed')
        installed = self.service.select(1, PROJECT)
        self.assertTrue(installed['installed_now'])
        self.assertEqual(installed['executable_path'], str(self.folder / 'LunaTranslator.exe'))
        before = self.plugin.read_bytes(), self.plugin.stat().st_mtime_ns
        repeated = self.make().select(1, PROJECT)
        self.assertTrue(repeated['installed'])
        self.assertFalse(repeated['installed_now'])
        self.assertEqual((self.plugin.read_bytes(), self.plugin.stat().st_mtime_ns), before)
        self.assertEqual(self.source.call_count, 1)
        self.assertEqual(self.credentials.tokens, ['private-token-0'])
        self.assertNotIn('private-token', json.dumps(installed))
        self.assertEqual(self.picker.initial, [None, self.folder])

    def test_foreign_other_actor_and_other_project_are_never_overwritten(self):
        self.plugin.write_text('USER_PLUGIN = True', encoding='utf-8')
        with self.assertRaises(EditError) as failure:
            self.service.select(1, PROJECT)
        self.assertEqual(failure.exception.code, 'conflict')
        self.assertEqual(self.plugin.read_text(), 'USER_PLUGIN = True')
        self.plugin.unlink()
        self.service.select(1, PROJECT)
        before = self.plugin.read_bytes()
        for actor, project in ((2, PROJECT), (1, 'b' * 32)):
            with self.assertRaises(EditError):
                self.service.select(actor, project)
            self.assertEqual(self.plugin.read_bytes(), before)

    def test_missing_changed_deleted_and_replaced_folder_are_detected(self):
        self.service.select(1, PROJECT)
        self.plugin.write_text('USER_EDIT = True')
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'changed')
        with self.assertRaises(EditError):
            self.service.select(1, PROJECT)
        self.assertEqual(self.plugin.read_text(), 'USER_EDIT = True')
        self.plugin.unlink()
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'missing')
        self.assertTrue(self.service.select(1, PROJECT)['installed_now'])
        other = self.root / 'RenamedLuna'
        self.folder.rename(other)
        self.folder.mkdir()
        (self.folder / 'userconfig').mkdir()
        (self.folder / 'LunaTranslator.exe').write_bytes(pe_bytes())
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'changed')

    def test_revoked_and_expired_managed_client_can_be_refreshed(self):
        self.service.select(1, PROJECT)
        self.credentials.revoked.add('private-token-0')
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'revoked')
        self.assertTrue(self.service.select(1, PROJECT)['installed_now'])
        self.assertIn('private-token-1', self.plugin.read_text())
        self.credentials.expired.add('private-token-1')
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'expired')
        self.assertTrue(self.service.select(1, PROJECT)['installed_now'])
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'installed')

    def test_missing_config_or_luna_executable_never_creates_plugin(self):
        (self.folder / 'userconfig').rmdir()
        with self.assertRaisesRegex(EditError, 'userconfig'):
            self.service.select(1, PROJECT)
        (self.folder / 'userconfig').mkdir()
        (self.folder / 'LunaTranslator.exe').unlink()
        with self.assertRaisesRegex(EditError, 'LunaTranslator.exe'):
            self.service.select(1, PROJECT)
        self.assertFalse(self.plugin.exists())
        self.source.assert_not_called()

    def test_cancel_preserves_receipt_and_rechecks_authorization_after_picker(self):
        self.picker.folder = None
        cancelled = self.service.select(1, PROJECT)
        self.assertTrue(cancelled['cancelled'])
        self.source.assert_not_called()
        self.picker.folder = self.folder
        self.picker.after_pick = lambda: setattr(self, 'authorized', False)
        with self.assertRaises(EditError) as failure:
            self.service.select(1, PROJECT)
        self.assertEqual(failure.exception.code, 'forbidden')
        self.assertFalse(self.plugin.exists())

    def test_concurrent_select_does_not_open_second_picker_or_write_twice(self):
        entered, release = Event(), Event()
        self.picker.after_pick = lambda: (entered.set(), release.wait(10))
        results, errors = [], []
        def select():
            try:
                results.append(self.service.select(1, PROJECT))
            except Exception as error:
                errors.append((str(error), getattr(error, 'native_code', None)))
        thread = Thread(target=select)
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            with self.assertRaises(EditError) as failure:
                self.service.select(1, PROJECT)
            self.assertEqual(failure.exception.code, 'conflict')
        finally:
            release.set(); thread.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 1)
        self.assertEqual(len(self.picker.initial), 1)
        self.assertEqual(self.source.call_count, 1)

    def test_linked_selfbuild_and_hardlink_never_write_outside_target(self):
        external = self.root / 'external.py'
        external.write_text('EXTERNAL = True')
        try:
            self.plugin.symlink_to(external)
        except OSError:
            # Windows may not grant symlink creation, hardlink check remains.
            pass
        else:
            with self.assertRaises(EditError):
                self.service.select(1, PROJECT)
            self.plugin.unlink()
        os.link(external, self.plugin)
        with self.assertRaises(EditError):
            self.service.select(1, PROJECT)
        self.assertEqual(external.read_text(), 'EXTERNAL = True')

    def test_failed_stage_leaves_no_partial_plugin_and_retry_is_safe(self):
        with patch('scriptneko.adapters.luna_installation.os.fsync', side_effect=OSError('synthetic disk full')):
            with self.assertRaises(EditError):
                self.service.select(1, PROJECT)
        self.assertFalse(self.plugin.exists())
        self.assertEqual(list(self.plugin.parent.glob('.scriptneko-luna-*.tmp')), [])
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'missing')
        self.assertTrue(self.service.select(1, PROJECT)['installed_now'])

    def test_foreign_destination_raced_during_publication_is_not_replaced(self):
        rename = self.service._rename_new
        def race(stream, stage, destination):
            destination.write_text('FOREIGN = True')
            rename(stream, stage, destination)
        with patch.object(self.service, '_rename_new', side_effect=race):
            with self.assertRaises(EditError):
                self.service.select(1, PROJECT)
        self.assertEqual(self.plugin.read_text(), 'FOREIGN = True')
        self.assertEqual(list(self.plugin.parent.glob('.scriptneko-luna-*.tmp')), [])
        with self.assertRaises(EditError):
            self.service.select(1, PROJECT)
        self.assertEqual(self.plugin.read_text(), 'FOREIGN = True')

    def test_interrupted_response_after_publication_recovers_from_db_intent(self):
        publish = self.service._publish_new
        def interrupt(folder, data):
            publish(folder, data)
            raise SystemExit('synthetic interrupted request after publication')
        with patch.object(self.service, '_publish_new', side_effect=interrupt):
            with self.assertRaises(SystemExit):
                self.service.select(1, PROJECT)
        self.assertEqual(self.make().status(1, PROJECT)['state'], 'installed')
        self.assertFalse(self.make().select(1, PROJECT)['installed_now'])
        self.assertEqual(self.source.call_count, 1)

    def test_unicode_astral_luna_folder_name_installs(self):
        unicode_folder = self.root / 'Luna-\U0001f319'
        self.folder.rename(unicode_folder)
        self.picker.folder = unicode_folder
        self.assertTrue(self.service.select(1, PROJECT)['installed'])
        self.assertTrue((unicode_folder / 'userconfig/selfbuild.py').exists())
        self.assertEqual(self.service.status(1, PROJECT)['state'], 'installed')

    def test_interrupted_switch_to_another_folder_keeps_published_receipt(self):
        self.service.select(1, PROJECT)
        other = self.root / 'OtherLuna'
        other.mkdir(); (other / 'userconfig').mkdir()
        (other / 'LunaTranslator.exe').write_bytes(pe_bytes())
        self.picker.folder = other
        publish = self.service._publish_new
        def interrupt(folder, data):
            publish(folder, data)
            raise SystemExit('synthetic response lost after switching folder')
        with patch.object(self.service, '_publish_new', side_effect=interrupt):
            with self.assertRaises(SystemExit):
                self.service.select(1, PROJECT)
        status = self.make().status(1, PROJECT)
        self.assertTrue(status['installed'])
        self.assertEqual(status['folder_name'], 'OtherLuna')
        self.assertFalse(self.make().select(1, PROJECT)['installed_now'])

    def test_refresh_and_rollback_failure_is_not_claimed_installed(self):
        self.service.select(1, PROJECT)
        self.credentials.revoked.add('private-token-0')
        with patch('scriptneko.adapters.luna_installation.os.fsync', side_effect=OSError('synthetic device failure')):
            with self.assertRaises(EditError):
                self.service.select(1, PROJECT)
        record = self.service._record(1, PROJECT)
        self.assertTrue(record['uncertain'])
        self.assertEqual(record['token'], 'private-token-1')
        self.assertFalse(self.make().status(1, PROJECT)['installed'])


class LunaInstallationHTTPTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.url = fixture.device_connection_url(resource='luna-installation')

    @unittest.skipUnless(os.name == 'nt', 'Windows rename ABI regression')
    def test_native_publication_after_full_startup_has_exact_destination_and_no_replace(self):
        # Exercises the real ABI after application initialization, where a
        # dynamically sized FILE_RENAME_INFO intermittently renamed elsewhere.
        for index in range(20):
            folder = self.runtime.paths.root / ('native-publish-' + str(index) + '-🌙')
            folder.mkdir()
            service = self.runtime.luna_installation
            content = ('owned client ' + str(index)).encode()
            service._publish_new(folder, content)
            target = folder / 'selfbuild.py'
            self.assertEqual(target.read_bytes(), content)
            self.assertEqual([path.name for path in folder.iterdir()], ['selfbuild.py'])
            with self.assertRaises(EditError):
                service._publish_new(folder, b'never replace')
            self.assertEqual(target.read_bytes(), content)

    @unittest.skipUnless(os.name == 'nt', 'Local Luna setup requires Windows')
    def test_native_picker_receipt_is_private_no_store_and_valid_generated_source(self):
        folder = self.runtime.paths.root / 'test-luna'
        folder.mkdir(); (folder / 'userconfig').mkdir()
        (folder / 'LunaTranslator.exe').write_bytes(pe_bytes())
        self.runtime.luna_installation.picker = Picker(folder)
        response = self.client.post(self.url, json={})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertTrue(response.json['installed'])
        spec = json.loads((Path(__file__).resolve().parents[1] / 'schemas/device-connections.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/LunaSelection','components':spec['components']}).validate(response.json)
        status = self.client.get(self.url)
        Draft202012Validator({'$ref':'#/components/schemas/LunaInstallation','components':spec['components']}).validate(status.json)
        source = (folder / 'userconfig/selfbuild.py').read_text(encoding='utf-8')
        namespace = {}; exec(compile(source, 'selfbuild.py', 'exec'), namespace)
        self.assertEqual(namespace['_CLIENT'].project_id, fixture.project_id())
        token = namespace['_CLIENT'].token
        self.assertEqual(self.runtime.device_credentials.validate(token, fixture.project_id(), 'hook')['id'], 1)
        self.assertNotIn(token, response.text)
        self.client.delete(fixture.device_connection_url())
        self.assertEqual(self.client.get(self.url).json['state'], 'revoked')

    @unittest.skipIf(os.name == 'nt', 'Non-Windows native setup boundary')
    def test_non_windows_native_setup_is_explicitly_unavailable_without_opening_picker(self):
        picker = Mock()
        self.runtime.luna_installation.picker = picker
        response = self.client.post(self.url, json={})
        self.assertEqual(response.status_code, 503, response.json)
        self.assertEqual(response.json['code'], 'unavailable')
        picker.assert_not_called()

    def test_session_csrf_loopback_membership_and_empty_command_boundary(self):
        picker = Mock()
        self.runtime.luna_installation.picker = picker
        guest = self.runtime.app.test_client()
        self.assertEqual(guest.get(self.url).status_code, 401)
        for body in ({'path':'C:\\arbitrary'}, {'actor':2}, {'folder':'Luna'}):
            self.assertEqual(self.client.post(self.url, json=body).status_code, 400)
        for method in ('GET', 'POST'):
            for headers in ({'Origin':'https://evil.invalid'}, {'X-Forwarded-For':'127.0.0.1'}, {'Host':'external.invalid'}):
                response = self.client.open(self.url, method=method, json={} if method == 'POST' else None, headers=headers)
                self.assertIn(response.status_code, (401, 403), (method, headers, response.json))
            self.assertEqual(self.client.open(self.url,method=method,environ_overrides={'REMOTE_ADDR':'192.0.2.1'}).status_code,403)
            self.assertEqual(self.client.open(self.url+'?path=x',method=method,json={}).status_code,400)
        self.assertEqual(self.client.post(self.url,json={},headers={'X-CSRF-Token':''}).status_code,403)
        member = self.runtime.app.test_client(); fixture.authenticate(member, admin=False)
        self.assertEqual(member.get(self.url).status_code,403)
        self.runtime.app.config['SCRIPTNEKO_PROFILE'] = 'team'
        self.assertEqual(self.client.get(self.url).status_code,403)
        picker.assert_not_called(); picker.capture_context.assert_not_called()


if __name__ == '__main__':
    unittest.main()
