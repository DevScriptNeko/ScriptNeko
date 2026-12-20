"""Offline VNDB profile identities: canonical snapshots and inert catalog parity."""
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from scriptneko.game_assets.catalog import ProfileCatalogError, read_profile_catalog
from plugin_manager import PluginManager
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GameProfile, PluginError,
                           GameSource, profile_from_dict, profile_to_dict)
from tools.game_profile_catalogs import run


ROOT = Path(__file__).resolve().parents[1]
INVALID_IDS = ('', 'v0', 'v01', '123', 'V123', 'c123', 'v-1', 'v1.0',
               ' v123', 'v123 ', 'v123\n', 'v123\r\n', 'v١٢٣',
               'https://vndb.org/v123', 123, True, [], {})


def profile():
    return GameProfile('fixture:game', '1.0.0', 'Fixture', 'Engine', 'Edition', (
        GameSource('raw.bin', CodecRef('fixture:file', '1.0.0'),
                   (GameAssetRule('*', 'passthrough'),)),), 'Existing description')


class ProfileVndbContractTests(unittest.TestCase):
    def setUp(self):
        self.validator = Draft202012Validator(json.loads(
            (ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8')))

    def test_optional_id_preserves_legacy_snapshot_and_positional_description(self):
        value = profile()
        canonical = profile_to_dict(value)
        self.assertEqual(set(canonical), {'profile_id', 'version', 'name', 'engine',
                                         'edition', 'sources', 'description'})
        self.assertEqual(canonical['description'], 'Existing description')
        self.assertIsNone(value.vndb_id)
        self.assertEqual(profile_from_dict(canonical), value)
        self.validator.validate(canonical)

    def test_canonical_id_is_immutable_roundtrips_and_changes_snapshot_digest(self):
        original = profile_to_dict(profile())
        for identity in ('v1', 'v123', 'v999999999'):
            with self.subTest(identity=identity):
                value = replace(profile(), vndb_id=identity)
                canonical = profile_to_dict(value)
                self.validator.validate(canonical)
                self.assertEqual(profile_from_dict(canonical), value)
                self.assertEqual(canonical, original | {'vndb_id': identity})
                self.assertNotEqual(sha256(json.dumps(canonical, sort_keys=True).encode()).digest(),
                                    sha256(json.dumps(original, sort_keys=True).encode()).digest())
                with self.assertRaises(FrozenInstanceError):
                    value.vndb_id = 'v999'

    def test_sdk_json_and_schema_reject_noncanonical_ids(self):
        for identity in INVALID_IDS:
            with self.subTest(identity=identity):
                with self.assertRaises(GameAssetError):
                    replace(profile(), vndb_id=identity)
                canonical = profile_to_dict(profile()) | {'vndb_id': identity}
                self.assertFalse(self.validator.is_valid(canonical))
                with self.assertRaises(GameAssetError):
                    profile_from_dict(canonical)
        canonical = profile_to_dict(profile()) | {'vndb_id': None}
        self.assertFalse(self.validator.is_valid(canonical))
        with self.assertRaises(GameAssetError):
            profile_from_dict(canonical)

    def test_existing_native_lineage_check_rejects_vndb_mutation(self):
        from test_native_game_binding import binding_fixture
        from scriptneko.adapters.native_game_binding import validate_import_binding
        from scriptneko.game_assets.workspace import WorkspaceResult, validate_workspace_manifest

        job, workspace, project = binding_fixture()
        changed = deepcopy(workspace.manifest)
        changed['profile']['vndb_id'] = 'v123'
        validate_workspace_manifest(changed)
        with self.assertRaises(GameAssetError) as raised:
            validate_import_binding(job, WorkspaceResult(workspace.root, changed), project)
        self.assertEqual(raised.exception.code, 'lineage')


class ProfileVndbCatalogTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plugin = self.root / 'fixture'
        self.plugin.mkdir()
        self.record = {'path': self.plugin, 'manifest': dict(
            id='fixture', name='Fixture', version='1.0.0', api_version=2,
            min_sdk='2.20.0', enabled_by_default=True,
            capabilities=['archive_codecs', 'game_profiles'],
            archive_codecs=['fixture:file'], game_profiles=['fixture:game'],
            game_profile_catalog='catalog.json')}
        (self.plugin / 'plugin.json').write_text(json.dumps(self.record['manifest']), encoding='utf-8')
        (self.plugin / 'plugin.py').write_text(
            'from scriptneko.sdk import GameProfile, GameSource, GameAssetRule, CodecRef, SingleFileArchiveCodec\n'
            'def setup(ctx):\n'
            ' ctx.register_archive_codec(SingleFileArchiveCodec("fixture:file"))\n'
            ' ctx.register_game_profile(GameProfile("fixture:game", "1.0.0", "Fixture", "Engine", "Edition", '
            '(GameSource("raw.bin", CodecRef("fixture:file", "1.0.0"), (GameAssetRule("*", "passthrough"),)),), '
            'vndb_id="v123"))\n', encoding='utf-8')
        self.header = {key: profile_to_dict(profile())[key]
                       for key in ('profile_id', 'version', 'name', 'engine', 'edition')}
        self.write(self.header | {'platform': 'pc', 'distribution': 'steam'})
        self.enterContext(patch('requests.sessions.Session.request',
                                side_effect=AssertionError('No external network calls')))

    def write(self, header):
        (self.plugin / 'catalog.json').write_text(json.dumps(
            {'schema_version': 1, 'profiles': [header]}), encoding='utf-8')

    def test_generator_copies_canonical_id_and_detects_missing_or_changed_copy(self):
        self.assertEqual(len(run(self.root)['errors']), 1)
        self.assertEqual(run(self.root, write=True)['errors'], [])
        self.assertEqual(read_profile_catalog(self.record)['fixture:game'],
                         self.header | {'vndb_id': 'v123', 'platform': 'pc', 'distribution': 'steam'})
        self.assertEqual(run(self.root)['errors'], [])
        self.write(self.header | {'vndb_id': 'v999'})
        self.assertEqual(len(run(self.root)['errors']), 1)
        self.assertEqual(run(self.root, write=True)['errors'], [])
        self.assertEqual(read_profile_catalog(self.record)['fixture:game']['vndb_id'], 'v123')
        entrypoint = self.plugin / 'plugin.py'
        entrypoint.write_text(entrypoint.read_text(encoding='utf-8').replace(', vndb_id="v123"', ''), encoding='utf-8')
        self.assertEqual(len(run(self.root)['errors']), 1)
        self.assertEqual(run(self.root, write=True)['errors'], [])
        self.assertNotIn('vndb_id', read_profile_catalog(self.record)['fixture:game'])

    def test_inert_catalog_rejects_noncanonical_ids(self):
        for identity in (*INVALID_IDS, None):
            with self.subTest(identity=identity):
                self.write(self.header | {'vndb_id': identity})
                with self.assertRaises(ProfileCatalogError):
                    read_profile_catalog(self.record)

    def test_plugin_setup_requires_sdk_220_only_for_profiles_with_id(self):
        manifest_path = self.plugin / 'plugin.json'
        for minimum in ('2.19.0', '2.20.0'):
            with self.subTest(min_sdk=minimum):
                manifest_path.write_text(json.dumps(self.record['manifest'] | {'min_sdk': minimum}), encoding='utf-8')
                manager = PluginManager(self.root)
                self.addCleanup(manager.shutdown)
                if minimum == '2.19.0':
                    with self.assertRaises(PluginError):
                        manager.load('fixture')
                    self.assertIsNone(manager.records['fixture']['context'])
                else:
                    self.assertEqual(manager.load('fixture').game_profiles['fixture:game'].vndb_id, 'v123')
        # Legacy registrations remain loadable with their original minimum.
        manifest_path.write_text(json.dumps(self.record['manifest'] | {'min_sdk': '2.19.0'}), encoding='utf-8')
        entrypoint = self.plugin / 'plugin.py'
        entrypoint.write_text(entrypoint.read_text(encoding='utf-8').replace(', vndb_id="v123"', ''), encoding='utf-8')
        manager = PluginManager(self.root)
        self.addCleanup(manager.shutdown)
        self.assertIsNone(manager.load('fixture').game_profiles['fixture:game'].vndb_id)

    def test_inventory_detail_and_wizard_expose_id_without_fetching_metadata(self):
        import test_plugin_app as fixture
        from test_plugin_profile_catalog import ProfileCatalogTests

        self.assertEqual(run(self.root, write=True)['errors'], [])
        app = self.enterContext(fixture.application_fixture(plugin_root=self.root))
        runtime = app.extensions['scriptneko']
        client = app.test_client()
        fixture.authenticate(client)
        with patch.object(runtime.plugins, 'load', side_effect=AssertionError('No plugin execution')):
            response = client.get('/api/v1/settings/game-profiles?q=v123')
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json['total'], 1)
            self.assertEqual(response.json['items'][0]['vndb_id'], 'v123')
            ProfileCatalogTests.schema(self, 'GameProfileCatalog', response.json)
        detail = client.get('/api/v1/settings/game-profiles/fixture:game')
        self.assertEqual(detail.status_code, 200, detail.json)
        self.assertEqual(detail.json['item']['vndb_id'], 'v123')
        ProfileCatalogTests.schema(self, 'GameProfileDetails', detail.json)
        wizard = client.get('/api/v1/game-assets/profiles')
        self.assertEqual(wizard.status_code, 200, wizard.json)
        self.assertEqual(wizard.json['items'][0]['vndb_id'], 'v123')
        # Descriptive indexes never overwrite the registered immutable ID.
        self.write(self.header | {'vndb_id': 'v999'})
        self.assertEqual(client.get('/api/v1/settings/game-profiles/fixture:game').json['item']['vndb_id'], 'v123')
        self.assertEqual(client.get('/api/v1/game-assets/profiles').json['items'][0]['vndb_id'], 'v123')


if __name__ == '__main__':
    unittest.main()
