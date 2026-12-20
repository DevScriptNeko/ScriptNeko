"""Real provider migrations preserve secrets, reject illegal budgets and allow repair."""
import copy
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from plugin_manager import PluginManager
from plugins.deepseek import plugin as deepseek
from plugins.gemini import plugin as gemini
from scriptneko.sdk import PluginError
from test_plugins import MemoryConfig
from test_provider_plugins import REQUEST
from plugin_admin_helpers import administration


class ProviderSettingsUpgradeTests(unittest.TestCase):
    def manager(self, pid, values):
        config = MemoryConfig(SECRET_KEY='synthetic-only', PLUGINS={pid: {'settings': copy.deepcopy(values)}})
        manager = PluginManager(config_getter=lambda: config)
        self.addCleanup(manager.shutdown)
        return config, manager

    def test_gemini_migration_persists_once_and_projects_snapshot_without_rewriting_it(self):
        old = {'api_key': 'synthetic-secret', 'model': 'selected-model', 'temperature': 0.3,
               'top_p': 0.8, 'max_output_tokens': 123}
        config, manager = self.manager('gemini', old)
        snapshot = config.get_all()
        before = copy.deepcopy(snapshot)
        values = manager.settings('gemini')
        self.assertEqual(values, {'api_key': 'synthetic-secret', 'model': 'selected-model', 'max_output_tokens': 123})
        self.assertEqual(config['PLUGINS']['gemini']['settings_version'], 1)
        with patch.object(manager.load('gemini'), 'settings_migration', side_effect=AssertionError('Unexpected repeated migration')):
            self.assertEqual(manager.settings('gemini'), values)
        self.assertEqual(manager.settings('gemini', snapshot), values)
        self.assertEqual(snapshot, before)
        reopened = PluginManager(config_getter=lambda: config)
        self.addCleanup(reopened.shutdown)
        self.assertEqual(reopened.settings('gemini'), values)

    def test_deepseek_migration_keeps_legal_budget_zero_and_secrets(self):
        for limit in (0, 1, 393216):
            with self.subTest(limit=limit):
                old = {'api_key': ['synthetic-secret'], 'model': 'selected-model', 'max_output_tokens': limit}
                config, manager = self.manager('deepseek', old)
                values = manager.settings('deepseek')
                self.assertEqual(config['PLUGINS']['deepseek']['settings'], old)
                self.assertEqual(config['PLUGINS']['deepseek']['settings_version'], 1)
                self.assertEqual(values['max_output_tokens'], limit)

    def test_invalid_old_budgets_never_dispatch_or_silently_change_configuration(self):
        for pid, module, limit in [('deepseek', deepseek, 500000), ('gemini', gemini, 65537)]:
            with self.subTest(pid=pid):
                old = {'api_key': ['synthetic-secret'] if pid == 'deepseek' else 'synthetic-secret',
                       'model': 'selected-model', 'max_output_tokens': limit}
                config, manager = self.manager(pid, old)
                original = config.get_all()
                with patch.object(deepseek.requests, 'post') as post, patch('google.genai.Client') as client:
                    with self.assertRaises(PluginError):
                        manager.settings(pid)
                    self.assertEqual(config.get_all(), original)
                    with self.assertRaises(PluginError) as error:
                        module.generate(REQUEST, old)
                    self.assertEqual(error.exception.code, 'input')
                    post.assert_not_called()
                    client.assert_not_called()

    def test_disabled_correction_then_restart_migrates_without_losing_secret(self):
        for pid, old in [('deepseek', {'api_key': ['synthetic-secret'], 'max_output_tokens': 500000}),
                         ('gemini', {'api_key': 'synthetic-secret', 'max_output_tokens': 100000,
                                     'temperature': 0.3, 'top_p': 0.8})]:
            with self.subTest(pid=pid):
                config, manager = self.manager(pid, old)
                service = administration(manager, config)
                rows = service.read(1, None, None)['plugins']
                row = next(row for row in rows if row['id'] == pid)
                result = service.update((1, None, None), pid, {
                    'revision': row['revision'], 'operation_id': uuid4().hex,
                    'values': {'enabled': False, 'settings': {'max_output_tokens': 8192}}})
                self.assertTrue(result['success'])
                self.assertEqual(config['PLUGINS'][pid]['settings']['api_key'], old['api_key'])
                reopened = PluginManager(config_getter=lambda: config)
                self.addCleanup(reopened.shutdown)
                # Loading the corrected disabled plugin is the enable preparation.
                reopened.load(pid)
                self.assertEqual(config['PLUGINS'][pid]['settings_version'], 1)
                self.assertEqual(config['PLUGINS'][pid]['settings']['api_key'], old['api_key'])
                self.assertFalse({'temperature', 'top_p'} & config['PLUGINS'][pid]['settings'].keys())

    def test_deepseek_budget_payload_and_invalid_boundary_have_no_network_side_effect(self):
        response = Mock(status_code=200)
        response.json.return_value = {'choices': [{'finish_reason': 'stop', 'message': {'content': '1::ok'}}]}
        for thinking in (False, True):
            for limit in (0, 1, 393216):
                with self.subTest(thinking=thinking, limit=limit), patch.object(deepseek.requests, 'post', return_value=response) as post:
                    deepseek.generate(REQUEST, {'api_key': ['synthetic-only'], 'model': 'deepseek-flash',
                                               'thinking_enabled': thinking, 'max_output_tokens': limit})
                    payload = post.call_args.kwargs['json']
                    self.assertEqual(payload.get('max_tokens'), limit or None)
                    self.assertEqual('max_tokens' in payload, limit != 0)
        for invalid in (-1, 393217, True, 1.5):
            with patch.object(deepseek.requests, 'post') as post, self.assertRaises(PluginError):
                deepseek.generate(REQUEST, {'api_key': ['synthetic-only'], 'model': 'deepseek-flash', 'max_output_tokens': invalid})
            post.assert_not_called()

    def test_failed_migration_publication_preserves_original_settings(self):
        old = {'api_key': 'synthetic-secret', 'temperature': 0.2, 'top_p': 0.8}
        config, manager = self.manager('gemini', old)
        original = config.get_all()
        with patch.object(config, 'update', return_value=False), self.assertRaises(PluginError):
            manager.load('gemini')
        self.assertEqual(config.get_all(), original)

    def test_gemini_budget_boundaries_reach_sdk_and_invalid_values_do_not_construct_client(self):
        from google import genai
        from unittest.mock import MagicMock
        response = genai.types.GenerateContentResponse(candidates=[genai.types.Candidate(
            finish_reason='STOP', content=genai.types.Content(parts=[genai.types.Part(text='1::ok')]))])
        client = MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value = response
        for limit in (1, 65536):
            with self.subTest(limit=limit), patch.object(genai, 'Client', return_value=client):
                gemini.generate(REQUEST, {'api_key': 'synthetic-only', 'model': 'gemini-3.8-flash', 'max_output_tokens': limit})
                self.assertEqual(client.models.generate_content.call_args.kwargs['config'].max_output_tokens, limit)
        for invalid in (0, 65537, True, 1.5):
            with patch.object(genai, 'Client') as constructor, self.assertRaises(PluginError):
                gemini.generate(REQUEST, {'api_key': 'synthetic-only', 'model': 'gemini-3.8-flash', 'max_output_tokens': invalid})
            constructor.assert_not_called()
