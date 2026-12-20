"""Language intent remains fixed across HTTP admission and native publication."""
from copy import deepcopy
import json
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
import test_game_asset_imports as intake
import test_game_asset_exports as delivery
from scriptneko.game_assets.workspace import load_workspace
from scriptneko.sdk import CodecRef, GameAssetError, GameAssetRule, GamePackage, GameProfile, NativeFile


class LocalePackage:
    codec_id, version, api_version, can_write = 'fixture:locale', '1.0.0', 2, True

    def validate_context(self, config, *, context):
        if (context.source_locale, context.target_locale) != ('en', 'pl'):
            raise GameAssetError('unsupported_locale', 'This generated edition requires en/pl')

    def inspect(self, sources, config, *, context):
        raise AssertionError('Admission must not inspect source streams')

    def read_member(self, sources, index, key, output, config, *, context):
        raise AssertionError('Admission must not read source streams')

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        raise AssertionError('Admission must not rebuild native files')


class NativeContextHostTests(fixture.AppTestCase):
    setUp = intake.NativeImportTests.setUp
    post = intake.NativeImportTests.post
    ready = intake.NativeImportTests.ready
    imported = delivery.NativeExportTests.imported
    wait_export = delivery.NativeExportTests.wait_export
    export = delivery.NativeExportTests.export

    def workspace_path(self):
        return self.service._directory(self.operation) / 'workspace' / 'workspace.json'

    def replace_context(self):
        path = self.workspace_path()
        original = path.read_bytes()
        value = json.loads(original)
        value['native_context']['target_locale'] = 'es'
        path.write_text(json.dumps(value), encoding='utf-8')
        return original

    def test_unsupported_pair_is_rejected_before_upload_allocation_or_disk_admission(self):
        self.runtime.game_assets.register_package_codec(LocalePackage())
        profile = GameProfile('fixture:locale-game', '1.0.0', 'Locale game', 'Generated', 'Fixture', (
            GamePackage('scene.int', CodecRef('fixture:locale', '1.0.0'),
                        tuple(NativeFile(name) for name in self.inputs), (GameAssetRule('*', 'passthrough'),)),))
        self.runtime.game_assets.register_game_profile(profile)
        values = self.values | {'profile_id': profile.profile_id, 'target_locale': 'es',
                                'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        with patch('scriptneko.adapters.native_game_uploads.shutil.disk_usage', side_effect=AssertionError('Disk admission')):
            response = self.client.post('/api/v1/game-assets/imports', json=values)
        self.assertEqual((response.status_code, response.json['code']), (400, 'unsupported_locale'))
        self.assertFalse(self.service._directory(self.operation).exists())

    def test_import_persists_pair_in_inspection_and_current_workspace(self):
        result = self.imported()
        expected = {'source_locale': 'en', 'target_locale': 'pl'}
        self.assertEqual(result['inspection']['native_context'], expected)
        workspace = load_workspace(self.workspace_path().parent)
        self.assertEqual(workspace.manifest['api_version'], 2)
        self.assertEqual(workspace.manifest['native_context'], expected)

    def test_foreign_workspace_pair_cannot_allocate_export_or_change_previous_delivery(self):
        self.imported()
        exporter = self.runtime.game_asset_exports
        prior_id, prior = self.export()
        path, _ = exporter.file(1, self.project_id, prior_id, 'scene.int')
        prior_bytes = path.read_bytes()
        original = self.replace_context()
        identity = uuid4().hex
        try:
            with self.assertRaises(GameAssetError) as error:
                exporter.prepare(1, self.project_id, identity, include_images=True)
            self.assertEqual(error.exception.code, 'lineage')
            self.assertFalse(self.service._directory(identity).exists())
            self.assertEqual(path.read_bytes(), prior_bytes)
            self.assertEqual(self.service._load(prior_id)['outputs'], prior['outputs'])
        finally:
            self.workspace_path().write_bytes(original)

    def test_workspace_replacement_during_export_fails_before_publication(self):
        self.imported()
        exporter = self.runtime.game_asset_exports
        identity = uuid4().hex
        original_workspace = self.workspace_path().read_bytes()
        verify = exporter._verify_outputs
        def replace_after_verification(directory, outputs, guard):
            verify(directory, outputs, guard)
            self.replace_context()
        try:
            with patch.object(exporter, '_verify_outputs', side_effect=replace_after_verification):
                exporter.prepare(1, self.project_id, identity, include_images=True)
                failed = self.wait_export(identity, 'failed')
            self.assertEqual(failed['error']['code'], 'lineage')
            self.assertEqual(failed['outputs'], [])
            self.assertFalse((self.service._directory(identity) / 'delivery').exists())
        finally:
            self.workspace_path().write_bytes(original_workspace)

    def test_changed_original_intent_is_not_recovered_from_project_metadata(self):
        self.imported()
        job = self.service._load(self.operation)
        changed = deepcopy(job)
        del changed['intent']['source_locale']
        self.service._save(changed)
        try:
            with self.assertRaises(GameAssetError) as error:
                self.runtime.game_asset_exports.prepare(1, self.project_id, uuid4().hex, include_images=True)
            self.assertEqual(error.exception.code, 'lineage')
        finally:
            self.service._save(job)
