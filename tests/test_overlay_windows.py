"""Local window ownership, strict commands, and OS boundary failures."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import Mock, patch
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.adapters.overlay_windows import LocalOverlayWindows
from scriptneko.services.edits import Actor, EditError


class FakeWindows:
    def __init__(self):
        self.found = True
        self.live = True
        self.calls = []

    def bind(self, title, key):
        self.calls.append(('bind', title, key))
        return key if self.found else None

    def alive(self, binding):
        return self.live

    def apply(self, binding, body):
        self.calls.append(('apply', binding, body))

    def restore(self, binding):
        self.calls.append(('restore', binding))


class OverlayHTTPTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin = self.app.test_client(); fixture.authenticate(self.admin)
        self.client = self.app.test_client(); fixture.authenticate(self.client, admin=False)
        self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2))
        self.project = fixture.project_id()
        self.url = f'/api/v1/projects/{self.project}/local-overlay-windows'
        self.native = FakeWindows()
        self.registry = self.runtime.local_overlay_windows
        self.registry.native = self.native

    def register(self, client=None, **kwargs):
        return (client or self.client).post(self.url, json={}, **kwargs)

    def command(self, key, body=None, client=None, **kwargs):
        return (client or self.client).post(self.url+'/'+key, json=body or {'action':'style','opacity':75,'frameless':True}, **kwargs)

    def test_real_sessions_register_apply_move_close_and_old_route_removed(self):
        result = self.register()
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.headers['Cache-Control'], 'no-store')
        key = result.json['window_id']
        self.assertEqual(result.json['title'], f'ScriptNeko Overlay [{key}]')
        self.assertEqual(self.command(key).status_code, 200)
        self.assertEqual(self.command(key, {'action':'move','x':-1920,'y':32767}).json['x'], -1920)
        self.assertEqual(self.command(key, {'action':'close'}).status_code, 200)
        self.assertEqual(self.command(key, {'action':'close'}).status_code, 200)
        self.assertEqual(self.command(key).status_code, 404)
        self.assertEqual(len([c for c in self.native.calls if c[0]=='bind']), 1)
        self.assertEqual(self.client.post('/editor/Fixture/api/overlay_window', json={}).status_code, 404)

    def test_account_session_project_ownership_and_current_membership(self):
        key = self.register().json['window_id']
        self.assertEqual(self.command(key, client=self.admin).status_code, 404)
        other = self.app.test_client(); fixture.authenticate(other, admin=False)
        with other.session_transaction() as session:
            session['csrf_token'] = 'another-session'
        self.assertEqual(self.command(key, client=other).status_code, 404)
        other_project = self.runtime.projects.create(1, {'folder':'Other','name':'Other','templates':['fixture']})
        response = self.admin.post(f"/api/v1/projects/{other_project['id']}/local-overlay-windows/{key}", json={'action':'close'})
        self.assertEqual(response.status_code, 404)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.command(key).status_code, 403)
        self.assertEqual(self.register().status_code, 403)
        self.assertFalse(self.native.calls)

    def test_guest_and_signed_in_guest_are_not_local_window_owners(self):
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        self.assertEqual(self.register(self.app.test_client()).status_code, 401)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.register().status_code, 403)
        html = self.client.get('/editor/Fixture/').text
        self.assertIn('"LOCAL_OVERLAY_ALLOWED": false', html)
        self.assertFalse(self.native.calls)

    def test_team_remote_proxy_and_host_are_denied_before_os(self):
        for headers in ({'X-Forwarded-For':'127.0.0.1'}, {'CF-Connecting-IP':'127.0.0.1'}, {'Forwarded':'for=127.0.0.1'}, {'X-Forwarded-Proto':'http'}):
            self.assertEqual(self.register(headers=headers).status_code, 403)
        self.assertEqual(self.register(environ_overrides={'REMOTE_ADDR':'192.0.2.1'}).status_code, 403)
        self.assertEqual(self.register(base_url='http://untrusted.invalid').status_code, 403)
        with patch.dict(self.app.config, SCRIPTNEKO_PROFILE='team'):
            self.assertEqual(self.register().status_code, 403)
        self.assertFalse(self.registry.leases)

    def test_csrf_origin_inactive_account_database_shutdown(self):
        self.assertEqual(self.register(headers={'X-CSRF-Token':'wrong'}).status_code, 403)
        self.assertEqual(self.register(headers={'Origin':'https://other.invalid'}).status_code, 403)
        with patch.object(self.runtime.overlay_windows, 'work', side_effect=sqlite3.OperationalError('private path')):
            response = self.register()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private path', response.text)
        self.runtime.closing.set()
        try:
            self.assertEqual(self.register().status_code, 503)
        finally:
            self.runtime.closing.clear()
        fixture.data().active(2, False)
        self.assertEqual(self.register().status_code, 401)

    def test_malformed_commands_cannot_reach_os(self):
        key = self.register().json['window_id']
        invalid = [[], True, {'action':'unknown'}, {'action':'close','hwnd':123},
                   {'action':'style','opacity':True,'frameless':False},
                   {'action':'style','opacity':70,'frameless':'false'},
                   {'action':'style','opacity':101,'frameless':False},
                   {'action':'style','opacity':40.5,'frameless':False},
                   {'action':'move','x':32768,'y':0}, {'action':'move','x':0,'y':False},
                   {'action':'move','x':1}, {'action':[]}]
        for body in invalid:
            with self.subTest(body=body):
                self.assertEqual(self.client.post(self.url+'/'+key, json=body).status_code, 400)
        self.assertEqual(self.client.post(self.url, json={'title':'other window'}).status_code, 400)
        self.assertEqual(self.client.post(self.url+'?anything=1', json={}).status_code, 400)
        self.assertEqual(self.command('not-an-id').status_code, 400)
        self.assertFalse(self.native.calls)

    def test_no_database_transaction_during_os_and_safe_os_failure(self):
        work = self.runtime.overlay_windows.work
        depth = [0]
        @contextmanager
        def tracked():
            with work() as unit:
                depth[0] += 1
                try:
                    yield unit
                finally:
                    depth[0] -= 1
        def apply(*args):
            self.assertEqual(depth[0], 0)
            raise OSError('private Windows error')
        with patch.object(self.runtime.overlay_windows, 'work', tracked), patch.object(self.native, 'apply', side_effect=apply):
            key = self.register().json['window_id']
            response = self.command(key)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private Windows error', response.text)
        self.assertEqual(self.command(key).status_code, 200)

    def test_contract_and_ambiguous_or_disappearing_window_fail_closed(self):
        spec=json.loads((Path(__file__).resolve().parents[1]/'schemas/overlay-windows.openapi.json').read_text(encoding='utf-8'))
        registration=self.register()
        Draft202012Validator({'$ref':'#/components/schemas/Registration','components':spec['components']}).validate(registration.json)
        key=registration.json['window_id']
        with patch.object(self.native,'bind',side_effect=EditError('conflict','More than one matching window')):
            self.assertEqual(self.command(key).status_code,409)
        self.assertFalse(self.native.calls)
        result=self.command(key)
        Draft202012Validator({'$ref':'#/components/schemas/Result','components':spec['components']}).validate(result.json)
        with patch.object(self.native,'alive',side_effect=OSError('private process data')):
            response=self.register()
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private process data',response.text)
        self.native.live=False
        response=self.command(key)
        self.assertEqual(response.status_code,404)
        Draft202012Validator({'$ref':'#/components/schemas/Failure','components':spec['components']}).validate(response.json)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.native = FakeWindows()
        self.now = 1000
        self.registry = LocalOverlayWindows(self.native, Mock(), lambda: self.now)
        self.owner = (1, 'session', 'project')
        self.body = {'action':'style','opacity':80,'frameless':False}

    def test_missing_then_bound_then_reused_hwnd_never_rebinds(self):
        key = self.registry.register(self.owner)['window_id']
        self.native.found = False
        with self.assertRaisesRegex(EditError, 'not found yet'):
            self.registry.command(self.owner, key, self.body)
        self.native.found = True
        self.registry.command(self.owner, key, self.body)
        self.native.live = False
        with self.assertRaisesRegex(EditError, 'closed or replaced'):
            self.registry.command(self.owner, key, self.body)
        self.native.live = True
        self.registry.command(self.owner, key, {'action':'close'})
        self.assertEqual(len([c for c in self.native.calls if c[0]=='bind']), 2)

    def test_pending_expiry_and_capacity_are_bounded(self):
        for _ in range(16): self.registry.register(self.owner)
        with self.assertRaisesRegex(EditError, 'Too many'):
            self.registry.register(self.owner)
        self.now += 301
        self.registry.register(self.owner)
        self.assertEqual(len(self.registry.leases), 1)
        key = next(iter(self.registry.leases))
        self.now += 301
        with self.assertRaisesRegex(EditError, 'expired'):
            self.registry.command(self.owner, key, self.body)

    def test_release_and_shutdown_restore_only_bound_windows(self):
        key = self.registry.register(self.owner)['window_id']
        self.registry.command(self.owner, key, self.body)
        self.registry.command(self.owner, key, {'action':'release'})
        self.registry.command(self.owner, key, {'action':'release'})
        self.registry.register(self.owner)
        key2 = self.registry.register(self.owner)['window_id']
        self.registry.command(self.owner, key2, self.body)
        self.registry.close(); self.registry.close()
        self.assertEqual([c[1] for c in self.native.calls if c[0]=='restore'], [key, key2])
        self.assertFalse(self.registry.leases)

    def test_non_windows_does_not_attempt_a_system_import(self):
        with self.assertRaisesRegex(EditError, 'requires Windows'):
            LocalOverlayWindows(None, Mock()).register(self.owner)
