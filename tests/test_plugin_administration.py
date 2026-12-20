"""Real local/team administration, conflicts, revocation and durable receipts."""
import copy
import json
from unittest.mock import Mock, patch
from uuid import uuid4

import test_plugin_app as fixture
from config import Config
from plugin_manager import PluginManager
from scriptneko.adapters.plugin_administration import PluginAdministrationAdapter, STATE
from scriptneko.services.plugin_administration import PluginAdministration, DEFAULT


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)

    def command(self, values, resource='deepseek'):
        data = self.client.get('/api/v1/settings/plugins').json
        revision = data['default_revision'] if resource == DEFAULT else next(p['revision'] for p in data['plugins'] if p['id'] == resource)
        return dict(revision=revision, operation_id=uuid4().hex, values=values)

    def send(self, command, resource='deepseek'):
        return self.client.post('/api/v1/settings/translation-provider' if resource == DEFAULT else '/api/v1/settings/plugins/' + resource, json=command)

    def test_revocation_during_callback_prevents_publication(self):
        fixture.data().account_role(2, 'admin')
        command = self.command({'settings': {'model': 'must-not-publish'}})
        before = self.runtime.config.get_all()
        self.runtime.plugins.load('deepseek').settings_validator = lambda *_: fixture.data().active(1, False)
        response = self.send(command)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(before, self.runtime.config.get_all())

    def test_role_demotion_during_callback_prevents_publication(self):
        fixture.data().account_role(2, 'admin')
        command = self.command({'settings': {'model': 'must-not-publish'}})
        before = self.runtime.config.get_all()
        self.runtime.plugins.load('deepseek').settings_validator = lambda *_: fixture.data().account_role(1, 'translator')
        self.assertEqual(self.send(command).status_code, 403)
        self.assertEqual(before, self.runtime.config.get_all())

    def test_stale_form_conflicts_and_unrelated_plugin_keeps_its_revision(self):
        first = self.command({'settings': {'model': 'first-model'}})
        stale = self.command({'settings': {'model': 'old-model', 'temperature': .7}})
        other = self.command({'settings': {'model': 'other-model'}}, 'openai')
        self.assertEqual(self.send(first).status_code, 200)
        self.assertEqual(self.send(stale).status_code, 409)
        self.assertEqual(self.runtime.plugins.settings('deepseek')['model'], 'first-model')
        self.assertEqual(self.send(other, 'openai').status_code, 200)

    def test_receipt_survives_reopen_without_revalidating_or_exposing_secrets(self):
        secret = 'fixture-private-api-key'
        command = self.command({'settings': {'api_key': [secret], 'model': 'saved'}})
        validator = self.runtime.plugins.load('deepseek').settings_validator = Mock()
        result = self.send(command)
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json['replayed'])
        retry = self.send(command)
        self.assertEqual(retry.status_code, 200)
        self.assertTrue(retry.json['replayed'])
        validator.assert_called_once()
        config = Config(self.runtime.paths.config)
        manager = PluginManager(config_getter=lambda: config)
        self.addCleanup(manager.shutdown)
        service = PluginAdministration(PluginAdministrationAdapter(manager, config), self.runtime.self_account)
        with self.client.session_transaction() as session:
            identity = (session['user_id'], session['auth_stamp'], session['auth_session'])
        reopened = service.update(identity, 'deepseek', command)
        self.assertTrue(reopened['replayed'])
        self.assertEqual(reopened['revision'], result.json['revision'])
        self.assertNotIn(secret, json.dumps(config.get(STATE)))
        self.assertNotIn(secret, self.client.get('/api/v1/settings/plugins').text)
        self.assertNotIn(secret, retry.text)
        changed = copy.deepcopy(command)
        changed['values']['settings']['model'] = 'different'
        self.assertEqual(self.send(changed).status_code, 409)

    def test_failed_save_preserves_values_and_receipt_and_does_not_cleanup(self):
        resource = 'cloudflare_quick_tunnel'
        command = self.command({'enabled': False}, resource)
        cleanup = self.runtime.plugins.load(resource).shutdown = Mock()
        before = self.runtime.config.get_all()
        with patch.object(self.runtime.config, 'save', return_value=False):
            self.assertEqual(self.send(command, resource).status_code, 503)
        self.assertEqual(before, self.runtime.config.get_all())
        cleanup.assert_not_called()
        self.assertEqual(self.send(command, resource).status_code, 200)
        self.assertEqual(self.send(command, resource).status_code, 200)
        cleanup.assert_called_once()

    def test_default_provider_conflict_replay_and_live_enable_check(self):
        command = self.command({'provider': 'openai'}, DEFAULT)
        stale = self.command({'provider': 'deepseek'}, DEFAULT)
        self.assertEqual(self.send(command, DEFAULT).status_code, 200)
        self.assertTrue(self.send(command, DEFAULT).json['replayed'])
        self.assertEqual(self.send(stale, DEFAULT).status_code, 409)
        command = self.command({'provider': 'deepseek'}, DEFAULT)
        self.assertEqual(self.send(self.command({'enabled': False})).status_code, 200)
        self.assertEqual(self.send(command, DEFAULT).status_code, 400)

    def test_strict_commands_and_damaged_receipt_fail_closed(self):
        for command in ({'settings': {}}, self.command({'unknown': True}),
                        {**self.command({'enabled': True}), 'operation_id': 'short'}):
            self.assertEqual(self.send(command).status_code, 400)
        command = self.command({'enabled': False})
        self.runtime.config.update({STATE: {'deepseek': {'broken': True}}})
        self.assertEqual(self.send(command).status_code, 503)

    def test_limits_reject_before_plugin_callback(self):
        command = self.command({'settings': {'model': 'x' * (1024 * 1024)}})
        before = self.runtime.config.get_all()
        with patch.object(self.runtime.plugin_administration.port, 'prepare') as prepare:
            self.assertEqual(self.send(command).status_code, 413)
            command['values']['settings']['model'] *= 3
            self.assertEqual(self.send(command).status_code, 413)
        prepare.assert_not_called()
        self.assertEqual(before, self.runtime.config.get_all())

    def test_old_receipt_cannot_repeat_after_later_settings_change(self):
        command = self.command({'settings': {'model': 'first'}})
        self.assertEqual(self.send(command).status_code, 200)
        later = self.command({'settings': {'model': 'second'}})
        self.assertEqual(self.send(later).status_code, 200)
        validator = self.runtime.plugins.load('deepseek').settings_validator = Mock()
        self.assertEqual(self.send(command).status_code, 409)
        validator.assert_not_called()
        self.assertEqual(self.runtime.plugins.settings('deepseek')['model'], 'second')

    def test_pre_upgrade_receipt_is_preserved_but_cannot_replay_a_stale_contract(self):
        # Simulate a receipt issued against the former manifest/digest. Its
        # identity must remain occupied; never silently repeat the old command.
        command = self.command({'settings': {'model': 'saved-before-upgrade'}})
        self.assertEqual(self.send(command).status_code, 200)
        data = self.runtime.config.get_all()
        data.pop('CONFIG_SCHEMA_VERSION')
        data['DEEPSEEK_API_KEY'] = ['historical-secret']
        data[STATE]['deepseek']['receipt']['revision'] = 'f' * 64
        self.runtime.paths.config.write_text(json.dumps(data), encoding='utf-8')
        migrated = Config(self.runtime.paths.config)
        self.assertEqual(migrated.get(STATE), data[STATE])
        manager = PluginManager(config_getter=lambda: migrated)
        self.addCleanup(manager.shutdown)
        service = PluginAdministration(PluginAdministrationAdapter(manager, migrated), self.runtime.self_account)
        with self.client.session_transaction() as session:
            identity = (session['user_id'], session['auth_stamp'], session['auth_session'])
        from scriptneko.services.projects import ProjectError
        with self.assertRaises(ProjectError) as caught:
            service.update(identity, 'deepseek', command)
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(manager.settings('deepseek')['model'], 'saved-before-upgrade')


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
