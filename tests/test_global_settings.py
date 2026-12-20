"""Global settings against isolated local/team installations and real config files."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import json
import uuid
import test_plugin_app as fixture
from config import Config
from scriptneko.adapters.global_settings_store import GlobalSettingsStore, STATE
from scriptneko.services.global_settings import FIELDS
from scriptneko.services.projects import ProjectError

BASE = '/api/v1/settings/global'


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.config = self.runtime.config
        self.client = self.app.test_client()
        fixture.authenticate(self.client)

    def command(self, values=None, revision=None):
        return dict(operation_id=uuid.uuid4().hex, revision=revision or self.client.get(BASE).json['revision'],
                    values=values if values is not None else {'MAX_RETRIES': 0})

    def save(self, command=None, **kwargs):
        return self.client.patch(BASE, json=command or self.command(), **kwargs)

    def test_allowlist_defaults_runtime_and_private_fields_preserved(self):
        self.config.update({'MYSQL_PASSWORD':'synthetic-private', 'UNKNOWN':'synthetic-private',
                            'LOCK_TIMEOUT_SECONDS':800, 'PLUGINS':{}})
        before = self.config.get_all()
        read = self.client.get(BASE)
        self.assertEqual(read.status_code, 200, read.json)
        self.assertEqual(set(read.json['values']), FIELDS)
        self.assertNotIn('synthetic-private', json.dumps(read.json))
        self.assertEqual(read.headers['Cache-Control'], 'no-store')
        self.assertFalse(read.headers.getlist('Set-Cookie'))
        result = self.save(self.command({'MAX_RETRIES':0, 'BATCH_DELAY':0, 'SERVER_PORT':20444})).json
        self.assertTrue(result['success'])
        self.assertEqual(result['runtime']['server_port'], self.runtime.settings.port)
        self.assertTrue(result['runtime']['restart_required'])
        self.assertEqual(result['runtime']['max_retries'], 0)
        for key in set(before) - FIELDS:
            self.assertEqual(self.config.get(key), before[key])
        self.assertEqual(Config(self.config.path).get('MAX_RETRIES'), 0)

    def test_current_admin_and_session_required_even_for_receipt(self):
        command = self.command()
        self.assertEqual(self.save(command).status_code, 200)
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        guest = self.app.test_client()
        for client, status in [(member,403),(guest,401)]:
            self.assertEqual(client.get(BASE).status_code,status)
            self.assertEqual(client.patch(BASE,json=command).status_code,status)
        fixture.data().account_role(1,'translator')
        self.assertEqual(self.save(command).status_code,403)
        fixture.data().account_role(1,'admin')
        self.client.post('/api/v1/session/logout',json={})
        self.assertEqual(self.save(command).status_code,401)

    def test_conditional_update_and_last_receipt_survive_restart(self):
        first = self.command({'default_project_prompt':'first'})
        competing = self.command({'default_project_prompt':'second'})
        result = self.save(first)
        self.assertEqual(result.status_code,200,result.json)
        self.assertNotEqual(result.json['revision'], first['revision'])
        self.assertEqual(self.save(competing).status_code,409)
        restarted = GlobalSettingsStore(Config(self.config.path))
        with patch.object(restarted.config,'save',side_effect=AssertionError('must not publish twice')):
            replay = restarted.execute(1,first)
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['revision'], result.json['revision'])
        altered = deepcopy(first); altered['values']['default_project_prompt']='changed'
        self.assertEqual(self.save(altered).status_code,409)
        second = self.command({'default_project_prompt':'second'})
        self.assertEqual(self.save(second).status_code,200)
        self.assertEqual(self.save(first).status_code,409)
        self.assertEqual(self.config.get('default_project_prompt'),'second')

    def test_concurrent_publications_have_one_winner(self):
        commands = [self.command({'BATCH_SIZE':size}) for size in (21,22)]
        store = self.runtime.global_settings.store
        def write(command):
            try: return store.execute(1,command)
            except ProjectError as error: return error.code
        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(write, commands))
        self.assertEqual(sum(isinstance(r,dict) for r in results),1)
        self.assertIn('conflict',results)
        self.assertIn(self.config.get('BATCH_SIZE'),(21,22))

    def test_unrelated_config_changes_and_aba(self):
        command = self.command()
        self.config.update({'UI_TEMPLATE':'neko', 'LOCAL_DEVICE_GENERATIONS':{'fixture':1}})
        self.assertEqual(self.save(command).status_code,200)
        old = self.command({'BATCH_SIZE':33})
        before = self.config.get('BATCH_SIZE')
        self.save(self.command({'BATCH_SIZE':22}))
        self.save(self.command({'BATCH_SIZE':before}))
        self.assertEqual(self.save(old).status_code,409)
        command = self.command()
        self.config.update({'BATCH_SIZE':34})
        self.assertEqual(self.save(command).status_code,409)

    def test_atomic_failure_and_lost_ack(self):
        before = Path(self.config.path).read_bytes()
        command = self.command()
        with patch('config.os.replace',side_effect=OSError('synthetic-private-error')):
            response = self.save(command)
        self.assertEqual(response.status_code,503)
        self.assertNotIn('synthetic-private-error',response.text)
        self.assertEqual(Path(self.config.path).read_bytes(), before)
        self.assertEqual(self.client.get(BASE).json['revision'],command['revision'])
        original = self.config.update
        def lost(values):
            original(values)
            raise OSError('synthetic-private-error')
        with patch.object(self.config,'update',side_effect=lost):
            self.assertEqual(self.save(command).status_code,503)
        self.assertTrue(self.save(command).json['replayed'])

    def test_validation_rejects_unknown_fields_numbers_and_malformed_presets(self):
        bad = [{'PLUGINS':{}},{'MYSQL_PASSWORD':'x'},{'LOCK_TIMEOUT_SECONDS':12},{'BATCH_SIZE':True},
               {'MAX_RETRIES':-1},{'BATCH_SIZE':1.5},{'BATCH_DELAY':float('nan')},
               {'max_parallel':33},{'SERVER_PORT':0},{'default_project_prompt':'x'*100001},
               {'default_project_prompt':'\ud800'},{'PROMPT_PRESETS':[{}]},
               {'PROMPT_PRESETS':[dict(id='a',name='n',prompt='',extra=True)]},
               {'PROMPT_PRESETS':[dict(id='a',name='n',prompt='')]*2},
               {'PROMPT_PRESETS':[dict(id='a',name=' ',prompt='')]},
               {'PROMPT_PRESETS':[dict(id='x'*129,name='n',prompt='')]},
               {'PROMPT_PRESETS':[dict(id=str(i),name='n',prompt='') for i in range(101)]}]
        before = Path(self.config.path).read_bytes()
        for values in bad:
            with self.subTest(fields=list(values)):
                self.assertEqual(self.save(self.command(values)).status_code,400)
        for command in [{}, {'operation_id':'x'}, {**self.command(),'extra':True},
                        {**self.command(),'revision':None}, {**self.command(),'operation_id':'x'}]:
            self.assertEqual(self.client.patch(BASE,json=command).status_code,400)
        self.assertEqual(Path(self.config.path).read_bytes(),before)

    def test_presets_literal_ids_empty_prompts_and_aggregate_limit(self):
        values = {'PROMPT_PRESETS':[dict(id="a'<>/",name='<literal>',prompt='')]}
        result = self.save(self.command(values))
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['values']['PROMPT_PRESETS'],values['PROMPT_PRESETS'])
        large = [dict(id=str(i),name='n',prompt='x'*100000) for i in range(11)]
        self.assertEqual(self.save(self.command({'PROMPT_PRESETS':large})).status_code,413)
        self.assertEqual(self.client.patch(BASE,data='x'*(2*1024*1024+1),content_type='application/json').status_code,413)

    def test_origin_csrf_legacy_routes_and_queries(self):
        for headers in [{'X-CSRF-Token':''},{'Origin':'https://elsewhere.invalid'},{'Sec-Fetch-Site':'cross-site'}]:
            self.assertEqual(self.save(headers=headers).status_code,403)
        self.assertEqual(self.client.get('/get_config').status_code,404)
        self.assertEqual(self.client.post('/save_config',json={}).status_code,404)
        self.assertEqual(self.client.get(BASE+'?secret=1').status_code,400)
        self.assertEqual(self.client.patch(BASE+'?secret=1',json=self.command()).status_code,400)

    def test_malformed_receipt_fails_closed_without_config_replacement(self):
        command = self.command()
        for invalid in [None, dict(nonce='bad',receipt={})]:
            self.config.update({STATE:invalid})
            before = Path(self.config.path).read_bytes()
            self.assertEqual(self.client.get(BASE).status_code,503)
            self.assertEqual(self.save(command).status_code,503)
            self.assertEqual(Path(self.config.path).read_bytes(),before)

    def test_historical_invalid_presets_are_visible_and_require_explicit_repair(self):
        # Startup accepted these historical records. Never drop or overwrite them silently.
        self.config.update({'PROMPT_PRESETS':[dict(id='a',name='',prompt='keep')]})
        self.assertEqual(self.client.get(BASE).json['values']['PROMPT_PRESETS'][0]['prompt'],'keep')
        self.assertEqual(self.save().status_code,400)
        self.assertEqual(self.save(self.command({'PROMPT_PRESETS':[dict(id='a',name='Repaired',prompt='keep')]})).status_code,200)

    def test_openapi_matches_reads_writes_errors_and_legacy_presets(self):
        from jsonschema import Draft202012Validator
        spec = json.loads((fixture.ROOT/'schemas/global-settings.openapi.json').read_text(encoding='utf-8'))
        responses = [('Snapshot',self.client.get(BASE)), ('Saved',self.save()),
                     ('Failure',self.client.patch(BASE,json={}))]
        self.config.update({'PROMPT_PRESETS':[dict(id='',name='',prompt='keep',historical='retained')]})
        responses.append(('Snapshot',self.client.get(BASE)))
        for name,response in responses:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':spec['components']}).validate(response.json)

    def test_session_revocation_between_transport_check_and_service_prevents_publication(self):
        command = self.command()
        before = Path(self.config.path).read_bytes()
        original = self.runtime.global_settings.update
        def revoked(uid, stamp, session_id, body):
            from scriptneko.services.sessions import digest
            with self.runtime.sessions.work(write=True) as work:
                work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE token_hash=?', (digest(session_id),))
                work.commit()
            return original(uid, stamp, session_id, body)
        with patch.object(self.runtime.global_settings,'update',side_effect=revoked):
            response = self.save(command)
        self.assertEqual(response.status_code,401,response.json)
        self.assertEqual(Path(self.config.path).read_bytes(),before)


class LocalGlobalSettingsTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamGlobalSettingsTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
