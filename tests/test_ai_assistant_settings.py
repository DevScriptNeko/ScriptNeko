"""Independent private assistant switch; no external calls or live data."""
from uuid import uuid4
from unittest.mock import patch
import test_plugin_app as fixture
from scriptneko.bootstrap.configuration import validate_current

BASE = '/api/v1/settings/global'


class AssistantSettingsTests(fixture.AppTestCase):
    def test_independent_switch_and_receipt_preserve_mcp_and_provider_configuration(self):
        runtime = fixture.application._get_current_object()
        client = runtime.app.test_client()
        fixture.authenticate(client)
        before = client.get(BASE).json
        self.assertIs(before['values']['AI_CHAT_ENABLED'], False)
        plugins = runtime.config.get('PLUGINS')
        command = dict(revision=before['revision'], operation_id=uuid4().hex,
                       values={'AI_CHAT_ENABLED': True})
        changed = client.patch(BASE, json=command)
        self.assertEqual(changed.status_code, 200, changed.json)
        self.assertIs(changed.json['values']['AI_CHAT_ENABLED'], True)
        self.assertEqual(changed.json['values']['MCP'], before['values']['MCP'])
        self.assertEqual(runtime.config.get('PLUGINS'), plugins)
        replay = client.patch(BASE, json=command)
        self.assertTrue(replay.json['replayed'])
        self.assertEqual(changed.json['revision'], replay.json['revision'])
        current = dict(revision=replay.json['revision'], operation_id=uuid4().hex,
                       values={'AI_CHAT_ENABLED': False})
        self.assertEqual(client.patch(BASE, json=current).status_code, 200)
        self.assertIs(runtime.config.get('AI_CHAT_ENABLED'), False)

    def test_strict_boolean_and_bootstrap_fail_closed_without_exposing_value(self):
        runtime = fixture.application._get_current_object()
        client = runtime.app.test_client()
        fixture.authenticate(client)
        before = client.get(BASE).json
        for value in ('true', 1, {}, None):
            result = client.patch(BASE, json=dict(revision=before['revision'],
                operation_id=uuid4().hex, values={'AI_CHAT_ENABLED':value}))
            self.assertEqual(result.status_code, 400, result.json)
        config = runtime.config.get_all()
        config['AI_CHAT_ENABLED'] = 'synthetic-secret-value'
        with self.assertRaises(ValueError) as caught:
            validate_current(config)
        self.assertNotIn('synthetic-secret-value', str(caught.exception))

    def test_chat_defaults_are_conditional_persistent_and_independent_of_translation_plugin(self):
        runtime = fixture.application._get_current_object()
        client = runtime.app.test_client()
        fixture.authenticate(client)
        pid, _ = fixture.document('Fixture', 'chat-defaults.json')
        before = client.get(BASE).json
        plugins = runtime.config.get('PLUGINS')
        selection = dict(provider='community-chat', model='chat-model-test')
        command = dict(revision=before['revision'], operation_id=uuid4().hex,
                       values={'AI_CHAT_DEFAULTS': selection})
        result = client.patch(BASE, json=command)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json['values']['AI_CHAT_DEFAULTS'], selection)
        self.assertEqual(runtime.config.get('PLUGINS'), plugins)
        self.assertEqual(client.get('/api/v1/projects/'+pid+'/ai-assistant/config').json['defaults'], selection)
        from config import Config
        self.assertEqual(Config(runtime.config.path).get('AI_CHAT_DEFAULTS'), selection)
        self.assertTrue(client.patch(BASE, json=command).json['replayed'])

    def test_defaults_reject_malformed_selection_and_bootstrap_never_echoes_model(self):
        runtime = fixture.application._get_current_object()
        client = runtime.app.test_client()
        fixture.authenticate(client)
        before = client.get(BASE).json
        for selection in [None, {}, dict(provider='',model='orphan'), dict(provider='../plugin',model=''),
                          dict(provider='valid',model='x'*201), dict(provider='valid',model='bad\nmodel'),
                          dict(provider='valid',model='',api_key='synthetic-secret')]:
            result = client.patch(BASE, json=dict(revision=before['revision'], operation_id=uuid4().hex,
                                  values={'AI_CHAT_DEFAULTS': selection}))
            self.assertEqual(result.status_code, 400, result.json)
        config = runtime.config.get_all()
        config['AI_CHAT_DEFAULTS'] = dict(provider='',model='synthetic-secret')
        with self.assertRaises(ValueError) as caught:
            validate_current(config)
        self.assertNotIn('synthetic-secret', str(caught.exception))

    def test_provider_catalog_is_administrator_only_and_contains_public_capabilities(self):
        runtime = fixture.application._get_current_object()
        provider = dict(id='fake-provider',name='Fake provider',model_default='model-test',
                        model_editable=True,output_token_limit=True,image_input=None)
        guest = runtime.app.test_client()
        member = runtime.app.test_client(); fixture.authenticate(member, admin=False)
        admin = runtime.app.test_client(); fixture.authenticate(admin)
        with patch.object(runtime.ai_assistant_provider,'describe',return_value=[provider]) as describe:
            self.assertEqual(guest.get(BASE+'/ai-chat/providers').status_code,401)
            self.assertEqual(member.get(BASE+'/ai-chat/providers').status_code,403)
            describe.assert_not_called()
            response = admin.get(BASE+'/ai-chat/providers')
            self.assertEqual(response.status_code,200,response.json)
            self.assertEqual(response.json,dict(success=True,providers=[provider]))
            import json
            from jsonschema import Draft202012Validator
            spec = json.loads((fixture.ROOT/'schemas/global-settings.openapi.json').read_text(encoding='utf-8'))
            Draft202012Validator({'$ref':'#/components/schemas/AiChatProviders','components':spec['components']}).validate(response.json)
            self.assertEqual(response.headers['Cache-Control'],'no-store')
            self.assertEqual(admin.get(BASE+'/ai-chat/providers?url=http://example.com').status_code,400)
            self.assertEqual(describe.call_count,1)
