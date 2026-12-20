"""Remote MCP identity is explicit, conditional and never derived from headers."""
from copy import deepcopy
import tempfile
import unittest
from uuid import uuid4

from config import Config
from scriptneko.adapters.global_settings_store import GlobalSettingsStore
from scriptneko.services.mcp_configuration import DEFAULT_MCP, validate_mcp
from scriptneko.services.projects import ProjectError


class McpConfigurationTests(unittest.TestCase):
    def test_disabled_default_and_public_origin(self):
        validate_mcp(deepcopy(DEFAULT_MCP))
        validate_mcp(dict(deepcopy(DEFAULT_MCP), enabled=True, public_url='https://workspace.example.com'))

    def test_rejects_unsafe_origins_and_unknown_fields(self):
        for url in ('', 'http://workspace.example.com', 'https://localhost', 'https://127.0.0.1',
                    'https://192.168.1.1', 'https://workspace.example.com/mcp',
                    'https://workspace.example.com/', 'https://workspace.example.com?issuer=a',
                    'https://WORKSPACE.example.com', 'https://workspace.example.com:0',
                    'https://user@workspace.example.com', 'https://workspace.example.com#issuer',
                    'https://workspace.example.com\\@evil.example.com', 'https://workspace.example.com:443',
                    'https://workspace.example.com\n', 'https://workspace.example.com.'):
            with self.subTest(url=url), self.assertRaises(ProjectError):
                validate_mcp(dict(deepcopy(DEFAULT_MCP), enabled=True, public_url=url))
        with self.assertRaises(ProjectError):
            validate_mcp(dict(deepcopy(DEFAULT_MCP), epoch='client-chosen'))

    def test_client_policy_is_bounded_and_exact(self):
        for values in ([], ['http://example.com/callback'], ['https://example.com/callback'] * 2,
                       ['https://example.com/' + str(i) for i in range(21)],
                       ['https://example.com/callback#fragment'], ['https://10.0.0.1/callback']):
            with self.subTest(values=values), self.assertRaises(ProjectError):
                validate_mcp(dict(deepcopy(DEFAULT_MCP), allowed_redirect_uris=values))

    def test_epoch_rotates_on_policy_change_but_not_replay_or_other_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Config(directory + '/config.json')
            store = GlobalSettingsStore(config)
            initial = config.get('MCP_EPOCH')
            command = dict(revision=store.read()['revision'], operation_id=uuid4().hex,
                           values={'MCP': dict(deepcopy(DEFAULT_MCP), enabled=True,
                                               public_url='https://workspace.example.com')})
            store.execute(1, command)
            enabled = config.get('MCP_EPOCH')
            self.assertNotEqual(initial, enabled)
            self.assertTrue(store.execute(1, command)['replayed'])
            self.assertEqual(enabled, config.get('MCP_EPOCH'))
            store.execute(1, dict(revision=store.read()['revision'], operation_id=uuid4().hex, values={'MAX_RETRIES': 0}))
            self.assertEqual(enabled, config.get('MCP_EPOCH'))
            changed = dict(deepcopy(DEFAULT_MCP), public_url='https://workspace.example.com')
            store.execute(1, dict(revision=store.read()['revision'], operation_id=uuid4().hex, values={'MCP': changed}))
            self.assertNotEqual(enabled, config.get('MCP_EPOCH'))
            self.assertNotIn('epoch', store.read()['values']['MCP'])
            self.assertNotIn('MCP_EPOCH', store.read()['values'])
            self.assertEqual(config.get('MCP_EPOCH'), Config(config.path).get('MCP_EPOCH'))
