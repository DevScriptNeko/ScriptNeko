"""Offline contract/security regression tests. No production config/DB/API mutations."""
from plugin_admin_helpers import action_services, post_settings, administration
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import Config
from plugin_manager import PluginManager
from scriptneko.sdk import PluginError, TranslationRequest, TranslationResponse


class MemoryConfig(dict):
    def __init__(self, *args, **kwargs):
        import threading
        super().__init__(*args, **kwargs)
        self.lock = threading.RLock()

    def __deepcopy__(self, memo):
        return MemoryConfig(copy.deepcopy(dict(self), memo))

    def get_all(self):
        return copy.deepcopy(dict(self))

    def update(self, data):
        super().update(data)
        return True


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def plugin(self, pid='fixture', **overrides):
        directory = self.root / pid
        directory.mkdir(exist_ok=True)
        manifest = dict(id=pid, name='Fixture', version='1.0.0', api_version=2,
                        capabilities=['translation'], enabled_by_default=True,
                        settings={'api_key': {'type': 'secret', 'default': ''}})
        manifest.update(overrides)
        (directory / 'plugin.json').write_text(json.dumps(manifest))
        (directory / 'plugin.py').write_text('from scriptneko.sdk import TranslationResponse\ndef setup(ctx):\n    ctx.register_provider(lambda request, settings: TranslationResponse("a::ok"))\n')
        return directory

    def test_discovery_version_and_paths(self):
        self.plugin('good')
        self.plugin('bad', api_version=99)
        self.plugin('escape', entrypoint='../good/plugin.py')
        registry = PluginManager(self.root)
        self.assertEqual(set(registry.records), {'good'})
        self.assertEqual(len(registry.discovery_errors), 2)

    def test_settings_only_read_plugin_namespace_and_explicit_empty_value(self):
        self.plugin()
        registry = PluginManager(self.root)
        cfg = {'OLD_KEY': 'secret'}
        self.assertEqual(registry.settings('fixture', cfg)['api_key'], '')
        cfg['PLUGINS'] = {'fixture': {'settings': {'api_key': 'canonical'}}}
        self.assertEqual(registry.settings('fixture', cfg)['api_key'], 'canonical')
        cfg['PLUGINS'] = {'fixture': {'settings': {'api_key': ''}}}
        self.assertEqual(registry.settings('fixture', cfg)['api_key'], '')

    def test_disabled_unknown_no_fallback(self):
        self.plugin()
        cfg = {'PLUGINS': {'fixture': {'enabled': False}}}
        registry = PluginManager(self.root, lambda: cfg)
        for pid in ['fixture', 'unknown']:
            with self.assertRaises(PluginError):
                registry.generate(pid, TranslationRequest('', '', '', '', ''))
        self.assertIsNone(registry.records['fixture']['context'])

    def test_operation_reads_one_live_flag_and_respects_both_snapshots(self):
        self.plugin()
        config = Config(self.root / 'config.json')
        getter = Mock(return_value=config)
        registry = PluginManager(self.root, getter)
        self.addCleanup(registry.shutdown)
        loaded = registry.load('fixture')
        enabled = config.get_all()
        getter.reset_mock()
        with patch.object(config, 'get_all', side_effect=AssertionError('Copied all plugin settings')):
            with registry.operation('fixture') as context:
                self.assertIs(context, loaded)
            getter.assert_called_once_with()
            disabled = {'PLUGINS': {'fixture': {'enabled': False}}}
            with self.assertRaises(PluginError), registry.operation('fixture', disabled):
                self.fail('Snapshot disabled this plugin')
            self.assertTrue(config.update(disabled))
            self.assertTrue(registry.enabled('fixture', enabled))
            with self.assertRaises(PluginError), registry.operation('fixture', enabled):
                self.fail('Live configuration disabled this plugin')
            self.assertFalse(registry.enabled('fixture'))
            self.assertTrue(config.update({'PLUGINS': {}}))
            self.assertTrue(registry.enabled('fixture'))

    def test_failure_registration_is_atomic(self):
        directory = self.plugin()
        (directory / 'plugin.py').write_text('def setup(ctx):\n    ctx.register_provider(lambda r,s: None)\n    raise RuntimeError("SECRET")\n')
        registry = PluginManager(self.root)
        with self.assertRaises(PluginError) as error:
            registry.load('fixture')
        self.assertNotIn('SECRET', str(error.exception))
        self.assertIsNone(registry.records['fixture']['context'])

    def test_bad_response_rejected(self):
        self.plugin()
        registry = PluginManager(self.root)
        registry.load('fixture').provider = lambda r, s: 'invalid'
        with self.assertRaises(PluginError):
            registry.generate('fixture', TranslationRequest('', '', '', '', ''))

    def test_hook_veto_and_observer_copy(self):
        directory = self.plugin(capabilities=['hooks'])
        (directory / 'plugin.py').write_text('from scriptneko.sdk import PluginError\ndef callback(e,s):\n    e["text"]="changed"\n    raise PluginError("veto")\ndef setup(ctx):\n    ctx.on("editor.before_save",callback)\n    ctx.on("editor.after_save",callback)\n')
        registry = PluginManager(self.root)
        payload = {'text': 'original'}
        with self.assertRaises(PluginError):
            registry.emit('editor.before_save', payload)
        registry.emit('editor.after_save', payload)
        self.assertEqual(payload['text'], 'original')


class BundledTests(unittest.TestCase):
    def test_bundled_providers_load_without_network(self):
        registry = PluginManager()
        self.assertEqual({p['id'] for p in registry.providers()}, {'gemini', 'openai', 'deepseek'})
        for pid in ('gemini', 'openai', 'deepseek'):
            self.assertIsNotNone(registry.load(pid).provider)
        self.assertFalse(registry.enabled('example_quality'))
        self.assertEqual(registry.default_provider(), 'deepseek')

    def test_http_plugins_requests_and_errors(self):
        registry = PluginManager()
        req = TranslationRequest('system', 'user', 'test', 'test/file', 'id', attempt=1)
        for pid in ('openai', 'deepseek'):
            provider = registry.load(pid).provider
            data = {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'a::ok'}]}],
                    'choices': [{'message': {'content': 'a::ok'}}]}
            with patch('requests.post', return_value=Mock(status_code=200, json=lambda: data)) as post:
                response = provider(req, {'api_key': ['first', 'second'] if pid == 'deepseek' else 'key', 'model': 'custom-model'})
                self.assertEqual(response.text, 'a::ok')
                self.assertEqual(post.call_args.kwargs['json']['model'], 'custom-model')
                if pid == 'deepseek':
                    self.assertEqual(post.call_args.kwargs['headers']['Authorization'], 'Bearer second')
            with patch('requests.post', return_value=Mock(status_code=401)):
                with self.assertRaises(PluginError) as error:
                    provider(req, {'api_key': ['key'] if pid == 'deepseek' else 'key', 'model': 'model'})
                self.assertFalse(error.exception.retryable)

    def test_batch_contract_and_partial_rejection(self):
        from scriptneko.domain.translation import build_request
        from scriptneko.adapters.translation_provider import execute_translation
        registry = PluginManager()
        batch = [('a', 'N', 'Text', ''), ('b', 'M', 'Other', '')]
        request = build_request(batch, {}, 'fixture/file', 'id', {'prompt_mode':'custom',
            'prompt':'system', 'story_context':'', 'characters':[], 'glossary':[], 'source_locale':'en', 'target_locale':'pl'}, project_id='a'*32)
        with patch.object(registry, 'generate', return_value=TranslationResponse('a::Pierwszy\nb::Drugi')):
            self.assertEqual(execute_translation(registry, request, batch, 'deepseek', {}), {'a': 'Pierwszy', 'b': 'Drugi'})
        for invalid in ('a::Only one', 'a::one\na::duplicate\nb::two'):
            with patch.object(registry, 'generate', return_value=TranslationResponse(invalid)):
                with self.assertRaises(PluginError):
                    execute_translation(registry, request, batch, 'deepseek', {})


class WebTests(unittest.TestCase):
    def setUp(self):
        from flask import Flask
        import plugin_web
        self.web = plugin_web
        self.config = MemoryConfig(SECRET_KEY='fixture-only-key', PLUGINS={'deepseek': {'settings': {'api_key': ['secret-key']}}})
        self.registry = PluginManager(config_getter=lambda: self.config)
        self.app = Flask(__name__, template_folder='../appearance/neko')
        self.app.secret_key = 'test-only'
        self.app.register_blueprint(plugin_web.create_blueprint(manager=self.registry, administration=administration(self.registry, self.config), actions=action_services(self.registry)))
        self.client = self.app.test_client()

    def login(self, role='admin'):
        with self.client.session_transaction() as session:
            session['user_id'] = 1
            session['user_role'] = role

    def test_admin_permissions(self):
        self.assertEqual(self.client.get('/api/v1/settings/plugins', headers={'Accept':'application/json'}).status_code, 401)
        self.login('translator')
        self.assertEqual(self.client.get('/api/v1/settings/plugins').status_code, 403)
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/deepseek', json={'enabled':False}).status_code, 403)

    def test_applications_keep_independent_plugin_http_and_template_context(self):
        from flask import Flask, render_template_string
        import plugin_web
        other_config = MemoryConfig(SECRET_KEY='other-fixture-key', PLUGINS={'example_quality': {'enabled': True}})
        other_registry = PluginManager(config_getter=lambda: other_config)
        self.addCleanup(other_registry.shutdown)
        other = Flask('other-plugin-host')
        other.secret_key = 'other-test-only'
        other.register_blueprint(plugin_web.create_blueprint(manager=other_registry, administration=administration(other_registry, other_config), actions=action_services(other_registry)))
        for app in (self.app, other):
            app.add_url_rule('/editor/Fixture/', view_func=lambda: render_template_string(
                '{{ plugin_surface }} {{ plugin_default }} {{ enabled_plugin_ids|join(",") }}'))
        self.login()
        second = other.test_client()
        with second.session_transaction() as session:
            session.update(user_id=1, user_role='admin')
        with other.app_context():
            response = post_settings(self.client, '/api/v1/settings/plugins/deepseek', json={'enabled': False})
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('deepseek', {p['id'] for p in self.client.get('/api/v1/translation-providers').json['providers']})
            self.assertIn('deepseek', {p['id'] for p in second.get('/api/v1/translation-providers').json['providers']})
        self.assertFalse(self.registry.enabled('deepseek'))
        self.assertTrue(other_registry.enabled('deepseek'))
        self.assertNotIn('example_quality', self.client.get('/editor/Fixture/').text)
        self.assertIn('editor deepseek', second.get('/editor/Fixture/').text)
        self.assertIn('example_quality', second.get('/editor/Fixture/').text)
        self.assertEqual(self.client.get('/plugins/assets/example_quality/panel.js').status_code, 404)
        with second.get('/plugins/assets/example_quality/panel.js') as response:
            self.assertEqual(response.status_code, 200)

    def test_secret_redaction_preservation_clear_and_validation(self):
        self.login()
        response = self.client.get('/api/v1/settings/plugins')
        self.assertNotIn('secret-key', response.get_data(as_text=True))
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/deepseek', json={'settings':{'model':'new-model'}}).status_code, 200)
        self.assertEqual(self.registry.settings('deepseek')['api_key'], ['secret-key'])
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/deepseek', json={'settings':{'api_key':[]}}).status_code, 200)
        self.assertEqual(self.registry.settings('deepseek')['api_key'], [])
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/deepseek', json={'settings':{'unknown':1}}).status_code, 400)
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/deepseek', json={'enabled':'yes'}).status_code, 400)

    def test_asset_allowlist(self):
        self.assertEqual(self.client.get('/plugins/assets/deepseek/plugin.py').status_code, 404)
        self.assertEqual(self.client.get('/plugins/assets/example_quality/panel.js').status_code, 404)
        self.config['PLUGINS'] = {'example_quality': {'enabled':True}}
        with self.client.get('/plugins/assets/example_quality/panel.js') as response:
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/plugins/assets/example_quality/../plugin.json').status_code, 404)


if __name__ == '__main__':
    unittest.main(verbosity=2)
