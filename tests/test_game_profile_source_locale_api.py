"""Source-language admission through the real native-upload API."""
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4
import test_plugin_app as fixture
import test_game_asset_imports as native_fixture


class SourceLocaleApi(fixture.AppTestCase):
    setUp = native_fixture.NativeImportTests.setUp
    post = native_fixture.NativeImportTests.post
    ready = native_fixture.NativeImportTests.ready

    def test_exfat_rejected_before_native_job_or_upload(self):
        values = self.values | {'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        with patch('scriptneko.adapters.project_creations.filesystem_name', return_value='exFAT'), \
             patch('scriptneko.adapters.native_game_uploads.shutil.disk_usage', side_effect=AssertionError('Disk admission was reached')):
            response = self.client.post('/api/v1/game-assets/imports', json=values)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(response.json['code'], 'unsupported_filesystem')
        self.assertFalse(self.service._directory(self.operation).exists())

    def test_exfat_gate_does_not_interrupt_existing_native_operation(self):
        values = self.values | {'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        first = self.client.post('/api/v1/game-assets/imports', json=values)
        self.assertIn(first.status_code, (200, 202), first.json)
        with patch('scriptneko.adapters.project_creations.filesystem_name', return_value='exFAT'):
            replay = self.client.post('/api/v1/game-assets/imports', json=values)
        self.assertIn(replay.status_code, (200, 202), replay.json)
        self.assertEqual(replay.json['import_id'], self.operation)

    def test_rejected_before_operation_or_source_io_but_images_are_allowed(self):
        scoped = replace(self.profile, profile_id='fixture:russian-only', source_locales=('ru',))
        self.runtime.game_assets.register_game_profile(scoped)
        values = self.values | {'profile_id': scoped.profile_id, 'files': [
            {'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        with patch('scriptneko.adapters.native_game_uploads.shutil.disk_usage', side_effect=AssertionError('Disk admission was reached')):
            response = self.client.post('/api/v1/game-assets/imports', json=values)
        self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(response.json['code'], 'source_locale')
        self.assertFalse(self.service._directory(self.operation).exists())
        image_only = values | {'operation_id': uuid4().hex, 'import_kinds': ['image']}
        accepted = self.client.post('/api/v1/game-assets/imports', json=image_only)
        self.assertIn(accepted.status_code, (200, 202), accepted.json)

    def test_image_only_native_import_finishes_with_other_source_language(self):
        scoped = replace(self.profile, profile_id='fixture:russian-image-scope', source_locales=('ru',))
        self.runtime.game_assets.register_game_profile(scoped)
        self.values.update(profile_id=scoped.profile_id, source_locale='en', import_kinds=['image'])
        response = self.post()
        self.assertEqual(response.status_code, 202, response.json)
        result = self.ready()
        self.assertEqual((result['inspection']['dialogue'], result['inspection']['image']), (0, 1))
        self.assertEqual(result['source_locale'], 'en')
