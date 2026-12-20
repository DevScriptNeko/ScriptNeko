"""Display metadata stays separate from immutable native recipe snapshots."""
import json
import unittest
from unittest.mock import patch

import test_plugin_profile_catalog as fixtures
from scriptneko.game_assets.contracts import profile_to_dict


class ProfileReleaseApiTests(unittest.TestCase):
    setUp = fixtures.ProfileCatalogTests.setUp
    schema = fixtures.ProfileCatalogTests.schema
    no_setup = fixtures.ProfileCatalogTests.no_setup

    def metadata(self, identity, **metadata):
        pid = identity.split(':')[0]
        path = self.root / pid / 'catalog.json'
        document = json.loads(path.read_text(encoding='utf-8'))
        row = next(row for row in document['profiles'] if row['profile_id'] == identity)
        row.update(metadata)
        path.write_text(json.dumps(document), encoding='utf-8')

    def test_inventory_searches_store_and_platform_without_loading_plugins(self):
        self.metadata('alpha:game-0', platform='pc', distribution='steam')
        self.metadata('alpha:game-1', platform='windows', distribution='gog')
        self.metadata('beta:game-0', platform='pc', distribution='epic')
        with patch.object(self.runtime.plugins, 'load', side_effect=AssertionError('No engine setup')):
            for query, expected in [('steam', ['alpha:game-0']), ('gog', ['alpha:game-1']),
                                    ('Epic Games', ['beta:game-0']), ('PC', ['alpha:game-0', 'beta:game-0', 'alpha:game-1'])]:
                response = self.client.get(fixtures.BASE, query_string={'q': query})
                self.assertEqual(response.status_code, 200, response.json)
                self.schema('GameProfileCatalog', response.json)
                self.assertCountEqual([row['profile_id'] for row in response.json['items']], expected)
        self.no_setup()

    def test_detail_and_wizard_metadata_never_changes_canonical_profile(self):
        self.metadata('alpha:game-0', platform='pc', distribution='gog')
        profile = self.runtime.game_assets.get_profile('alpha:game-0')
        canonical = profile_to_dict(profile)
        response = self.client.get(fixtures.BASE + '/alpha:game-0')
        self.assertEqual(response.status_code, 200, response.json)
        self.schema('GameProfileDetails', response.json)
        self.assertEqual(response.json['item']['distribution'], 'gog')
        item = next(row for row in self.runtime.game_asset_projects.profiles(1)['items']
                    if row['profile_id'] == 'alpha:game-0')
        self.assertEqual((item['platform'], item['distribution']), ('pc', 'gog'))
        self.assertEqual(profile_to_dict(profile), canonical)
        self.assertNotIn('platform', canonical)
        self.assertNotIn('distribution', canonical)
        self.metadata('alpha:game-0', version='9.0.0')
        stale = self.client.get(fixtures.BASE + '/alpha:game-0').json['item']
        self.assertEqual((stale['platform'], stale['distribution']), ('unknown', 'unknown'))


if __name__ == '__main__':
    unittest.main()
