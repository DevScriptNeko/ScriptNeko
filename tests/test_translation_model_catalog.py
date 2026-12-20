"""Visible model suggestions, manual overrides and offline provider dispatch."""
from unittest import TestCase
from unittest.mock import patch, MagicMock, Mock
from google import genai
from plugin_manager import PluginManager
from scriptneko.adapters.provider_snapshots import ProviderSnapshots, translation_models
from scriptneko.adapters.plugin_administration import PluginAdministrationAdapter
from plugins.openai import plugin as openai
from plugins.gemini import plugin as gemini
from plugins.deepseek import plugin as deepseek
from test_plugins import MemoryConfig
from test_provider_plugins import REQUEST


class TranslationModelCatalogTests(TestCase):
    def setUp(self):
        self.cfg = MemoryConfig(SECRET_KEY='test-only', PLUGINS={
            'openai': {'settings': {'model': 'account-private-choice', 'api_key': 'synthetic-only'}}})
        self.manager = PluginManager(config_getter=lambda: self.cfg)
        self.addCleanup(self.manager.shutdown)
        self.snapshots = ProviderSnapshots(self.manager, self.cfg)
        self.catalog = {r['id']: r for r in self.snapshots.describe()}

    def test_suggestions_do_not_replace_settings_or_expose_credentials(self):
        rows = PluginAdministrationAdapter(self.manager, self.cfg).catalog()['plugins']
        self.assertNotIn('synthetic-only', repr(rows) + repr(self.catalog))
        for pid in ('openai', 'gemini', 'deepseek'):
            plugin = next(x for x in rows if x['id'] == pid)
            values = plugin['fields']['model']['suggestions']
            self.assertEqual(values, self.catalog[pid]['model_suggestions'])
            self.assertIn(plugin['fields']['model']['default'], values)
            self.assertEqual(len(values), len(set(values)))
            self.assertNotIn('suggestions', plugin['fields']['api_key'])
            self.assertNotIn('suggestions', plugin['fields'].get('image_model', {}))
        self.assertEqual(self.catalog['openai']['model_default'], 'account-private-choice')
        snap = self.snapshots.snapshot('openai', self.cfg.get_all(), 'custom-model-id')
        self.assertEqual(snap['model'], 'custom-model-id')
        self.assertNotIn('model_suggestions', snap['settings'])
        self.assertEqual(self.manager.settings('openai')['model'], 'account-private-choice')

    def test_invalid_or_legacy_extension_is_ignored(self):
        base = {'capabilities': ['translation'], 'settings': {'model': {'type': 'string'}}}
        for values in (None, 'abc', ['first', {}], ['<script>'], ['a' * 129], ['x'] * 33):
            self.assertEqual(translation_models(base | {'x-translation-models': values}), [])
        self.assertEqual(translation_models(base), [])
        self.assertEqual(translation_models(base | {'x-translation-models': ['a','b','a']}), ['a','b'])

    def test_text_dispatch_and_image_capabilities(self):
        answer = Mock(status_code=200)
        answer.json.return_value = {'status': 'completed', 'output': [{'type': 'message',
            'content': [{'type': 'output_text', 'text': '1::ok'}]}], 'usage': {'total_tokens': 1}}
        self.assertIn('gpt-6.3-astra', self.catalog['openai']['model_suggestions'])
        for name in self.catalog['openai']['model_suggestions']:
            with patch.object(openai.requests, 'post', return_value=answer) as post:
                openai.generate(REQUEST, dict(model=name, api_key='synthetic', temperature=0.4))
                payload = post.call_args.kwargs['json']
                self.assertEqual(payload['model'], name)
                self.assertEqual('temperature' in payload, not name.startswith('gpt-6'))
                self.assertIsNotNone(openai.image_input(name))
        client = MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value = genai.types.GenerateContentResponse(
            candidates=[genai.types.Candidate(finish_reason='STOP',
                content=genai.types.Content(parts=[genai.types.Part(text='1::ok')]))])
        self.assertIn('gemini-4-carbon', self.catalog['gemini']['model_suggestions'])
        for name in self.catalog['gemini']['model_suggestions']:
            with patch.object(genai, 'Client', return_value=client):
                gemini.generate(REQUEST, dict(model=name, api_key='synthetic'))
                self.assertEqual(client.models.generate_content.call_args.kwargs['model'], name)
                self.assertIsNotNone(gemini.image_input(name))
        answer.json.return_value = {'choices':[{'finish_reason':'stop','message':{'content':'1::ok'}}]}
        self.assertIn('deepseek-v4-pro', self.catalog['deepseek']['model_suggestions'])
        for name in self.catalog['deepseek']['model_suggestions']:
            with patch.object(deepseek.requests,'post',return_value=answer) as post:
                deepseek.generate(REQUEST, dict(model=name, api_key=['synthetic']))
                self.assertEqual(post.call_args.kwargs['json']['model'], name)
