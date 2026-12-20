"""Release labels are inert catalog metadata, never an import recipe change."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugin_manager import PluginManager
from scriptneko.game_assets import catalog
from scriptneko.game_assets.contracts import profile_to_dict
from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource
from tools.game_profile_catalogs import run


HEADER = dict(profile_id='fixture:game', version='1.0.0', name='Fixture',
              engine='Engine', edition='Edition')
PLATFORMS = ('pc', 'windows', 'linux', 'macos', 'android', 'ios', 'console',
             'other', 'unknown')
DISTRIBUTIONS = ('steam', 'gog', 'epic', 'microsoft_store', 'itch_io', 'retail',
                 'standalone', 'other', 'unknown')
UNKNOWN = {'platform': 'unknown', 'distribution': 'unknown'}


class ReleaseMetadataTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.record = {'path': self.root, 'manifest': {
            'game_profiles': ['fixture:game'], 'game_profile_catalog': 'catalog.json'}}
        self.write(HEADER)

    def write(self, *headers):
        (self.root / 'catalog.json').write_text(json.dumps({
            'schema_version': 1, 'profiles': list(headers)}), encoding='utf-8')

    def metadata(self, identity='fixture:game', version='1.0.0'):
        return catalog.profile_release_metadata(self.record, identity, version)

    def test_all_supported_platform_and_distribution_values_round_trip(self):
        # They are independent: Steam, GOG and Epic are distributions, while
        # PC/Windows/Linux describe the platform of a particular game build.
        for platform in PLATFORMS:
            for distribution in DISTRIBUTIONS:
                with self.subTest(platform=platform, distribution=distribution):
                    row = HEADER | {'platform': platform, 'distribution': distribution}
                    self.write(row)
                    self.assertEqual(catalog.read_profile_catalog(self.record),
                                     {'fixture:game': row})
                    self.assertEqual(self.metadata(), {
                        'platform': platform, 'distribution': distribution})

    def test_optional_fields_have_independent_unknown_defaults(self):
        self.assertEqual(catalog.read_profile_catalog(self.record), {'fixture:game': HEADER})
        self.assertEqual(self.metadata(), UNKNOWN)
        for values in ({'platform': 'windows'}, {'distribution': 'gog'}):
            with self.subTest(values=values):
                self.write(HEADER | values)
                self.assertEqual(self.metadata(), UNKNOWN | values)

    def test_invalid_types_unrecognized_labels_and_markup_are_rejected(self):
        for field in ('platform', 'distribution'):
            for invalid in (None, True, 3, [], {}, '', ' ', 'Steam', 'WINDOWS',
                            'made_up', '<img src=x onerror=alert(1)>',
                            'steam\n', '\x00', '\ud800', 'x' * 10000):
                with self.subTest(field=field, invalid=invalid):
                    self.write(HEADER | {field: invalid})
                    with self.assertRaises(catalog.ProfileCatalogError):
                        catalog.read_profile_catalog(self.record)
                    self.assertEqual(self.metadata(), UNKNOWN)

    def test_exact_profile_identity_and_version_required(self):
        self.write(HEADER | {'platform': 'windows', 'distribution': 'steam'})
        for identity, version in (('fixture:other', '1.0.0'),
                                  ('fixture:game', '1.0.1'),
                                  ('fixture:game', '1.0.0+build'),
                                  ('fixture:game', '1.0.0\n')):
            with self.subTest(identity=identity, version=version):
                self.assertEqual(self.metadata(identity, version), UNKNOWN)

    def test_missing_invalid_or_unindexed_catalog_never_loads_plugin(self):
        self.write(HEADER | {'platform': 'pc', 'distribution': 'retail'})
        record_before = deepcopy(self.record)
        # An entrypoint exists specifically to catch accidental execution.
        (self.root / 'plugin.py').write_text('raise AssertionError("plugin executed")',
                                           encoding='utf-8')
        with patch.object(PluginManager, 'load', side_effect=AssertionError('plugin loaded')):
            self.assertEqual(self.metadata(), {'platform': 'pc', 'distribution': 'retail'})
            (self.root / 'catalog.json').write_text('{"private":"do-not-expose"}', encoding='utf-8')
            self.assertEqual(self.metadata(), UNKNOWN)
            (self.root / 'catalog.json').unlink()
            self.assertEqual(self.metadata(), UNKNOWN)
            self.record['manifest'].pop('game_profile_catalog')
            self.assertEqual(self.metadata(), UNKNOWN)
        self.assertEqual(self.record, {'path': record_before['path'],
                         'manifest': {'game_profiles': ['fixture:game']}})

    def test_returned_labels_are_fresh_and_do_not_change_canonical_snapshot(self):
        profile = GameProfile('fixture:game', '1.0.0', 'Fixture', 'Engine', 'Edition',
            (GameSource('source.bin', CodecRef('fixture:archive', '1.0.0'),
                        (GameAssetRule('*', 'passthrough'),)),))
        before = profile_to_dict(profile)
        self.write(HEADER | {'platform': 'linux', 'distribution': 'itch_io'})
        labels = self.metadata(profile.profile_id, profile.version)
        labels['platform'] = 'android'
        self.assertEqual(self.metadata(), {'platform': 'linux', 'distribution': 'itch_io'})
        self.assertEqual(profile_to_dict(profile), before)
        self.assertNotIn('platform', before)
        self.assertNotIn('distribution', before)


class ReleaseMetadataGeneratorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plugin = self.root / 'fixture'
        self.plugin.mkdir()
        (self.plugin / 'plugin.json').write_text(json.dumps(dict(
            id='fixture', name='Fixture', version='1.0.0', api_version=2,
            min_sdk='2.19.0', capabilities=['game_profiles'],
            game_profiles=['fixture:game'], game_profile_catalog='catalog.json')), encoding='utf-8')
        (self.plugin / 'plugin.py').write_text(
            'from scriptneko.sdk import GameProfile, GameSource, CodecRef, GameAssetRule\n'
            'def forbidden():\n raise AssertionError("startup executed")\n'
            'def setup(ctx):\n'
            ' ctx.on_start(forbidden)\n'
            ' ctx.register_game_profile(GameProfile("fixture:game", "1.0.0", "Fixture",'
            ' "Engine", "Edition", (GameSource("source.bin", CodecRef("fixture:archive",'
            ' "1.0.0"), (GameAssetRule("*", "passthrough"),)),)))\n', encoding='utf-8')

    def write(self, row):
        (self.plugin / 'catalog.json').write_text(json.dumps({
            'schema_version': 1, 'profiles': [row]}), encoding='utf-8')

    def generated_row(self):
        return json.loads((self.plugin / 'catalog.json').read_text(encoding='utf-8'))['profiles'][0]

    def test_check_accepts_descriptive_labels_without_registration_changes(self):
        self.write(HEADER | {'platform': 'windows', 'distribution': 'gog'})
        self.assertEqual(run(self.root)['errors'], [])
        self.assertEqual(self.generated_row()['distribution'], 'gog')

    def test_write_preserves_authored_metadata_for_matching_identity_and_version(self):
        for labels in ({'platform': 'windows', 'distribution': 'steam'},
                       {'platform': 'macos'}, {'distribution': 'standalone'}):
            with self.subTest(labels=labels):
                self.write(HEADER | labels | {'name': 'Outdated descriptive title'})
                self.assertEqual(run(self.root, write=True)['errors'], [])
                self.assertEqual(self.generated_row(), HEADER | labels)
                self.assertEqual(run(self.root)['errors'], [])

    def test_write_never_transfers_labels_across_identity_or_version(self):
        for old_header in (HEADER | {'profile_id': 'fixture:other'},
                           HEADER | {'version': '0.9.0'}):
            with self.subTest(old_header=old_header):
                self.write(old_header | {'platform': 'windows', 'distribution': 'steam'})
                self.assertEqual(run(self.root, write=True)['errors'], [])
                self.assertEqual(self.generated_row(), HEADER)

    def test_invalid_labels_are_not_preserved_by_regeneration(self):
        for labels in ({'platform': '<script>alert(1)</script>'},
                       {'distribution': ['steam']}, {'platform': True}):
            with self.subTest(labels=labels):
                self.write(HEADER | labels)
                self.assertTrue(run(self.root)['errors'])
                self.assertEqual(run(self.root, write=True)['errors'], [])
                self.assertEqual(self.generated_row(), HEADER)

    def test_adding_profile_retains_existing_labels_but_does_not_copy_them(self):
        self.write(HEADER | {'platform': 'windows', 'distribution': 'steam'})
        manifest_path = self.plugin / 'plugin.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['game_profiles'].append('fixture:other')
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        entrypoint = self.plugin / 'plugin.py'
        entrypoint.write_text(entrypoint.read_text(encoding='utf-8')
            + ' ctx.register_game_profile(GameProfile("fixture:other", "1.0.0", "Other",'
              ' "Engine", "Edition", (GameSource("other.bin", CodecRef("fixture:archive",'
              ' "1.0.0"), (GameAssetRule("*", "passthrough"),)),)))\n', encoding='utf-8')
        self.assertEqual(run(self.root, write=True)['errors'], [])
        rows = json.loads((self.plugin / 'catalog.json').read_text(encoding='utf-8'))['profiles']
        self.assertEqual(rows, [HEADER | {'platform': 'windows', 'distribution': 'steam'},
                               HEADER | {'profile_id': 'fixture:other', 'name': 'Other'}])
        self.assertEqual(run(self.root)['errors'], [])

    def test_catalog_details_and_wizard_share_labels_without_mutating_snapshots(self):
        import test_plugin_app as fixture

        self.write(HEADER | {'platform': 'windows', 'distribution': 'steam'})
        entrypoint = self.plugin / 'plugin.py'
        entrypoint.write_text(entrypoint.read_text(encoding='utf-8')
                             .replace(' ctx.on_start(forbidden)\n', ''), encoding='utf-8')
        with fixture.application_fixture(plugin_root=self.root) as app:
            runtime = app.extensions['scriptneko']
            runtime.config.update({'PLUGINS': {'fixture': {'enabled': True}}})
            client = app.test_client()
            fixture.authenticate(client)
            base = '/api/v1/settings/game-profiles'
            with patch.object(runtime.plugins, 'load', side_effect=AssertionError('No engine load')):
                response = client.get(base + '?q=steam')
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json['total'], 1)
                self.assertEqual(response.json['items'][0]['platform'], 'windows')
                self.assertEqual(response.json['items'][0]['distribution'], 'steam')
                self.assertEqual(client.get(base + '?q=windows').json['total'], 1)

            details = client.get(base + '/fixture:game')
            self.assertEqual(details.status_code, 200, details.json)
            wizard = client.get('/api/v1/game-assets/profiles')
            self.assertEqual(wizard.status_code, 200, wizard.json)
            canonical = profile_to_dict(runtime.game_assets.get_profile('fixture:game'))
            for row in (details.json['item'], wizard.json['items'][0]):
                self.assertEqual({key: row[key] for key in UNKNOWN},
                                 {'platform': 'windows', 'distribution': 'steam'})
                self.assertEqual({key: row[key] for key in canonical}, canonical)
            self.assertNotIn('distribution', canonical)
            self.assertNotIn('platform', canonical)

            # A catalog for a different recipe version cannot label the
            # currently registered recipe, including in the import wizard.
            self.write(HEADER | {'version': '2.0.0', 'platform': 'pc', 'distribution': 'gog'})
            for response, key in ((client.get(base + '/fixture:game'), 'item'),
                                  (client.get('/api/v1/game-assets/profiles'), 'items')):
                self.assertEqual(response.status_code, 200, response.json)
                row = response.json[key]
                if type(row) is list:
                    row = row[0]
                self.assertEqual({field: row[field] for field in UNKNOWN}, UNKNOWN)
            self.assertEqual(profile_to_dict(runtime.game_assets.get_profile('fixture:game')), canonical)

            (self.plugin / 'catalog.json').write_text('{"private":"do-not-expose"}', encoding='utf-8')
            invalid = client.get(base)
            self.assertEqual(invalid.status_code, 200, invalid.json)
            self.assertEqual(invalid.json['items'][0]['catalog_state'], 'error')
            self.assertEqual({field: invalid.json['items'][0][field] for field in UNKNOWN}, UNKNOWN)
            self.assertNotIn('do-not-expose', invalid.text)


if __name__ == '__main__':
    unittest.main()
