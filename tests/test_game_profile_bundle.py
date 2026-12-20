"""Data-only game packages use the canonical profile model without plugin code."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.adapters.plugin_packages import inspect_archive
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import ProfileBundleError, read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.sdk import CodecRef, GameAssetError, GameAssetRule, GameProfile, GameSource, PluginError, profile_to_dict
from scriptneko.services.projects import ProjectError
from tools.game_profile_catalogs import run


ROOT = Path(__file__).resolve().parents[1]


def canonical():
    return profile_to_dict(GameProfile('fixture_profiles:game', '1.0.0', 'Generated game',
        'Generated engine', 'Synthetic edition', (GameSource('raw.bin',
        CodecRef('fixture_engine:file', '1.0.0', {'member_name': 'raw.bin'}),
        (GameAssetRule('*', 'passthrough'),)),), vndb_id='v123'))


class ProfileBundleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plugins = self.root / 'bundled'
        self.folder = self.plugins / 'fixture_profiles'
        self.folder.mkdir(parents=True)
        self.manifest = dict(id='fixture_profiles', name='Synthetic profiles', version='1.0.0',
            api_version=2, min_sdk='2.20.0', capabilities=['game_profiles'], enabled_by_default=True,
            game_profiles=['fixture_profiles:game'], game_profiles_file='profiles.json')
        self.value = dict(schema_version=1, profiles=[canonical()])
        self.write()
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No external requests')))

    def write(self, value=None, manifest=None):
        (self.folder / 'plugin.json').write_text(json.dumps(manifest or self.manifest), encoding='utf-8')
        (self.folder / 'profiles.json').write_text(json.dumps(self.value if value is None else value), encoding='utf-8')

    def manager(self, **kwargs):
        manager = PluginManager(self.plugins, data_root=self.root / 'installation/plugin_data', **kwargs)
        self.addCleanup(manager.shutdown)
        return manager

    def archive(self, *, value=None, manifest=None, include_data=True):
        output = BytesIO()
        with ZipFile(output, 'w') as archive:
            archive.writestr('plugin.json', json.dumps(manifest or self.manifest))
            if include_data:
                archive.writestr('profiles.json', json.dumps(self.value if value is None else value))
        return output.getvalue()

    def engine(self, *, version='1.0.0', broken=False):
        folder = self.plugins / 'fixture_engine'
        folder.mkdir(exist_ok=True)
        (folder / 'plugin.json').write_text(json.dumps(dict(id='fixture_engine', name='Synthetic engine',
            version='1.0.0', api_version=2, min_sdk='2.10.0', enabled_by_default=True,
            capabilities=['archive_codecs'], archive_codecs=['fixture_engine:file'])), encoding='utf-8')
        source = 'raise AssertionError("Synthetic unavailable engine")' if broken else (
            'from scriptneko.sdk import SingleFileArchiveCodec\n'
            'def setup(ctx):\n'
            f' codec=SingleFileArchiveCodec("fixture_engine:file")\n codec.version={version!r}\n'
            ' ctx.register_archive_codec(codec)\n')
        (folder / 'plugin.py').write_text(source, encoding='utf-8')

    def test_discovery_and_setup_never_import_code_request_services_or_initialize_state(self):
        (self.folder / 'plugin.py').write_text('raise AssertionError("Data package executed Python")', encoding='utf-8')
        with patch('importlib.util.spec_from_file_location', side_effect=AssertionError('No Python imports')):
            manager = self.manager()
            self.assertEqual(manager.discovery_errors, [])
            self.assertIsNone(manager.records['fixture_profiles']['context'])
            self.assertIsNone(manager.records['fixture_profiles']['state'])
            manager.host_factory = lambda *_: self.fail('Data package requested host services')
            assets = GameAssetRegistry()
            manager.register_game_assets(assets)
            profile = assets.get_profile('fixture_profiles:game')
            self.assertEqual(profile_to_dict(profile), canonical())
            context = manager.records['fixture_profiles']['context']
            self.assertIsNone(context.host)
            self.assertIsNone(context.data_dir)
            self.assertEqual(context.actions, {})
            self.assertFalse((self.root / 'installation/plugin_data').exists())
            self.assertFalse(any(name.startswith(manager.namespace) for name in sys.modules))

    def test_bundle_schema_and_inert_catalog_use_existing_profile_contract(self):
        profile_schema = json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))
        bundle_schema = json.loads((ROOT / 'schemas/game-profile-bundle.schema.json').read_text(encoding='utf-8'))
        registry = Registry().with_resource(profile_schema['$id'], Resource.from_contents(profile_schema))
        Draft202012Validator(bundle_schema, registry=registry).validate(self.value)
        manager = self.manager()
        with patch.object(manager, 'load', side_effect=AssertionError('Catalog cannot set up packages')):
            headers = read_profile_catalog(manager.records['fixture_profiles'])
            self.assertEqual(headers['fixture_profiles:game']['vndb_id'], 'v123')
            self.assertNotIn('sources', headers['fixture_profiles:game'])
            headers['fixture_profiles:game']['vndb_id'] = 'v999'
            self.assertEqual(read_profile_catalog(manager.records['fixture_profiles'])['fixture_profiles:game']['vndb_id'], 'v123')
        self.assertEqual(run(self.plugins), {'plugins': 1, 'profiles': 1, 'errors': []})

    def test_manifest_requires_sdk_220_safe_path_and_exclusive_data_capability(self):
        validate_manifest(self.manifest)
        invalid = [self.manifest | {'min_sdk': '2.19.0'}, self.manifest | {'game_profiles': []},
                   self.manifest | {'game_profiles': ['foreign:game']},
                   self.manifest | {'capabilities': ['game_profiles', 'ui']}]
        for name, value in dict(entrypoint='plugin.py', services=[], actions=[], ui={}, dependencies={},
                settings={}, settings_version=0, data_version=0, formats=[], archive_codecs=[],
                image_codecs=[], package_codecs=[]).items():
            invalid.append(self.manifest | {name: value})
        for path in ('../outside.json', '/outside.json', 'C:/outside.json', 'a\\bad.json',
                     'a//bad.json', 'CON.json', 'a/./bad.json', 'file.json\n', 'data.py'):
            invalid.append(self.manifest | {'game_profiles_file': path})
        for manifest in invalid:
            with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                validate_manifest(manifest)

    def test_reader_rejects_unknown_shapes_duplicate_ids_and_foreign_ownership(self):
        values = [None, [], self.value | {'extra': True}, self.value | {'schema_version': True},
                  self.value | {'schema_version': 1.0}, self.value | {'schema_version': 2},
                  self.value | {'profiles': []}, self.value | {'profiles': 'profiles'},
                  self.value | {'profiles': [canonical(), canonical()]},
                  self.value | {'profiles': [canonical() | {'unknown': 'private'}]},
                  self.value | {'profiles': [canonical() | {'name': '\ud800'}]},
                  self.value | {'profiles': [canonical() | {'profile_id': 'fixture_profiles:other'}]},
                  self.value | {'profiles': [canonical() | {'profile_id': 'foreign:game'}]}]
        for value in values:
            with self.subTest(value=value):
                (self.folder / 'profiles.json').write_text(json.dumps(value), encoding='utf-8')
                with self.assertRaises(ProfileBundleError) as raised:
                    read_profile_bundle(self.folder, self.manifest)
                self.assertNotIn(str(self.folder), str(raised.exception))
        foreign = self.value | {'profiles': [canonical() | {'profile_id': 'foreign:game'}]}
        self.write(foreign)
        with self.assertRaises(ProfileBundleError):
            read_profile_bundle(self.folder, self.manifest | {'game_profiles': ['foreign:game']})

    def test_reader_rejects_duplicate_json_nonfinite_deep_invalid_unicode_and_byte_overrun(self):
        path = self.folder / 'profiles.json'
        cases = [b'{', b'\xff', b'{"schema_version":1,"schema_version":1,"profiles":[]}',
                 b'{"schema_version":1,"profiles":NaN}', b'[' * 2000 + b'0' + b']' * 2000]
        nested = json.dumps(self.value).replace('"config": {', '"config": {"variant":1,"variant":2,')
        cases.append(nested.encode())
        for raw in cases:
            with self.subTest(raw=raw[:60]), self.assertRaises(ProfileBundleError):
                path.write_bytes(raw)
                read_profile_bundle(self.folder, self.manifest)
        self.write()
        raw = path.read_bytes()
        with patch('scriptneko.game_assets.profile_bundle.MAX_PROFILE_BUNDLE_BYTES', len(raw)):
            self.assertEqual(profile_to_dict(read_profile_bundle(self.folder, self.manifest)[0]), canonical())
            path.write_bytes(raw + b' ')
            with self.assertRaises(ProfileBundleError) as raised:
                read_profile_bundle(self.folder, self.manifest)
            self.assertEqual(raised.exception.code, 'profile_bundle_limit')
        path.write_bytes(raw)
        actual_stat = os.fstat
        for measured in (len(raw) - 1, len(raw) + 1):
            def measured_stat(descriptor):
                info = actual_stat(descriptor)
                return SimpleNamespace(st_size=measured, st_mode=info.st_mode)
            with self.subTest(measured=measured), patch('scriptneko.game_assets.profile_bundle.os.fstat',
                    side_effect=measured_stat), self.assertRaises(ProfileBundleError):
                read_profile_bundle(self.folder, self.manifest)

    def test_linked_data_path_and_invalid_discovery_never_publish_a_package(self):
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'profiles.json').write_text(json.dumps(self.value), encoding='utf-8')
        link = self.folder / 'linked'
        if os.name == 'nt':
            result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)], capture_output=True)
            if result.returncode:
                self.skipTest('Junction creation unavailable')
        else:
            link.symlink_to(outside, target_is_directory=True)
        try:
            self.write(manifest=self.manifest | {'game_profiles_file': 'linked/profiles.json'})
            manager = self.manager()
            self.assertNotIn('fixture_profiles', manager.records)
            self.assertEqual(len(manager.discovery_errors), 1)
            self.assertNotIn(str(self.folder), str(manager.discovery_errors))
        finally:
            if os.name == 'nt':
                link.rmdir()
            else:
                link.unlink()

    def test_setup_revalidates_changed_bundle_before_registering_any_profile(self):
        manager = self.manager()
        self.write(self.value | {'profiles': [canonical(), canonical()]})
        with patch('importlib.util.spec_from_file_location', side_effect=AssertionError('No Python imports')):
            with self.assertRaises(PluginError):
                manager.load('fixture_profiles')
        self.assertIsNone(manager.records['fixture_profiles']['context'])
        self.assertFalse((self.root / 'installation/plugin_data').exists())

    def test_existing_preflight_checks_separate_engine_version_disable_and_failure(self):
        self.engine()
        config = {'PLUGINS': {}}
        manager = self.manager(config_getter=lambda: config)
        assets = GameAssetRegistry()
        manager.register_game_assets(assets)
        profile = assets.get_profile('fixture_profiles:game')
        self.assertTrue(profile_capabilities(profile, assets, FormatRegistry())['write'])
        wrong = deepcopy(canonical())
        wrong['sources'][0]['archive']['version'] = '2.0.0'
        from scriptneko.sdk import profile_from_dict
        self.assertFalse(profile_capabilities(profile_from_dict(wrong), assets, FormatRegistry())['read'])
        config['PLUGINS']['fixture_engine'] = {'enabled': False}
        self.assertFalse(profile_capabilities(profile, assets, FormatRegistry())['read'])
        config['PLUGINS']['fixture_profiles'] = {'enabled': False}
        with self.assertRaises(GameAssetError):
            assets.get_profile('fixture_profiles:game')
        # A missing or failing engine never prevents data-only profile parsing.
        self.engine(broken=True)
        other = self.manager()
        unavailable = GameAssetRegistry()
        other.register_game_assets(unavailable)
        loaded = unavailable.get_profile('fixture_profiles:game')
        self.assertFalse(profile_capabilities(loaded, unavailable, FormatRegistry())['read'])

    def test_zip_inspection_accepts_pure_data_and_rejects_invalid_bundle_without_entrypoint(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary)
            self.assertEqual(inspect_archive(self.archive(), target), self.manifest)
            self.assertFalse((target / 'plugin.py').exists())
        for payload in (self.archive(include_data=False), self.archive(value=self.value | {'unknown': True}),
                        self.archive(manifest=self.manifest | {'entrypoint': 'plugin.py'})):
            with self.subTest(size=len(payload)), tempfile.TemporaryDirectory() as temporary, self.assertRaises(ProjectError):
                inspect_archive(payload, Path(temporary))

    def test_http_installation_publishes_data_only_package_disabled_and_without_state(self):
        import test_plugin_app as fixture

        app = self.enterContext(fixture.application_fixture(plugin_root=self.root / 'empty-bundled'))
        runtime = app.extensions['scriptneko']
        client = app.test_client()
        fixture.authenticate(client)
        response = client.post('/api/v1/settings/plugin-installations/preview',
            data={'file': (BytesIO(self.archive()), 'profiles.zip')})
        self.assertEqual(response.status_code, 200, response.json)
        installed = client.post('/api/v1/settings/plugin-installations', json={'preview_id': response.json['preview_id']})
        self.assertEqual(installed.status_code, 200, installed.json)
        self.assertIs(installed.json['enabled'], False)
        record = runtime.plugins.records['fixture_profiles']
        self.assertIsNone(record['context'])
        self.assertIsNone(record['state'])
        self.assertFalse((record['path'] / 'plugin.py').exists())
        with self.assertRaises(GameAssetError):
            runtime.game_assets.get_profile('fixture_profiles:game')
        row = client.get('/api/v1/settings/game-profiles').json['items'][0]
        self.assertEqual((row['name'], row['vndb_id'], row['catalog_state']), ('Generated game', 'v123', 'indexed'))
        self.assertIs(row['enabled'], False)


if __name__ == '__main__':
    unittest.main()
