"""Declarative profile inventory stays fast, authorized and independent of engine setup."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

import test_plugin_app as fixture


ROOT = Path(__file__).resolve().parents[1]
BASE = '/api/v1/settings/game-profiles'


class ProfileCatalogTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for pid, names in (('alpha', ['First edition', 'Second edition']), ('beta', ['Other game'])):
            folder = self.root / pid
            folder.mkdir()
            ids = [f'{pid}:game-{index}' for index in range(len(names))]
            (folder / 'plugin.json').write_text(json.dumps(dict(
                id=pid, name=pid.title() + ' engine', version='1.0.0', api_version=2,
                min_sdk='2.19.0', enabled_by_default=pid == 'alpha',
                capabilities=['archive_codecs', 'game_profiles'], archive_codecs=[pid + ':file'],
                game_profiles=ids)), encoding='utf-8')
            (folder / 'plugin.py').write_text(
                'from pathlib import Path\n'
                'from scriptneko.sdk import GameProfile, GameSource, GameAssetRule, CodecRef, SingleFileArchiveCodec\n'
                'def setup(context):\n'
                "    Path(__file__).with_name('setup-marker').write_text('executed')\n"
                f"    context.register_archive_codec(SingleFileArchiveCodec('{pid}:file'))\n"
                + ''.join(f'    context.register_game_profile(GameProfile({identity!r}, "1.0.0", {name!r}, '
                    f'"Fixture engine", "Fixture edition", (GameSource("scene.dat", CodecRef("{pid}:file", "1.0.0", {{"member_name":"scene.dat"}}), '
                    '(GameAssetRule("*", "passthrough"),)),)))\n' for identity, name in zip(ids, names)), encoding='utf-8')
            (folder / 'catalog.json').write_text(json.dumps(dict(schema_version=1, profiles=[dict(
                profile_id=identity, version='1.0.0', name=name, engine='Fixture engine',
                edition='Fixture edition') for identity, name in zip(ids, names)])), encoding='utf-8')
        app = self.enterContext(fixture.application_fixture(plugin_root=self.root))
        self.runtime = app.extensions['scriptneko']
        self.client = app.test_client()
        fixture.authenticate(self.client)
        for record in self.runtime.plugins.records.values():
            record['manifest']['game_profile_catalog'] = 'catalog.json'

    def schema(self, name, value):
        document = json.loads((ROOT / 'schemas/frontend.openapi.json').read_text(encoding='utf-8'))
        native = ROOT / 'schemas/game-assets.openapi.json'
        registry = Registry().with_resource(native.as_uri(), Resource.from_contents(
            json.loads(native.read_text(encoding='utf-8')), default_specification=DRAFT202012))
        Draft202012Validator({'$id': (ROOT / 'schemas/frontend.openapi.json').as_uri(),
                              '$ref': '#/components/schemas/' + name,
                              'components': document['components']}, registry=registry).validate(value)

    def no_setup(self):
        self.assertFalse(list(self.root.glob('*/setup-marker')))
        self.assertTrue(all(record['context'] is None for record in self.runtime.plugins.records.values()))

    def test_indexed_inventory_paginates_searches_and_never_loads_plugins(self):
        with patch.object(self.runtime.plugins, 'load', side_effect=AssertionError('No engine load')), \
             patch.object(self.runtime.plugins, 'settings', side_effect=AssertionError('No settings migration')), \
             patch.object(self.runtime.plugins, 'operation', side_effect=AssertionError('No codec operation')):
            response = self.client.get(BASE + '?limit=1&offset=0')
            self.assertEqual(response.status_code, 200, response.json)
            self.schema('GameProfileCatalog', response.json)
            self.assertEqual(response.json['total'], 3)
            self.assertEqual(response.json['items'][0]['name'], 'First edition')
            self.assertNotIn('sources', response.text)
            next_page = self.client.get(BASE + '?limit=1&offset=1').json
            self.assertEqual(next_page['items'][0]['name'], 'Other game')
            self.assertEqual(self.client.get(BASE + '?q=SECOND').json['items'][0]['profile_id'], 'alpha:game-1')
            self.assertEqual(self.client.get(BASE + '?q=fixture%20edition').json['total'], 3)
            self.assertEqual(self.client.get(BASE + '?state=enabled').json['total'], 2)
            self.assertEqual(self.client.get(BASE + '?state=disabled').json['total'], 1)
            self.assertEqual(self.client.get(BASE + '?plugin_id=alpha').json['total'], 2)
            self.assertEqual(self.client.get(BASE + '?plugin_id=missing').json['total'], 0)
            self.assertEqual(self.client.get(BASE + '?offset=2147483647').json['items'], [])
        self.no_setup()

    def test_absent_and_invalid_descriptors_remain_visible_with_safe_states(self):
        self.runtime.plugins.records['alpha']['manifest'].pop('game_profile_catalog')
        (self.root / 'beta/catalog.json').write_text('{"secret":"must-not-leak"}', encoding='utf-8')
        response = self.client.get(BASE)
        self.assertEqual(response.status_code, 200, response.json)
        self.schema('GameProfileCatalog', response.json)
        rows = {row['profile_id']: row for row in response.json['items']}
        self.assertEqual(rows['alpha:game-0']['catalog_state'], 'unindexed')
        self.assertNotIn('name', rows['alpha:game-0'])
        self.assertEqual(rows['beta:game-0']['catalog_state'], 'error')
        self.assertNotIn(str(self.root), response.text)
        self.assertNotIn('must-not-leak', response.text)
        self.assertEqual(self.client.get(BASE + '?state=error').json['total'], 1)
        self.no_setup()

    def test_known_engine_errors_are_bounded_and_do_not_run_runtime(self):
        self.runtime.plugins.records['alpha']['error'] = 'secret-path-' + str(self.root)
        response = self.client.get(BASE + '?state=error')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['total'], 2)
        self.assertNotIn('secret-path', response.text)
        self.no_setup()

    def test_query_validation_rejects_unknown_duplicate_and_unbounded_values(self):
        invalid = ['?extra=1', '?q=one&q=two', '?limit=0', '?limit=101', '?limit=-1',
                   '?limit=1.0', '?offset=-1', '?offset=2147483648', '?state=active',
                   '?q=' + 'a' * 201, '?plugin_id=../alpha', '?q=%00', '?limit=%D9%A1']
        for suffix in invalid:
            with self.subTest(query=suffix):
                response = self.client.get(BASE + suffix)
                self.assertEqual(response.status_code, 400, response.json)
        self.no_setup()

    def test_anonymous_member_and_revoked_admin_cannot_read_metadata(self):
        anonymous = self.runtime.app.test_client()
        member = self.runtime.app.test_client()
        fixture.authenticate(member, admin=False)
        for suffix in ('', '/alpha:game-0'):
            self.assertEqual(anonymous.get(BASE + suffix).status_code, 401)
            self.assertEqual(member.get(BASE + suffix).status_code, 403)
        fixture.data().active(1, False)
        self.assertEqual(self.client.get(BASE).status_code, 401)
        self.no_setup()

    def test_revocation_during_read_discards_successful_result(self):
        port = self.runtime.plugin_administration.port
        original = port.profile_catalog
        def revoke(query):
            result = original(query)
            fixture.data().active(1, False)
            return result
        with patch.object(port, 'profile_catalog', side_effect=revoke):
            self.assertEqual(self.client.get(BASE).status_code, 401)
        self.no_setup()

    def test_details_load_only_selected_owner_and_disabled_owner_fails_closed(self):
        before = self.client.get(BASE).json
        response = self.client.get(BASE + '/alpha:game-0')
        self.assertEqual(response.status_code, 200, response.json)
        self.schema('GameProfileDetails', response.json)
        self.assertEqual(response.json['item']['name'], 'First edition')
        self.assertEqual(response.json['item']['availability'], {'read': True, 'write': True, 'reason': None})
        self.assertTrue((self.root / 'alpha/setup-marker').exists())
        self.assertFalse((self.root / 'beta/setup-marker').exists())
        self.assertEqual(self.client.get(BASE).json, before)
        self.assertEqual(self.client.get(BASE + '/beta:game-0').status_code, 409)
        self.assertFalse((self.root / 'beta/setup-marker').exists())
        self.assertEqual(self.client.get(BASE + '/alpha:unknown').status_code, 404)
        self.assertEqual(self.client.get(BASE + '/wrong').status_code, 400)
        self.assertEqual(self.client.get(BASE + '/alpha:game-0?q=no').status_code, 400)
        self.assertEqual(self.client.get('/api/v1/settings/plugins?q=no').status_code, 400)

    def test_details_reauthorize_after_engine_callback_and_recheck_disable(self):
        registry = self.runtime.game_assets
        original = registry.get_profile
        def revoke(identity):
            result = original(identity)
            fixture.data().active(1, False)
            return result
        with patch.object(registry, 'get_profile', side_effect=revoke):
            self.assertEqual(self.client.get(BASE + '/alpha:game-0').status_code, 401)

    def test_owner_disabled_during_details_does_not_publish_snapshot(self):
        registry = self.runtime.game_assets
        original = registry.get_profile
        def disable(identity):
            result = original(identity)
            values = self.runtime.config.get('PLUGINS', {})
            values.setdefault('alpha', {})['enabled'] = False
            self.runtime.config.update({'PLUGINS': values})
            return result
        with patch.object(registry, 'get_profile', side_effect=disable):
            response = self.client.get(BASE + '/alpha:game-0')
            self.assertEqual(response.status_code, 409, response.json)
            self.assertNotIn('item', response.json)

    def test_settings_registrations_are_canonical_lists_and_receipts_unchanged(self):
        response = self.client.get('/api/v1/settings/plugins')
        self.assertEqual(response.status_code, 200, response.json)
        self.schema('PluginSettings', response.json)
        for row in response.json['plugins']:
            manifest = self.runtime.plugins.records[row['id']]['manifest']
            self.assertEqual(row['registrations'], {key: manifest.get(key, []) for key in
                ('formats', 'archive_codecs', 'package_codecs', 'image_codecs', 'game_profiles')})
            self.assertTrue(all(type(value) is list for value in row['registrations'].values()))
        self.no_setup()
        before = deepcopy(response.json)
        self.client.get(BASE)
        self.assertEqual(self.client.get('/api/v1/settings/plugins').json, before)
