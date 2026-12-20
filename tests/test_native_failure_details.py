"""Failure diagnostics use disposable native projects and never run a model."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
import test_game_asset_exports as exports
import test_game_patch_releases as patches
from scriptneko.adapters.native_failure_details import capture_failure, project_failure, safe_text
from scriptneko.formats import FormatError
from scriptneko.sdk import GameAssetError


class FailureRedactionTests(unittest.TestCase):
    def test_secrets_paths_headers_urls_and_tracebacks_are_redacted_and_bounded(self):
        text = ('codec failed: configured-secret\nAuthorization: Bearer abcdef\n'
                'api_key=opaque-key\nC:\\Users\\private name\\game.dat\n'
                '/home/private/game.dat\nhttps://private.example/path?token=secret\n'
                '"token": "json-secret"\nos.environ={"PRIVATE": "environment-value"}\n'
                'private@example.com 192.168.1.55\n'
                'File "C:\\private\\codec.py", line 123\n' + 'x' * 4000)
        result = safe_text(text, ['configured-secret'])
        for private in ('configured-secret', 'abcdef', 'opaque-key', 'private', 'codec.py',
                        'json-secret', 'environment-value', '192.168.1.55'):
            self.assertNotIn(private, result)
        self.assertIn('codec failed', result)
        self.assertLessEqual(len(result), 2000)

    def test_format_diagnostic_retains_machine_code_and_required_codec_identity(self):
        runtime = SimpleNamespace(config=SimpleNamespace(get_all=lambda: {}),
                                  plugins=SimpleNamespace(records={}))
        details = capture_failure(runtime, FormatError('unknown_format', 'Unknown format adapter', 'artemis:ast'))
        self.assertEqual(details['code'], 'unknown_format')
        self.assertEqual(details['exception'], 'FormatError')
        self.assertIn('artemis:ast', details['message'])
        runtime.config.get_all = lambda: (_ for _ in ()).throw(RuntimeError('unavailable'))
        self.assertNotIn('hidden-secret', capture_failure(runtime, RuntimeError('hidden-secret'))['message'])

    def test_non_failed_receipts_have_no_error_and_legacy_diagnostics_are_explicit(self):
        runtime = SimpleNamespace(config=SimpleNamespace(get_all=lambda: {}), plugins=SimpleNamespace(records={}))
        for state in ('ready', 'cancelled', 'cancelling', 'preparing'):
            self.assertIsNone(project_failure(runtime, {'state': state}, 'a' * 32, 'b' * 32)['diagnostic'])
        value = project_failure(runtime, {'state': 'failed', 'error': {'code': 'unavailable', 'message': 'Old generic error'},
                                          'progress': {'phase': 'snapshot'}}, 'a' * 32, 'b' * 32)
        self.assertTrue(value['diagnostic']['legacy'])


class NativeFailureDetailsTests(fixture.AppTestCase):
    setUp = exports.NativeExportTests.setUp
    post = exports.NativeExportTests.post
    ready = exports.NativeExportTests.ready
    imported = exports.NativeExportTests.imported
    wait_export = exports.NativeExportTests.wait_export
    export = exports.NativeExportTests.export

    def test_failed_export_details_are_private_redacted_and_do_not_resume_work(self):
        self.imported()
        owner = self.runtime.game_asset_exports
        identity = uuid4().hex
        with patch.object(owner, '_capture', side_effect=FormatError('unknown_format',
                'Unknown format adapter; api_key=secret-value', 'artemis:ast')):
            owner.prepare(1, self.project_id, identity, include_images=True)
            failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'unknown_format')
        url = f'/api/v1/projects/{self.project_id}/game-assets/exports/{identity}/diagnostics'
        with patch.object(self.service.pool, 'submit', side_effect=AssertionError('Diagnostics resumed work')):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['diagnostic']['exception'], 'FormatError')
        self.assertIn('artemis:ast', response.json['diagnostic']['message'])
        self.assertNotIn('secret-value', json.dumps(response.json))
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.client.get(url + '?path=private').status_code, 400)
        self.assertEqual(self.client.get(url, data='body').status_code, 400)
        self.assertEqual(self.runtime.app.test_client().get(url).status_code, 401)
        outsider = self.runtime.app.test_client()
        fixture.authenticate(outsider, admin=False)
        self.assertEqual(outsider.get(url).status_code, 403)
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2")
            work.commit()
        fixture.authenticate(outsider, admin=False)
        self.assertEqual(outsider.get(url).status_code, 404)
        self.assertEqual(self.client.get(url.replace(self.project_id, fixture.project_id())).status_code, 404)

    def test_streamed_texture_error_code_survives_export_receipt_and_diagnostics(self):
        self.imported()
        owner = self.runtime.game_asset_exports
        identity = uuid4().hex
        with patch.object(owner, '_capture', side_effect=GameAssetError(
                'stream_write_unsupported', 'Streamed texture write is unsupported')):
            owner.prepare(1, self.project_id, identity, include_images=True)
            failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'stream_write_unsupported')
        url = f'/api/v1/projects/{self.project_id}/game-assets/exports/{identity}/diagnostics'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['diagnostic']['code'], 'stream_write_unsupported')

    def test_bc1_alpha_error_code_survives_export_receipt_and_diagnostics(self):
        self.imported()
        owner = self.runtime.game_asset_exports
        identity = uuid4().hex
        with patch.object(owner, '_capture', side_effect=GameAssetError(
                'bc1_alpha_ambiguous', 'This texture requires fully opaque BC1 pixels')):
            owner.prepare(1, self.project_id, identity, include_images=True)
            failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'bc1_alpha_ambiguous')
        url = f'/api/v1/projects/{self.project_id}/game-assets/exports/{identity}/diagnostics'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['diagnostic']['code'], 'bc1_alpha_ambiguous')

    def test_bc1_palette_error_code_survives_export_receipt_and_diagnostics(self):
        self.imported()
        owner = self.runtime.game_asset_exports
        identity = uuid4().hex
        with patch.object(owner, '_capture', side_effect=GameAssetError(
                'bc1_palette_unsupported', 'This image uses colors outside the original BC1 block palette')):
            owner.prepare(1, self.project_id, identity, include_images=True)
            failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'bc1_palette_unsupported')
        url = f'/api/v1/projects/{self.project_id}/game-assets/exports/{identity}/diagnostics'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['diagnostic']['code'], 'bc1_palette_unsupported')

    def test_source_missing_is_explicit_and_cancelled_or_pending_details_do_not_admit_work(self):
        self.imported()
        owner = self.runtime.game_asset_exports
        _, _, workspace, publication = owner._source(1, self.project_id)
        document = next(a for a in workspace.manifest['assets'] if a['kind'] == 'dialogue')
        scenario = workspace.root / document['document_path']
        raw = scenario.read_bytes()
        scenario.unlink()
        identity = uuid4().hex
        owner.prepare(1, self.project_id, identity, include_images=False)
        failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'source_missing')
        scenario.write_bytes(raw)
        (workspace.root / workspace.manifest['sources'][0]['original_path']).unlink()
        identity = uuid4().hex
        owner.prepare(1, self.project_id, identity, include_images=False)
        self.assertEqual(self.wait_export(identity, 'failed')['error']['code'], 'source_missing')
        job = self.service._load(identity)
        url = f'/api/v1/projects/{self.project_id}/game-assets/exports/{identity}/diagnostics'
        for state in ('preparing', 'cancelled'):
            job.update(state=state, error=None)
            self.service._save(job)
            with patch.object(self.service.pool, 'submit', side_effect=AssertionError('Diagnostics resumed work')):
                self.assertIsNone(self.client.get(url).json['diagnostic'])


class PatchFailureDetailsTests(fixture.AppTestCase):
    setUp = exports.NativeExportTests.setUp
    post = exports.NativeExportTests.post
    ready = exports.NativeExportTests.ready
    imported = exports.NativeExportTests.imported
    wait_export = exports.NativeExportTests.wait_export
    export = exports.NativeExportTests.export
    prepared = patches.GamePatchReleaseTests.prepared
    translated_and_approved = exports.NativeExportTests.translated_and_approved
    wait_patch = patches.GamePatchReleaseTests.wait_patch

    def test_patch_worker_failure_keeps_sanitized_details_and_owner_authority(self):
        self.prepared(translated=False)
        with patch('scriptneko.game_patches.builder.create_package',
                   side_effect=RuntimeError('Fixture packing failed; password=private-password')):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            failed = self.wait_patch('failed')
        self.assertNotIn('private-password', json.dumps(failed))
        url = self.url + '/' + self.body['operation_id'] + '/diagnostics'
        with patch.object(self.owner.pool, 'submit', side_effect=AssertionError('Diagnostics resumed work')):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['diagnostic']['exception'], 'RuntimeError')
        self.assertIn('Fixture packing failed', response.json['diagnostic']['message'])
        self.assertFalse(response.json['diagnostic']['legacy'])
        self.assertEqual(self.runtime.app.test_client().get(url).status_code, 401)
        self.assertEqual(self.client.get(url + '?x=1').status_code, 400)

    def test_missing_original_rejection_includes_safe_structured_admission_details(self):
        self.prepared(translated=False)
        _, _, workspace, _ = self.runtime.game_asset_exports._source(1, self.project_id)
        original = workspace.root / workspace.manifest['sources'][0]['original_path']
        original.unlink()
        response = self.client.post(self.url, json=self.body)
        self.assertEqual(response.json['code'], 'source_missing')
        self.assertEqual(response.json['diagnostic']['phase'], 'admission')
        self.assertEqual(response.json['diagnostic']['exception'], 'GameAssetError')
        self.assertNotIn(str(self.runtime.paths.root), json.dumps(response.json))
        self.assertFalse(self.owner._directory(self.body['operation_id']).exists())
