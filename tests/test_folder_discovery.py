"""Ordinary folder import can discover shipped games from an empty config."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
from scriptneko.adapters.folder_discovery import _index, bundled_profiles
from scriptneko.services.accounts import AccountError
from scriptneko.sdk import PluginError

URL = '/api/v1/game-assets/profiles'
GAME = 'profile_higurashi_hou_plus_compiled:en-native-interface-v2'
CODEC = 'vn_mgscript'
NATSUME = 'profile_natsume:steam-windows-ja'
PREVIEW = 'profile_summer_pockets_rb:cz-script-preview-1-4-2-1'
EARLIER = 'profile_baldr_sky:windows-steam-en-dialogue-graphics-mek-all-movie-windows-v5'
LATER = 'profile_baldr_sky:windows-steam-en-verified-movie-brackets-v6'
ENABLE = {'profile_id': GAME, 'profile_version': '1.1.0'}
REQUIRED = {'profile_higurashi_hou_plus_compiled', CODEC, 'resource_loose_raster'}


class FolderDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = cls.enterClassContext(fixture.application_fixture())
        cls.runtime = cls.app.extensions['scriptneko']
        cls.before = {k: cls.runtime.config.get(k, {}) for k in ('PLUGINS', 'PLUGIN_ADMIN_STATE')}

    def setUp(self):
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.addCleanup(self.runtime.config.update, self.before)

    def check_contract(self, endpoint, value):
        path = Path(__file__).resolve().parents[1] / 'schemas/game-assets.openapi.json'
        spec = json.loads(path.read_bytes())
        response = spec['paths'][URL + endpoint]['post']['responses']['200']
        schema = response['content']['application/json']['schema']
        Draft202012Validator(schema | {'components': spec['components']}).validate(value)

    def test_scanning_only_reads_data_and_returns_pinned_sources(self):
        with patch.object(self.runtime.plugins, 'load', side_effect=AssertionError('unexpected plugin execution')):
            anchors = self.client.get(URL + '?discover=1').json['items']
            game = next(item for item in anchors if item['profile_id'] == GAME)
            self.assertEqual(game, {'profile_id': GAME, 'version': '1.1.0',
                                    'anchor': 'HigurashiEp10_Data/StreamingAssets/Data/tips.txt'})
            self.assertEqual(len(anchors), len(_index()[0]))
            response = self.client.post(URL + '/candidates', json={'profile_ids': [GAME, NATSUME]})
            self.assertEqual(response.status_code, 200, response.json.get('error'))
            self.check_contract('/candidates', response.json)
            items = {item['profile_id']: item for item in response.json['items']}
            self.assertEqual(len(items[GAME]['sources']), 1616)
            self.assertTrue(items[GAME]['auto_enable'])
            self.assertEqual(items[GAME]['import_kinds'], ['dialogue', 'image'])
            self.assertEqual(len(items[NATSUME]['sources'][0]['files']), 161)
            self.assertNotIn('config', items[NATSUME]['sources'][0]['package'])
            self.assertEqual(set(items[GAME]['sources'][0]), {'name', 'sha256'})
        self.assertEqual(self.runtime.config.get('PLUGINS'), self.before['PLUGINS'])

    def test_activation_is_scoped_atomic_and_idempotent(self):
        manager = self.runtime.plugins
        with patch.object(manager, 'load', side_effect=[None, PluginError('fixture setup failure')]):
            self.assertEqual(self.client.post(URL + '/activate', json=ENABLE).status_code, 409)
        self.assertEqual(self.runtime.config.get('PLUGINS'), self.before['PLUGINS'])
        response = self.client.post(URL + '/activate', json=ENABLE)
        self.assertEqual(response.status_code, 200, response.json.get('error'))
        self.check_contract('/activate', response.json)
        item = next(p for p in response.json['items'] if p['profile_id'] == GAME)
        self.assertEqual(item['import_kinds'], ['dialogue', 'image'])
        self.assertTrue(item['availability']['read'] and item['availability']['write'])
        self.assertEqual(set(self.runtime.config.get('PLUGINS')) - set(self.before['PLUGINS']), REQUIRED)
        receipts = self.runtime.config.get('PLUGIN_ADMIN_STATE')
        self.assertTrue(REQUIRED <= receipts.keys())
        self.assertEqual(self.client.post(URL + '/activate', json=ENABLE).status_code, 200)
        self.assertEqual(self.runtime.config.get('PLUGIN_ADMIN_STATE'), receipts)

    def test_preview_remains_read_only_and_never_activates(self):
        manager = self.runtime.plugins
        body = {'profile_id': PREVIEW, 'profile_version': '1.0.0'}
        with patch.object(manager, 'load', side_effect=AssertionError('preview must not load a plugin')):
            result = self.client.post(URL + '/candidates', json={'profile_ids': [PREVIEW]})
            self.assertEqual(result.status_code, 200)
            self.check_contract('/candidates', result.json)
            item, = result.json['items']
            self.assertFalse(item['auto_enable'])
            self.assertEqual(item['availability'], {'read': True, 'write': False, 'reason': 'read_only'})
            self.assertEqual(bundled_profiles(manager, [PREVIEW]), ())
            self.assertEqual(self.client.post(URL + '/activate', json=body).status_code, 409)
        self.assertEqual({k: self.runtime.config.get(k, {}) for k in self.before}, self.before)

    def test_preflight_validates_live_codecs_before_publishing_any_receipt(self):
        for reason in ('read_only', 'version'):
            def refuse(*_):
                self.assertEqual({k: self.runtime.config.get(k, {}) for k in self.before}, self.before)
                self.assertTrue(all(not self.runtime.plugins.enabled(pid) for pid in REQUIRED))
                return {'read': reason == 'read_only', 'write': False, 'reason': reason}

            with self.subTest(reason=reason), patch('scriptneko.game_assets.workspace.profile_capabilities',
                                                    side_effect=refuse) as check:
                self.assertEqual(self.client.post(URL + '/activate', json=ENABLE).status_code, 409)
                check.assert_called_once()
            self.assertEqual({k: self.runtime.config.get(k, {}) for k in self.before}, self.before)

    def test_lost_admin_authority_cancels_the_prepared_activation(self):
        service = self.runtime.plugin_administration
        with patch.object(service, '_authorize', side_effect=[None, AccountError('forbidden', 'Admin revoked')]):
            response = self.client.post(URL + '/activate', json=ENABLE)
        self.assertEqual(response.status_code, 403)
        self.assertEqual({k: self.runtime.config.get(k, {}) for k in self.before}, self.before)

    def test_same_root_successors_only_and_no_resolution_side_effects(self):
        groups = [[EARLIER, LATER], [EARLIER, GAME], [LATER, EARLIER], [NATSUME, GAME]]
        manager = self.runtime.plugins
        with patch.object(manager, 'load', side_effect=AssertionError('resolution executed plugin code')):
            response = self.client.post(URL + '/resolve', json={'groups': groups})
            self.assertEqual(response.status_code, 200)
            self.check_contract('/resolve', response.json)
            self.assertEqual(response.json, {'success': True, 'suppressed': [[EARLIER], [], [EARLIER], []]})
            ids = [NATSUME, EARLIER, GAME, LATER]
            self.assertEqual([p.profile_id for p in bundled_profiles(manager, ids)], ids)
            with self.assertRaises(InterruptedError):
                bundled_profiles(manager, ids, check=lambda: (_ for _ in ()).throw(InterruptedError()))
        self.assertEqual({k: self.runtime.config.get(k, {}) for k in self.before}, self.before)

    def test_do_not_override_explicit_disablement_or_use_untrusted_code(self):
        record = self.runtime.plugins.records[CODEC]
        with patch.dict(record, installed=True):
            self.assertEqual(self.client.post(URL + '/activate', json=ENABLE).status_code, 409)
            item, = self.client.post(URL + '/candidates', json={'profile_ids': [GAME]}).json['items']
            self.assertEqual(item['availability']['reason'], 'unavailable')
        pins = _index()[1][CODEC]['files']
        with patch.dict(pins, {'plugin.py': '0' * 64}):
            self.assertEqual(self.client.post(URL + '/activate', json=ENABLE).status_code, 409)
        disabled = {**self.before['PLUGINS'], CODEC: {'enabled': False}}
        self.runtime.config.update({'PLUGINS': disabled})
        item, = self.client.post(URL + '/candidates', json={'profile_ids': [GAME]}).json['items']
        self.assertEqual(item['availability'], {'read': False, 'write': False, 'reason': 'disabled'})
        self.assertFalse(item['auto_enable'])
        self.assertEqual(bundled_profiles(self.runtime.plugins, [GAME]), ())
        self.assertEqual(self.client.post(URL + '/activate', json=ENABLE).status_code, 409)
        self.assertEqual(self.runtime.config.get('PLUGINS'), disabled)

    def test_reject_bad_requests_and_non_admin(self):
        for groups in ([], [GAME], [[GAME]], [[GAME, GAME]], [[None, NATSUME]], [[GAME, 'other:user']],
                       [[GAME, NATSUME]] * 257, [[GAME, NATSUME] * 2049]):
            self.assertEqual(self.client.post(URL + '/resolve', json={'groups': groups}).status_code, 400)
        valid = {'groups': [[GAME, NATSUME]]}
        self.assertEqual(self.client.post(URL + '/resolve', json=valid | {'path': 'invalid'}).status_code, 400)
        for values in ([], [GAME, GAME], [None], ['other:user'], [GAME] * 257):
            self.assertEqual(self.client.post(URL + '/candidates', json={'profile_ids': values}).status_code, 400)
        for values in (ENABLE | {'plugins': ['deepseek']}, {}, {'profile_id': GAME}, ENABLE | {'profile_id': []}):
            self.assertEqual(self.client.post(URL + '/activate', json=values).status_code, 400)
        self.assertEqual(self.client.post(URL + '/activate', json=ENABLE | {'profile_version': '1.0.0'}).status_code, 409)
        self.assertEqual(self.client.get(URL + '?discover=1&discover=1').status_code, 400)
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertEqual(member.get(URL + '?discover=1').status_code, 403)
        self.assertEqual(member.post(URL + '/resolve', json=valid).status_code, 403)
        self.assertEqual(member.post(URL + '/candidates', json={'profile_ids': [GAME]}).status_code, 403)
        self.assertEqual(member.post(URL + '/activate', json=ENABLE).status_code, 403)
        self.assertEqual(self.runtime.config.get('PLUGINS'), self.before['PLUGINS'])
