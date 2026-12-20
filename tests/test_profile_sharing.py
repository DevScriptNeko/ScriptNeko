# SPDX-License-Identifier: GPL-3.0-only
"""Owned inert profiles and disposable application state; no game/network access."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_plugin_app as fixture
from scriptneko.adapters import profile_sharing
from scriptneko.adapters.plugin_packages import inspect_archive
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource, profile_to_dict
from scriptneko.services.projects import ProjectError


class ProfileSharingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).absolute()
        self.plugins = self.root / 'plugins'
        self.folder = self.plugins / 'profile_owned'
        self.folder.mkdir(parents=True)
        self.profile = GameProfile('profile_owned:first', '1.2.3', 'Owned game', 'Owned codec', 'Owned exact edition',
            (GameSource('owned.dat', CodecRef('vn_owned:raw', '1.0.0', {'variant': 'owned-v1'}),
                (GameAssetRule('picture.png', 'image', CodecRef('vn_owned:raster', '1.0.0')),), sha256='a' * 64),))
        self.other = replace(self.profile, profile_id='profile_owned:second', name='Unselected game')
        self.manifest = {'id': 'profile_owned', 'name': 'Owned source profiles', 'version': '1.2.3',
            'api_version': 2, 'min_sdk': '2.20.0', 'capabilities': ['game_profiles'],
            'game_profiles': [self.profile.profile_id, self.other.profile_id], 'game_profiles_file': 'profiles.json',
            'game_profile_catalog': 'profile-catalog.json', 'enabled_by_default': False}
        self.license = b'Owned MIT notice\r\nPermission is granted for this synthetic fixture.\r\n'
        self.notice = b'Original upstream attribution; keep every byte.\r\n'
        self.write('plugin.json', json.dumps(self.manifest).encode())
        self.write('profiles.json', json.dumps({'schema_version': 1, 'profiles': [profile_to_dict(self.profile), profile_to_dict(self.other)]}).encode())
        self.write('profile-catalog.json', json.dumps({'schema_version': 1, 'profiles': [
            {key: getattr(profile, key) for key in ('profile_id', 'version', 'name', 'engine', 'edition')}
            | {'platform': 'windows', 'distribution': 'unknown'} for profile in (self.profile, self.other)]}).encode())
        self.write('LICENSE', self.license)
        self.write('notices/UPSTREAM.txt', self.notice)
        self.write('README.md', b'# Owned profile source attribution\n')
        self.write('private-settings.json', b'OWNED_SECRET_NOT_FOR_EXPORT')
        self.write('assets/owned.png', b'OWNED_GAME_RESOURCE_NOT_FOR_EXPORT')
        self.write('unused.py', b'raise AssertionError("never load or export owner code")\n')
        self.app = self.enterContext(fixture.application_fixture(plugin_root=self.plugins))
        self.runtime = self.app.extensions['scriptneko']
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No HTTP')))

    def write(self, name, raw):
        target = self.folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    def url(self, identity=None):
        return '/api/v1/settings/game-profiles/' + (identity or self.profile.profile_id) + '/source.zip'

    def build(self, profile=None, owner=None, notices=None):
        return profile_sharing.build_profile_package(profile or self.profile, owner or self.manifest,
            notices or profile_sharing.source_notices(self.folder),
            {'platform': 'windows', 'distribution': 'unknown'}, {'vn_owned': '7.8.9'})

    def unpack(self, raw):
        target = self.root / ('preview-' + str(len(list(self.root.iterdir()))))
        manifest = inspect_archive(raw, target)
        return target, manifest, read_profile_bundle(target, manifest)

    def test_disabled_data_only_selected_recipe_notices_and_provider_contracts(self):
        before = self.runtime.config.get_all()
        with patch.object(self.runtime.plugins, 'load', side_effect=AssertionError('No code load')):
            response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertTrue(response.mimetype == 'application/zip')
        self.assertEqual(self.runtime.config.get_all(), before)
        self.assertFalse(self.runtime.plugins.enabled('profile_owned'))
        target, manifest, (portable,) = self.unpack(response.data)
        expected_id = 'profile_shared_' + sha256(self.profile.profile_id.encode()).hexdigest()[:24]
        self.assertEqual(portable, replace(self.profile, profile_id=expected_id + ':first'))
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual(manifest['capabilities'], ['game_profiles'])
        self.assertNotIn('entrypoint', manifest)
        self.assertNotIn('settings', manifest)
        self.assertEqual((target / 'LICENSE').read_bytes(), self.license)
        self.assertEqual((target / 'GENERATED-GPL-3.0.md').read_bytes(), (fixture.ROOT / 'LICENSE').read_bytes())
        self.assertEqual(read_profile_catalog({'path': target, 'manifest': manifest})[portable.profile_id]['distribution'], 'unknown')
        with ZipFile(BytesIO(response.data)) as archive:
            self.assertFalse(any(name.endswith('.py') or '/assets/' in name or 'settings' in name for name in archive.namelist()))
            joined = b'\n'.join(archive.read(name) for name in archive.namelist())
            self.assertNotIn(b'OWNED_SECRET_NOT_FOR_EXPORT', joined)
            self.assertNotIn(b'OWNED_GAME_RESOURCE_NOT_FOR_EXPORT', joined)
            self.assertNotIn(b'Unselected game', joined)
            self.assertIn(self.notice, joined)
        readme = (target / 'README.md').read_text(encoding='utf-8')
        self.assertIn(self.profile.profile_id, readme)
        self.assertIn(portable.profile_id, readme)
        self.assertIn('vn_owned:raw 1.0.0', readme)
        self.assertIn('not inferred minimum', readme)

    def test_shared_profile_retains_source_locales_and_new_sdk_floor(self):
        scoped = replace(self.profile, source_locales=('ru',))
        payload, _ = self.build(profile=scoped)
        target, manifest, (portable,) = self.unpack(payload)
        self.assertEqual(manifest['min_sdk'], '2.24.0')
        self.assertEqual(portable.source_locales, ('ru',))
        self.assertFalse(manifest['enabled_by_default'])
        self.assertIsNotNone(read_profile_catalog({'path': target, 'manifest': manifest}))

    def test_normal_preview_and_install_accept_shared_source_disabled(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        result = self.client.post('/api/v1/settings/plugin-installations/preview',
            data={'file': (BytesIO(response.data), 'shared.zip')})
        self.assertEqual(result.status_code, 200, result.text)
        installed = self.client.post('/api/v1/settings/plugin-installations', json={'preview_id': result.json['preview_id']})
        self.assertEqual(installed.status_code, 200, installed.text)
        identity = result.json['plugin']['id']
        self.assertIn(identity, self.runtime.plugins.records)
        self.assertFalse(self.runtime.plugins.enabled(identity))
        self.assertEqual(len(read_profile_bundle(self.runtime.plugins.records[identity]['path'],
            self.runtime.plugins.records[identity]['manifest'])), 1)

    def test_auth_unknown_identity_and_query_guards(self):
        self.assertEqual(self.app.test_client().get(self.url()).status_code, 401)
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertEqual(member.get(self.url()).status_code, 403)
        self.assertEqual(self.client.get(self.url('profile_owned:missing')).status_code, 404)
        self.assertEqual(self.client.get(self.url('not-valid')).status_code, 400)
        self.assertEqual(self.client.get(self.url() + '?settings=true').status_code, 400)

    def test_revocation_after_builder_never_returns_zip(self):
        original = profile_sharing.build_profile_package
        def revoke(*args):
            result = original(*args)
            fixture.data().account_role(1, 'translator')
            return result
        with patch.object(profile_sharing, 'build_profile_package', side_effect=revoke):
            response = self.client.get(self.url())
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(b'PK\x03\x04', response.data)

    def test_mixed_owner_requires_enabled_and_exports_only_canonical_recipe(self):
        record = self.runtime.plugins.records['profile_owned']
        mixed = dict(record['manifest'])
        mixed.pop('game_profiles_file')
        mixed['entrypoint'] = 'unused.py'
        record['manifest'] = mixed
        port = self.runtime.plugin_administration.port
        with patch.object(self.runtime.plugins, 'enabled', return_value=False):
            self.assertEqual(self.client.get(self.url()).status_code, 409)
        with patch.object(self.runtime.plugins, 'enabled', return_value=True), patch.object(port.game_assets, 'get_profile', return_value=self.profile):
            response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        _, _, (portable,) = self.unpack(response.data)
        self.assertEqual(portable.sources, self.profile.sources)
        with patch.object(self.runtime.plugins, 'enabled', side_effect=[True, False]), patch.object(port.game_assets, 'get_profile', return_value=self.profile):
            self.assertEqual(self.client.get(self.url()).status_code, 409)

    def test_private_configuration_foreign_owner_missing_license_and_invalid_text_refused(self):
        private = replace(self.profile, sources=(replace(self.profile.sources[0], archive=CodecRef('vn_owned:raw', '1.0.0', {'api_key': 'private'})),))
        for profile, owner, notices in ((private, self.manifest, None), (self.profile, dict(self.manifest, id='foreign'), None),
                (self.profile, self.manifest, {'README.md': b'No license'})):
            with self.subTest(profile=profile.profile_id, owner=owner['id']), self.assertRaises(ProjectError):
                self.build(profile, owner, notices)
        self.write('notices/UPSTREAM.txt', b'\x00not a legal text source')
        self.assertEqual(self.client.get(self.url()).status_code, 503)

    def test_notice_budget_depth_and_links_fail_closed(self):
        with patch.object(profile_sharing, 'MAX_NOTICES', 1), self.assertRaises(ValueError):
            profile_sharing.source_notices(self.folder)
        self.write('notices/a/b/c/d/NOTICE.txt', b'Owned deep notice')
        with self.assertRaises(ValueError):
            profile_sharing.source_notices(self.folder)

    def test_namespace_stable_exact_recipe_and_deterministic_source_zip(self):
        first, filename = self.build()
        second, filename2 = self.build()
        self.assertEqual((first, filename), (second, filename2))
        target, _, _ = self.unpack(first)
        self.assertIn('7.8.9', (target / 'README.md').read_text())


if __name__ == '__main__':
    unittest.main()
