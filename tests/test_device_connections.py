"""Browser pairing/launch policy, credential continuity and process ownership."""
from dataclasses import replace
from contextlib import contextmanager
from types import SimpleNamespace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
from itsdangerous import URLSafeTimedSerializer
from jsonschema import Draft202012Validator

import test_plugin_app as fixture
from scriptneko.adapters.device_credentials import DeviceCredentials, MAX_AGE
from scriptneko.adapters.native_launcher import NativeLauncher
from scriptneko.services.edits import EditError
from test_plugins import MemoryConfig


class DeviceConnectionsTests(fixture.AppTestCase):
    def test_reused_folder_cannot_inherit_tokens_or_revoke_generation(self):
        old = self.runtime.projects.create(1, {'folder':'Reused', 'name':'Old', 'templates':[]})
        credentials = self.runtime.device_credentials
        token = credentials.issue(1, old['id'], 'native')
        with self.runtime.project_work(write=True) as work:
            work.projects.retire(work.projects.get(old['id']))
            work.commit()
        # Retained history reserves its storage alias. A replacement must use
        # a fresh location as well as a fresh identity, with no inherited grant.
        from scriptneko.services.projects import ProjectError
        with self.assertRaises(ProjectError) as error:
            self.runtime.projects.create(1, {'folder':'Reused', 'name':'New', 'templates':[]})
        self.assertEqual(error.exception.code, 'conflict')
        new = self.runtime.projects.create(1, {'folder':'Reused-Next', 'name':'New', 'templates':[]})
        self.assertNotEqual(old['id'], new['id'])
        self.assertIsNone(credentials.validate(token, old['id'], 'native'))
        self.assertIsNone(credentials.validate(token, new['id'], 'native'))
        fresh = credentials.issue(1, new['id'], 'native')
        credentials.revoke(1, old['id'])
        self.assertIsNotNone(credentials.validate(fresh, new['id'], 'native'))
        url = f"/api/v1/local-device/projects/{new['id']}/native/handshake"
        headers = {'Authorization':'Bearer ' + token, 'X-ScriptNeko-Device-API':'2'}
        self.assertEqual(self.admin.get(url, headers=headers).status_code, 401)
        self.assertEqual(self.admin.get(url, headers=headers | {'Authorization':'Bearer ' + fresh}).status_code, 200)

    def test_old_handshakes_are_removed_and_old_token_cannot_use_current_contract(self):
        credentials = self.runtime.device_credentials
        current = credentials.serializer().loads(self.pair().json['token'])
        current.pop('project_id'); current['project'] = 'Fixture'
        old = URLSafeTimedSerializer(self.runtime.config.get('SECRET_KEY'), salt='local-device-v1').dumps(current)
        headers = {'Authorization':'Bearer ' + old, 'X-ScriptNeko-Device-API':'2'}
        self.assertEqual(self.admin.get(fixture.native_read_url('Fixture', 'handshake'), headers=headers).status_code, 401)
        for scope in ('native', 'hook'):
            self.assertEqual(self.admin.get(f'/api/v1/local-device/{scope}/handshake?folder=Fixture', headers=headers).status_code, 404)

    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin = self.app.test_client(); fixture.authenticate(self.admin)
        self.member = self.app.test_client(); fixture.authenticate(self.member, admin=False)
        self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2))
        self.url = fixture.device_connection_url()
        self.launch = fixture.device_connection_url(resource='native-launch')
        self.prepare = fixture.device_connection_url(resource='native-prepare')

    def pair(self, scope='native', client=None, **kwargs):
        return (client or self.member).post(self.url, json={'scope':scope}, **kwargs)

    def test_validation_uses_one_snapshot_and_next_read_observes_revocation(self):
        from scriptneko.adapters.persistence.self_account import CredentialsRepository
        credentials = self.runtime.device_credentials
        token = self.pair().json['token']
        read = CredentialsRepository.get

        def revoke_after_account_read(repository, user_id):
            user = read(repository, user_id)
            with self.runtime.project_work(write=True) as work:
                work.projects.revoke(fixture.project_id('Fixture'), user_id)
                work.commit()
            return user

        with patch.object(CredentialsRepository, 'get', revoke_after_account_read):
            self.assertEqual(credentials.validate(token, fixture.project_id('Fixture'), 'native')['id'], 2)
        self.assertIsNone(credentials.validate(token, fixture.project_id('Fixture'), 'native'))

    def test_pairing_scopes_and_generated_luna_client_use_current_project(self):
        native = self.pair(); hook = self.pair('hook')
        self.assertEqual(native.status_code, 200, native.json)
        self.assertEqual(native.headers['Cache-Control'], 'no-store')
        self.assertEqual(native.json['expires_in'], MAX_AGE)
        self.assertNotIn('hook_client', native.json)
        credentials = self.runtime.device_credentials
        self.assertEqual(credentials.validate(native.json['token'], fixture.project_id('Fixture'), 'native')['id'], 2)
        self.assertIsNone(credentials.validate(native.json['token'], fixture.project_id('Fixture'), 'hook'))
        namespace = {}; exec(compile(hook.json['hook_client'], 'selfbuild.py', 'exec'), namespace)
        self.assertEqual(namespace['_CLIENT'].project_id, fixture.project_id())
        self.assertEqual(namespace['_CLIENT'].token, hook.json['token'])
        self.runtime.settings = replace(self.runtime.settings, host='::1', port=20234)
        namespace = {}; exec(self.pair('hook').json['hook_client'], namespace)
        self.assertEqual(namespace['_CLIENT'].base_url, 'http://[::1]:20234')

    def test_revoke_only_current_actor_project_and_reject_changed_account(self):
        own = self.pair().json['token']; other = self.pair(client=self.admin).json['token']
        self.runtime.projects.create(1, {'folder':'Other', 'name':'Other', 'templates':['fixture']})
        other_project = self.runtime.device_credentials.issue(1, fixture.project_id('Other'), 'native')
        self.assertEqual(self.member.delete(self.url).status_code, 200)
        self.assertIsNone(self.runtime.device_credentials.validate(own, fixture.project_id('Fixture'), 'native'))
        self.assertIsNotNone(self.runtime.device_credentials.validate(other, fixture.project_id('Fixture'), 'native'))
        self.assertIsNotNone(self.runtime.device_credentials.validate(other_project, fixture.project_id('Other'), 'native'))
        new = self.pair().json['token']
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.pair().status_code, 403)
        self.assertEqual(self.member.delete(self.url).status_code, 403)
        self.assertIsNone(self.runtime.device_credentials.validate(new, fixture.project_id('Fixture'), 'native'))
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET password_hash='changed' WHERE id=2"); work.commit()
        self.assertEqual(self.pair().status_code, 401)

    def test_luna_launcher_intent_requires_current_actor_project_and_limited_launch_credential(self):
        url = fixture.device_connection_url(resource='luna-launch-intent')
        own = self.pair('luna-launch').json['token']
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
            self.assertEqual(self.member.post(url, json={'token':own}).json, {'success':True})
            # A reusable BAT may validate again, but its purpose never authorizes
            # either translation or native device APIs.
            self.assertEqual(self.member.post(url, json={'token':own}).json, {'success':True})
            headers = {'Authorization':'Bearer ' + own, 'X-ScriptNeko-Device-API':'2'}
            for scope in ('hook', 'native'):
                self.assertEqual(self.member.get(f'/api/v1/local-device/projects/{fixture.project_id()}/{scope}/handshake', headers=headers).status_code, 401)
            for token in (self.pair().json['token'], self.pair('hook').json['token'], self.pair('luna-launch', client=self.admin).json['token'], 'invalid-launcher-credential'):
                self.assertEqual(self.member.post(url, json={'token':token}).status_code, 403)
            self.runtime.projects.create(1, {'folder':'Other', 'name':'Other', 'templates':['fixture']})
            other = self.runtime.device_credentials.issue(2, fixture.project_id('Fixture'), 'luna-launch')
            self.assertEqual(self.member.post(url.replace(fixture.project_id(), fixture.project_id('Other')), json={'token':other}).status_code, 403)
            self.assertEqual(self.member.delete(self.url).status_code, 200)
            self.assertEqual(self.member.post(url, json={'token':own}).status_code, 403)
            spawn.assert_not_called()

    def test_luna_launcher_intent_rejects_malformed_body_and_cannot_use_a_query_flag(self):
        url = fixture.device_connection_url(resource='luna-launch-intent')
        token = self.pair('luna-launch').json['token']
        for body in ({}, {'token':True}, {'token':[]}, {'token':'x'}, {'token':'x'*8193}, {'token':token, 'enabled':True}):
            self.assertEqual(self.member.post(url, json=body).status_code, 400)
        self.assertEqual(self.member.post(url, json={'token':token}, query_string={'luna_launch':'1'}).status_code, 400)

    def test_guest_bearer_csrf_origin_forwarding_and_team_cannot_pair_or_launch(self):
        token = self.pair().json['token']
        guest = self.app.test_client()
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        for url, method, body in [(self.url,'POST',{'scope':'native'}), (self.url,'DELETE',{}), (self.launch,'POST',{}),
                                 (self.prepare,'POST',{'language':'pl'}),
                                 (fixture.device_connection_url(resource='luna-launch-intent'),'POST',{'token':self.pair('luna-launch').json['token']})]:
            with self.subTest(method=method,url=url), patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
                self.assertEqual(guest.open(url,method=method,json=body,headers={'Authorization':'Bearer '+token}).status_code,401)
                for headers in [{'X-CSRF-Token':''}, {'Origin':'https://other.invalid'}, {'X-Forwarded-For':'127.0.0.1'}, {'Host':'external.invalid'}]:
                    self.assertEqual(self.member.open(url,method=method,json=body,headers=headers).status_code,403)
                self.assertEqual(self.member.open(url,method=method,json=body,environ_overrides={'REMOTE_ADDR':'192.0.2.1'}).status_code,403)
                self.app.config['SCRIPTNEKO_PROFILE']='team'
                self.assertEqual(self.member.open(url,method=method,json=body).status_code,403)
                self.app.config['SCRIPTNEKO_PROFILE']='local'; spawn.assert_not_called()

    def test_strict_requests_unknown_project_and_old_routes(self):
        for body in ({}, {'scope':'all'}, {'scope':[]}, {'scope':'native','user_id':1}, {'scope':'native','folder':'Other'}):
            self.assertEqual(self.member.post(self.url,json=body).status_code,400)
        self.assertEqual(self.pair(query_string={'scope':'hook'}).status_code,400)
        for method,url in [('POST',self.launch),('DELETE',self.url)]:
            self.assertEqual(self.member.open(url,method=method,json={'user_id':1}).status_code,400)
            self.assertEqual(self.member.open(url,method=method,data='{}',content_type='text/plain').status_code,400)
        missing=self.url.replace(self.url.split('/')[4],uuid4().hex)
        self.assertEqual(self.member.post(missing,json={'scope':'native'}).status_code,404)
        for path in ('/editor/Fixture/api/local_credentials','/editor/Fixture/api/native_overlay/launch'):
            self.assertEqual(self.admin.post(path,json={}).status_code,404)

    @unittest.skipUnless(os.name == 'nt', 'Native launch requires Windows')
    def test_prepare_is_hidden_and_reuses_the_same_authorized_child(self):
        sent = threading.Event()
        stream = Mock()
        stream.write.side_effect = lambda data: (sent.set(), len(data))[1]
        child = Mock(pid=421, stdin=stream); child.poll.return_value = None
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen', return_value=child) as spawn, \
             patch('scriptneko.desktop.windows._window_with_title', return_value=None):
            self.assertEqual(self.member.post(self.prepare, json={'language':'pl'}).status_code, 200)
            self.assertIn('--start-hidden', spawn.call_args.args[0])
            self.assertEqual(self.member.post(self.prepare, json={'language':'pl'}).status_code, 200)
            self.assertEqual(spawn.call_count, 1)
            self.assertEqual(self.member.post(self.launch, json={'language':'pl'}).status_code, 200)
            self.assertTrue(sent.wait(2))
            stream.write.assert_called_once_with(b'SHOW\n')
            self.assertEqual(spawn.call_count, 1)

    @unittest.skipUnless(os.name == 'nt', 'Native launch requires Windows')
    def test_launch_uses_env_registers_process_and_redacts_spawn_failure(self):
        self.runtime.settings=replace(self.runtime.settings, host='::1', port=20234)
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
            spawn.return_value.poll.return_value=0
            response=self.member.post(self.launch,json={'language':'pl'})
            self.assertEqual(response.json,{'success':True})
            args=spawn.call_args.args[0]; options=spawn.call_args.kwargs
            token=options['env']['SCRIPTNEKO_DEVICE_TOKEN']
            self.assertEqual(args[args.index('--base')+1],'http://[::1]:20234')
            self.assertEqual(args[args.index('--project-id')+1],fixture.project_id())
            self.assertEqual(args[args.index('--language')+1],'pl')
            self.assertNotIn(token,str(args)); self.assertNotIn(token,response.text)
            self.assertEqual(options['env']['SCRIPTNEKO_DATA_DIR'],str(self.runtime.paths.root))
            self.assertIn(spawn.return_value,self.runtime.processes)
            self.assertEqual(self.runtime.device_credentials.validate(token,fixture.project_id('Fixture'),'native')['id'],2)
        before=list(self.runtime.processes)
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen',side_effect=OSError('PRIVATE path/token')):
            response=self.member.post(self.launch,json={'language':'pl'})
        self.assertEqual(response.status_code,503); self.assertNotIn('PRIVATE',response.text)
        self.assertEqual(self.runtime.processes,before)

    def test_launch_requires_one_installed_ui_language_without_actor_or_path_overrides(self):
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
            for body in ({}, {'language':'missing'}, {'language':[]}, {'language':'../en'},
                         {'language':'en','path':'helper.py'}, {'language':'pl','user_id':1}):
                with self.subTest(body=body):
                    self.assertEqual(self.member.post(self.launch,json=body).status_code,400)
            spawn.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Native Windows authenticated reuse')
    def test_reopen_revalidates_child_token_and_revoke_launches_fresh_credential(self):
        old, new = Mock(pid=421), Mock(pid=422)
        old.poll.return_value = new.poll.return_value = None
        old.wait.return_value = 0
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen', side_effect=[old, new]) as spawn, \
             patch('scriptneko.desktop.windows._window_with_title', return_value=123), \
             patch('scriptneko.desktop.windows._surface_existing_window') as surface, \
             patch('scriptneko.desktop.windows._close_owned_window') as close:
            self.assertEqual(self.member.post(self.launch, json={'language':'pl'}).status_code, 200)
            original = spawn.call_args.kwargs['env']['SCRIPTNEKO_DEVICE_TOKEN']
            self.assertEqual(self.member.post(self.launch, json={'language':'pl'}).status_code, 200)
            self.assertEqual(spawn.call_count, 1)
            surface.assert_called_once_with(123)
            self.assertEqual(self.member.delete(self.url).status_code, 200)
            self.assertEqual(self.member.post(self.launch, json={'language':'pl'}).status_code, 200)
            self.assertEqual(spawn.call_count, 2)
            close.assert_called_once_with(123)
            old.wait.assert_called_once_with(timeout=2)
            fresh = spawn.call_args.kwargs['env']['SCRIPTNEKO_DEVICE_TOKEN']
            self.assertNotEqual(original, fresh)
            credentials = self.runtime.device_credentials
            self.assertIsNone(credentials.validate(original, fixture.project_id('Fixture'), 'native'))
            self.assertEqual(credentials.validate(fresh, fixture.project_id('Fixture'), 'native')['id'], 2)

    def test_failed_revocation_is_reported_without_claiming_disconnect(self):
        token=self.pair().json['token']
        with patch.object(self.runtime.config,'update',return_value=False):
            response=self.member.delete(self.url)
        self.assertEqual(response.status_code,503)
        self.assertIsNotNone(self.runtime.device_credentials.validate(token,fixture.project_id('Fixture'),'native'))
        self.assertEqual(self.member.delete(self.url).status_code,200)
        self.assertIsNone(self.runtime.device_credentials.validate(token,fixture.project_id('Fixture'),'native'))

    def test_openapi_matches_pair_and_revoke(self):
        spec=json.loads((Path(__file__).resolve().parents[1]/'schemas/device-connections.openapi.json').read_text(encoding='utf-8'))
        for schema,response in [('NativeCredential',self.pair()),('NativeCredential',self.pair('luna-launch')),('HookCredential',self.pair('hook')),('Success',self.member.delete(self.url))]:
            Draft202012Validator({'$ref':'#/components/schemas/'+schema,'components':spec['components']}).validate(response.json)


class CredentialFormatTests(unittest.TestCase):
    def setUp(self):
        self.user={'id':1,'is_active':True,'role':'translator','password_hash':'synthetic-password-hash'}
        self.config=MemoryConfig(SECRET_KEY='synthetic-secret')
        self.member=Mock(return_value=True)
        self.stamp=lambda user: hashlib.sha256(user['password_hash'].encode()).hexdigest()
        @contextmanager
        def work():
            yield SimpleNamespace(
                credentials=SimpleNamespace(get=lambda uid:self.user if uid==1 else None),
                projects=SimpleNamespace(has_access=self.member, get=lambda pid: SimpleNamespace(id=pid, folder='Fixture') if pid in ('a'*32,'b'*32) else None))
        self.credentials=DeviceCredentials(self.config,work,self.stamp)

    def test_v1_is_rejected_and_v2_enforces_password_scope_generation_and_expiry(self):
        claims=dict(user_id=1,project='Fixture',scope='native',stamp=self.stamp(self.user),generation='')
        old=URLSafeTimedSerializer('synthetic-secret',salt='local-device-v1').dumps(claims)
        self.assertIsNone(self.credentials.validate(old,'a'*32,'native'))
        claims.pop('project'); claims['project_id']='a'*32
        signer=self.credentials.serializer()
        token=signer.dumps(claims)
        self.assertEqual(self.credentials.validate(token,'a'*32,'native'),self.user)
        self.member.assert_called_with(1, 'a'*32)
        self.assertIsNone(self.credentials.validate(token,'a'*32,'hook'))
        with patch('itsdangerous.timed.TimestampSigner.get_timestamp',return_value=1): old=signer.dumps(claims)
        self.assertIsNone(self.credentials.validate(old,'a'*32,'native'))
        self.user['password_hash']='changed'
        self.assertIsNone(self.credentials.validate(token,'a'*32,'native'))
        token=self.credentials.issue(1,'a'*32,'native')
        self.member.assert_called_with(1, 'a'*32)
        self.member.return_value=False
        self.assertIsNone(self.credentials.validate(token,'a'*32,'native'))
        self.member.return_value=True; self.credentials.revoke(1,'a'*32)
        self.assertIsNone(self.credentials.validate(token,'a'*32,'native'))

    def test_malformed_signed_claims_are_rejected_without_database_errors(self):
        for claims in ([], 'value', {'user_id':True}, {'user_id':2**64}, {'user_id':[]}):
            token=self.credentials.serializer().dumps(claims)
            self.assertIsNone(self.credentials.validate(token,'Fixture','native'))

    def test_launcher_capability_has_an_exact_purpose_and_the_existing_expiry_and_revocation(self):
        project = 'a'*32
        token = self.credentials.issue(1, project, 'luna-launch')
        for _ in range(2):
            self.assertEqual(self.credentials.validate(token, project, 'luna-launch')['id'], 1)
        for scope in ('hook', 'native'):
            self.assertIsNone(self.credentials.validate(token, project, scope))
            self.assertIsNone(self.credentials.validate(self.credentials.issue(1, project, scope), project, 'luna-launch'))
        with patch('itsdangerous.timed.TimestampSigner.get_timestamp', return_value=1):
            expired = self.credentials.issue(1, project, 'luna-launch')
        self.assertIsNone(self.credentials.validate(expired, project, 'luna-launch'))
        self.credentials.revoke(1, project)
        self.assertIsNone(self.credentials.validate(token, project, 'luna-launch'))

    def test_concurrent_revokes_preserve_both_generations(self):
        threads=[threading.Thread(target=self.credentials.revoke,args=(1,folder)) for folder in ('a'*32,'b'*32)]
        for thread in threads:thread.start()
        for thread in threads:thread.join(3)
        self.assertEqual(len(self.config['LOCAL_DEVICE_GENERATIONS']),2)


@unittest.skipUnless(os.name == 'nt', 'Native launch requires Windows')
class NativeLauncherTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt', 'Native Windows activation')
    def test_hidden_owned_child_is_reopened_by_private_pipe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            helper = root / 'helper.py'; helper.write_text('', encoding='utf-8')
            launcher = NativeLauncher(helper, root, lambda:'http://127.0.0.1:1',
                threading.Event(), threading.RLock(), [], server_id='server-a', authorize=lambda *_:True)
            sent = threading.Event()
            stream = Mock()
            stream.write.side_effect = lambda data: (sent.set(), len(data))[1]
            child = Mock(pid=421, stdin=stream); child.poll.return_value = None
            with patch('scriptneko.adapters.native_launcher.subprocess.Popen', return_value=child) as spawn, \
                 patch('scriptneko.desktop.windows._window_with_title', return_value=None):
                launcher('project-a', 'original-token', 'pl', actor_id=7)
                launcher('project-a', 'fresh-token', 'pl', actor_id=7)
                self.assertTrue(sent.wait(2))
                stream.write.assert_called_once_with(b'SHOW\n')
                self.assertEqual(spawn.call_count, 1)
                self.assertEqual(spawn.call_args.kwargs['stdin'], subprocess.PIPE)
                self.assertEqual(spawn.call_args.kwargs['env']['SCRIPTNEKO_NATIVE_WARM_PIPE'], '1')

    @unittest.skipUnless(os.name == 'nt', 'Native Windows activation')
    def test_hidden_child_is_closed_before_replacing_expired_or_changed_language(self):
        for expired in (False, True):
            with self.subTest(expired=expired), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                helper = root / 'helper.py'; helper.write_text('', encoding='utf-8')
                launcher = NativeLauncher(helper, root, lambda:'http://127.0.0.1:1',
                    threading.Event(), threading.RLock(), [], server_id='server-a',
                    authorize=lambda *_:not expired)
                sent = threading.Event()
                stream = Mock(); stream.write.side_effect = lambda data: (sent.set(), len(data))[1]
                old = Mock(pid=421, stdin=stream); old.poll.return_value = None; old.wait.return_value = 0
                new = Mock(pid=422); new.poll.return_value = None
                with patch('scriptneko.adapters.native_launcher.subprocess.Popen', side_effect=[old, new]) as spawn, \
                     patch('scriptneko.desktop.windows._window_with_title', return_value=None):
                    launcher('project-a', 'old-token', 'pl', actor_id=7)
                    launcher('project-a', 'new-token', 'pl' if expired else 'en', actor_id=7)
                    self.assertTrue(sent.wait(2))
                    stream.write.assert_called_once_with(b'CLOSE\n')
                    old.wait.assert_called_once_with(timeout=2)
                    self.assertEqual(spawn.call_count, 2)

    @unittest.skipUnless(os.name == 'nt', 'Native Windows credential renewal')
    def test_invalid_child_credential_closes_normally_before_fresh_launch(self):
        for reason in ('expired', 'revoked', 'account_stamp_changed'):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                helper = root / 'helper.py'; helper.write_text('', encoding='utf-8')
                policy = CredentialFormatTests('test_v1_is_rejected_and_v2_enforces_password_scope_generation_and_expiry')
                policy.setUp()
                project = 'a' * 32
                authorize = Mock(side_effect=lambda token, requested: policy.credentials.validate(token, requested, 'native') is not None)
                if reason == 'expired':
                    with patch('itsdangerous.timed.TimestampSigner.get_timestamp', return_value=1):
                        old_token = policy.credentials.issue(1, project, 'native')
                else:
                    old_token = policy.credentials.issue(1, project, 'native')
                launcher = NativeLauncher(helper, root, lambda:'http://127.0.0.1:1',
                    threading.Event(), threading.RLock(), [], server_id='server-a', authorize=authorize)
                old, new = Mock(pid=421), Mock(pid=422)
                old.poll.return_value = new.poll.return_value = None
                old.wait.return_value = 0
                with patch('scriptneko.adapters.native_launcher.subprocess.Popen', side_effect=[old, new]) as spawn, \
                     patch('scriptneko.desktop.windows._window_with_title', return_value=123), \
                     patch('scriptneko.desktop.windows._surface_existing_window') as surface, \
                     patch('scriptneko.desktop.windows._close_owned_window') as close:
                    launcher(project, old_token, 'en', actor_id=1)
                    if reason == 'revoked': policy.credentials.revoke(1, project)
                    if reason == 'account_stamp_changed': policy.user['password_hash'] = 'changed'
                    fresh_token = policy.credentials.issue(1, project, 'native')
                    launcher(project, fresh_token, 'en', actor_id=1)
                    authorize.assert_called_once_with(old_token, project)
                    close.assert_called_once_with(123)
                    old.wait.assert_called_once_with(timeout=2)
                    surface.assert_not_called()
                    self.assertEqual(spawn.call_count, 2)
                    self.assertIs(launcher.active[('server-a', project, 1)].process, new)
                    self.assertNotIn(fresh_token, repr(launcher.active))
                    self.assertIsNotNone(policy.credentials.validate(fresh_token, project, 'native'))

    @unittest.skipUnless(os.name == 'nt', 'Native Windows credential renewal')
    def test_expired_child_cannot_be_reused_or_replaced_until_it_exits(self):
        from subprocess import TimeoutExpired
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            helper = root / 'helper.py'; helper.write_text('', encoding='utf-8')
            launcher = NativeLauncher(helper, root, lambda:'http://127.0.0.1:1',
                threading.Event(), threading.RLock(), [], server_id='server-a', authorize=lambda *_:False)
            child = Mock(pid=421); child.poll.return_value = None
            child.wait.side_effect = TimeoutExpired('native', 2)
            with patch('scriptneko.adapters.native_launcher.subprocess.Popen', return_value=child) as spawn, \
                 patch('scriptneko.desktop.windows._window_with_title', return_value=123), \
                 patch('scriptneko.desktop.windows._surface_existing_window') as surface, \
                 patch('scriptneko.desktop.windows._close_owned_window'):
                launcher('project-a', 'old-token', 'en', actor_id=7)
                with self.assertRaises(EditError) as error:
                    launcher('project-a', 'new-token', 'en', actor_id=7)
                self.assertEqual(error.exception.code, 'unavailable')
                self.assertEqual(spawn.call_count, 1)
                surface.assert_not_called()
                self.assertIn(('server-a', 'project-a', 7), launcher.active)

    @unittest.skipUnless(os.name == 'nt', 'Native Windows activation')
    def test_matching_owned_child_is_reused_without_spawning_or_forwarding_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            helper = root / 'helper.py'; helper.write_text('', encoding='utf-8')
            children = []
            launcher = NativeLauncher(helper, root, lambda:'http://127.0.0.1:1',
                threading.Event(), threading.RLock(), children, server_id='server-a', authorize=lambda *_:True)
            child = Mock(pid=421); child.poll.return_value = None
            with patch('scriptneko.adapters.native_launcher.subprocess.Popen', return_value=child) as spawn, \
                 patch('scriptneko.desktop.windows._window_with_title', return_value=123) as find, \
                 patch('scriptneko.desktop.windows._surface_existing_window') as surface:
                launcher('project-a', 'first-token', 'pl', actor_id=7)
                launcher('project-a', 'fresh-token', 'pl', actor_id=7)
                self.assertEqual(spawn.call_count, 1)
                find.assert_called_once_with('GTR Native Overlay [server-a:project-a:7]', pid=421)
                surface.assert_called_once_with(123)
                self.assertEqual(children, [child])

    def test_pending_child_is_not_duplicated_and_exit_removes_its_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            helper = root / 'helper.py'; helper.write_text('', encoding='utf-8')
            launcher = NativeLauncher(helper, root, lambda:'http://127.0.0.1:1',
                threading.Event(), threading.RLock(), [], server_id='server-a', authorize=lambda *_:True)
            child = Mock(pid=421); child.poll.return_value = None
            with patch('scriptneko.adapters.native_launcher.subprocess.Popen', return_value=child) as spawn, \
                 patch('scriptneko.desktop.windows._window_with_title', return_value=None), \
                 patch('scriptneko.desktop.windows._surface_existing_window') as surface:
                launcher('project-a', 'token', 'en', actor_id=7)
                launcher('project-a', 'token', 'en', actor_id=7)
                self.assertEqual(spawn.call_count, 1)
                surface.assert_not_called()
                child.poll.return_value = 0
                spawn.side_effect = OSError('PRIVATE')
                with self.assertRaises(EditError):
                    launcher('project-a', 'token', 'en', actor_id=7)
                self.assertEqual(launcher.active, {})
                spawn.side_effect = None
                launcher('project-a', 'token', 'en', actor_id=7)
                self.assertEqual(spawn.call_count, 3)

    def test_child_reuse_is_scoped_to_server_project_and_account(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            helper = root / 'helper.py'; helper.write_text('', encoding='utf-8')
            children = []
            launchers = [NativeLauncher(helper, root, lambda:'http://127.0.0.1:1',
                threading.Event(), threading.RLock(), children, server_id=server, authorize=lambda *_:True)
                for server in ('server-a', 'server-b')]
            child = Mock(pid=421); child.poll.return_value = None
            with patch('scriptneko.adapters.native_launcher.subprocess.Popen', return_value=child) as spawn:
                launchers[0]('project-a', 'token', 'en', actor_id=7)
                launchers[0]('project-b', 'token', 'en', actor_id=7)
                launchers[0]('project-a', 'token', 'en', actor_id=8)
                launchers[1]('project-a', 'token', 'en', actor_id=7)
                self.assertEqual(spawn.call_count, 4)

    def test_shutdown_cannot_snapshot_children_between_spawn_and_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); helper=root/'helper.py'; helper.write_text('',encoding='utf-8')
            closing=threading.Event(); lock=threading.RLock(); processes=[]
            started=threading.Event(); release=threading.Event(); observed=threading.Event()
            launcher=NativeLauncher(helper,root,lambda:'http://127.0.0.1:1',closing,lock,processes,
                                    server_id='server-a', authorize=lambda *_:True)
            process=Mock(); snapshot=[]
            def spawn(*args,**kwargs):
                started.set();release.wait(3);return process
            def shutdown():
                with lock:
                    closing.set();snapshot.extend(processes);observed.set()
            worker=threading.Thread(target=launcher,args=('Fixture','synthetic-token','en'),kwargs={'actor_id':7})
            closer=threading.Thread(target=shutdown)
            with patch('scriptneko.adapters.native_launcher.subprocess.Popen',side_effect=spawn):
                try:
                    worker.start();self.assertTrue(started.wait(1));closer.start()
                    self.assertFalse(observed.wait(.05))
                finally:
                    release.set();worker.join(3)
                    if closer.ident is not None:closer.join(3)
            self.assertFalse(worker.is_alive());self.assertFalse(closer.is_alive())
            self.assertEqual(snapshot,[process])

    def test_shutdown_prevents_spawn_and_missing_helper_is_sanitized(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); closing=threading.Event()
            launcher=NativeLauncher(root/'missing.py',root,lambda:'http://127.0.0.1:1',closing,threading.RLock(),[],
                                    server_id='server-a', authorize=lambda *_:True)
            with patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
                for stopping in (False,True):
                    if stopping: closing.set()
                    with self.assertRaises(EditError) as error:launcher('Fixture','synthetic-token','en',actor_id=7)
                    self.assertEqual(error.exception.code,'unavailable')
                    self.assertNotIn(directory,str(error.exception))
                spawn.assert_not_called()
