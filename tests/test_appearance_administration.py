"""Theme commands use real authority/configuration in isolated local/team apps."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4
import test_plugin_app as fixture
from config import Config
from scriptneko.adapters.appearance_settings import AppearanceSettingsStore, STATE
from scriptneko.services import appearance_settings
from scriptneko.services.projects import ProjectError

BASE = '/api/v1/settings/appearance'


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.config = self.runtime.config
        # A distinct catalogue identity is sufficient; no user template is read.
        self.runtime.appearance.templates['fixture'] = dict(self.runtime.appearance.templates['neko'], id='fixture', name='Fixture')

    def command(self, template='fixture'):
        return dict(revision=self.client.get(BASE).json['revision'], operation_id=uuid4().hex, values={'template': template})

    def send(self, command):
        return self.client.post(BASE, json=command)

    def test_conflict_and_receipt_reopen_without_second_publication(self):
        first = self.command()
        stale = self.command('neko')
        result = self.send(first)
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json['replayed'])
        self.assertEqual(self.send(stale).status_code, 409)
        reopened = AppearanceSettingsStore(self.runtime.appearance, Config(self.config.path))
        with patch.object(reopened.config, 'save', side_effect=AssertionError('duplicate write')):
            receipt = reopened.execute(1, first)
        self.assertTrue(receipt['replayed'])
        self.assertEqual(receipt['revision'], result.json['revision'])
        altered = deepcopy(first); altered['values']['template'] = 'neko'
        self.assertEqual(self.send(altered).status_code, 409)
        self.assertEqual(self.send(self.command('neko')).status_code, 200)
        self.assertEqual(self.send(first).status_code, 409)

    def test_revocation_or_demotion_during_validation_prevents_publication(self):
        fixture.data().account_role(2, 'admin')
        validate = appearance_settings.validate
        for revoke, status in ((lambda: fixture.data().active(1, False), 401),
                               (lambda: fixture.data().account_role(1, 'translator'), 403)):
            fixture.data().active(1, True)
            fixture.data().account_role(1, 'admin')
            fixture.authenticate(self.client)
            command = self.command()
            before = self.config.get_all()
            def during_validation(value):
                validate(value)
                revoke()
            with patch.object(appearance_settings, 'validate', side_effect=during_validation):
                self.assertEqual(self.send(command).status_code, status)
            self.assertEqual(before, self.config.get_all())

    def test_access_applies_to_reads_and_receipt_replay(self):
        command = self.command()
        self.assertEqual(self.send(command).status_code, 200)
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        for client, status in ((member, 403), (self.app.test_client(), 401)):
            self.assertEqual(client.get(BASE).status_code, status)
            self.assertEqual(client.post(BASE, json=command).status_code, status)
        fixture.data().active(1, False)
        self.assertEqual(self.send(command).status_code, 401)

    def test_storage_failure_preserves_config_and_receipt_then_retry_succeeds(self):
        command = self.command()
        before = self.config.get_all()
        with patch.object(self.config, 'save', return_value=False):
            self.assertEqual(self.send(command).status_code, 503)
        self.assertEqual(before, self.config.get_all())
        self.assertEqual(self.send(command).status_code, 200)
        self.assertTrue(self.send(command).json['replayed'])

    def test_concurrent_same_revision_has_one_winner(self):
        commands = [self.command('neko'), self.command('fixture')]
        def send(command):
            try: return self.runtime.appearance_settings.store.execute(1, command)
            except ProjectError as error: return error.code
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(send, commands))
        self.assertEqual(sum(isinstance(result, dict) for result in results), 1)
        self.assertIn('conflict', results)

    def test_unrelated_config_preserved_and_catalogue_change_invalidates_revision(self):
        command = self.command()
        self.config.update({'BATCH_SIZE': 37, 'PRIVATE_FIXTURE': 'private-value', 'PLUGIN_ADMIN_STATE': {}})
        before = self.config.get_all()
        self.assertEqual(self.send(command).status_code, 200)
        for key in set(before) - {'UI_TEMPLATE', STATE}:
            self.assertEqual(before[key], self.config.get(key))
        self.assertNotIn('private-value', self.client.get(BASE).text)
        command = self.command('neko')
        self.runtime.appearance.templates['fixture']['description'] = 'Changed manifest'
        self.assertEqual(self.send(command).status_code, 409)

    def test_missing_package_falls_back_without_write_and_recovery_has_new_revision(self):
        self.config.update({'UI_TEMPLATE': 'removed'})
        before = self.config.get_all()
        data = self.client.get(BASE).json
        self.assertEqual((data['configured'], data['selected']), ('removed', 'neko'))
        self.assertEqual(before, self.config.get_all())
        self.assertEqual(self.send(self.command('removed')).status_code, 400)
        self.runtime.appearance.templates['removed'] = dict(self.runtime.appearance.templates['neko'], id='removed')
        recovered = self.client.get(BASE).json
        self.assertEqual(recovered['selected'], 'removed')
        self.assertNotEqual(data['revision'], recovered['revision'])
        self.assertEqual(before, self.config.get_all())

    def test_strict_http_commands_limits_and_corrupt_receipt(self):
        command = self.command()
        for body in ({'template': 'fixture'}, {**command, 'extra': 1},
                     {**command, 'operation_id': 'short'}, {**command, 'values': {'template': []}},
                     {**command, 'values': {'template': 'neko', 'extra': True}}):
            self.assertEqual(self.send(body).status_code, 400)
        self.assertEqual(self.client.post(BASE+'?extra=1', json=command).status_code, 400)
        self.assertEqual(self.client.get(BASE+'?extra=1').status_code, 400)
        self.assertEqual(self.client.post(BASE, json=command, headers={'X-CSRF-Token': ''}).status_code, 403)
        self.assertEqual(self.client.post(BASE, json=command, headers={'Origin': 'https://untrusted.example'}).status_code, 403)
        self.assertEqual(self.client.post(BASE, data='broken', content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post(BASE, data='{}', content_type='text/plain').status_code, 415)
        with patch.object(self.runtime.appearance_settings.store, 'execute') as execute:
            self.assertEqual(self.client.post(BASE, data=' ' * 4096 + '{}', content_type='application/json').status_code, 413)
        execute.assert_not_called()
        self.config.update({STATE: {'broken': True}})
        self.assertEqual(self.send(command).status_code, 503)
        self.assertEqual(self.client.get(BASE).status_code, 503)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
