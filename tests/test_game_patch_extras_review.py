"""Independent review cases for frozen uploads and release cancellation."""
from hashlib import sha256
from threading import Event
from unittest.mock import patch

import test_plugin_app as fixture
import test_game_asset_exports as export_fixture
import test_game_patch_files as upload_fixture
import test_game_patch_releases as release_fixture
from test_game_patches import FIXTURE_LICENSE, synthetic_runtime


class ExtraReleaseReviewTests(fixture.AppTestCase):
    setUp = export_fixture.NativeExportTests.setUp
    post = export_fixture.NativeExportTests.post
    ready = export_fixture.NativeExportTests.ready
    imported = export_fixture.NativeExportTests.imported
    translated_and_approved = export_fixture.NativeExportTests.translated_and_approved
    wait_export = export_fixture.NativeExportTests.wait_export
    export = export_fixture.NativeExportTests.export
    prepared = release_fixture.GamePatchReleaseTests.prepared
    wait_patch = release_fixture.GamePatchReleaseTests.wait_patch
    builder = release_fixture.GamePatchReleaseTests.builder
    intake = upload_fixture.GamePatchFileTests.intake
    put = upload_fixture.GamePatchFileTests.put
    sealed = upload_fixture.GamePatchFileTests.sealed

    def test_equal_size_sealed_bytes_changed_before_real_builder_publish_nothing(self):
        self.intake()
        self.put(0, 0, b'MZdata')
        sealed = self.sealed()
        self.body['extra_upload_id'] = self.upload_id
        source = self.owner.files._path(self.upload_id, 0)
        source.write_bytes(b'MZevil')
        runtime = self.runtime.paths.root / 'review-runtime.exe'
        runtime.write_bytes(synthetic_runtime())
        evidence = {'size': runtime.stat().st_size, 'sha256': sha256(runtime.read_bytes()).hexdigest()}
        with patch('scriptneko.game_patches.package_build.runtime_resource', return_value=(runtime, evidence)), \
                patch('scriptneko.game_patches.package_build._runtime_notice', return_value=FIXTURE_LICENSE):
            response = self.client.post(self.url, json=self.body)
            self.assertEqual(response.status_code, 202, response.json)
            failed = self.wait_patch(state='failed')
        self.assertEqual(failed['error']['code'], 'output_changed')
        self.assertEqual(self.owner._intent(self.owner._load(self.body['operation_id']))['extra_receipt_digest'],
                         sealed['receipt_digest'])
        self.assertFalse((self.owner._directory(self.body['operation_id']) / 'patch.zip').exists())
        self.assertEqual(self.client.get(self.url + '/' + self.body['operation_id'] + '/download').status_code, 409)

    def test_upload_delete_waits_for_release_cancellation_worker_exit(self):
        self.intake()
        self.put(0, 0, b'MZdata')
        self.sealed()
        self.body['extra_upload_id'] = self.upload_id
        entered, proceed = Event(), Event()

        def blocked_builder(destination, **values):
            entered.set()
            self.assertTrue(proceed.wait(10), 'Review worker was not released')
            values['checkpoint']()
            raise AssertionError('Cancelled release must not publish')

        with patch('scriptneko.game_patches.builder.create_package', side_effect=blocked_builder):
            self.addCleanup(proceed.set)
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            self.assertTrue(entered.wait(10))
            source = self.owner.files._path(self.upload_id, 0)
            self.assertEqual(self.client.delete(self.upload_url).status_code, 409)
            cancel_url = self.url + '/' + self.body['operation_id'] + '/cancel'
            self.assertEqual(self.client.post(cancel_url, json={}).json['state'], 'cancelling')
            self.assertEqual(self.client.delete(self.upload_url).status_code, 409)
            self.assertEqual(source.read_bytes(), b'MZdata')
            proceed.set()
            self.wait_patch(state='cancelled')
        self.assertEqual(self.client.delete(self.upload_url).json['state'], 'cancelled')
        self.assertFalse(source.exists())
        self.assertFalse((self.owner._directory(self.body['operation_id']) / 'patch.zip').exists())

    def test_frozen_extra_receipt_cannot_be_changed_to_other_upload_on_replay(self):
        self.intake()
        self.put(0, 0, b'MZdata')
        self.sealed()
        self.body['extra_upload_id'] = self.upload_id
        with patch.object(self.owner.pool, 'submit'):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
        changed = self.body | {'extra_upload_id': 'f' * 32}
        response = self.client.post(self.url, json=changed)
        self.assertEqual((response.status_code, response.json['code']), (409, 'conflict'))
        self.assertEqual(self.client.delete(self.upload_url).status_code, 409)
        self.owner.running.discard(self.body['operation_id'])
        self.assertEqual(self.owner.cancel(1, self.project_id, self.body['operation_id'])['state'], 'cancelled')
        self.assertEqual(self.client.delete(self.upload_url).json['state'], 'cancelled')
