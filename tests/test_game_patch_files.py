"""Additional patch intake uses disposable game archives and private staging."""
from hashlib import sha256
import json
import os
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import test_plugin_app as fixture
import test_game_asset_exports as export_fixture
import test_game_patch_releases as release_fixture
from scriptneko.adapters.game_patch_files import GamePatchFiles, PART_SIZE


class GamePatchFileTests(fixture.AppTestCase):
    setUp = export_fixture.NativeExportTests.setUp
    post = export_fixture.NativeExportTests.post
    ready = export_fixture.NativeExportTests.ready
    imported = export_fixture.NativeExportTests.imported
    translated_and_approved = export_fixture.NativeExportTests.translated_and_approved
    wait_export = export_fixture.NativeExportTests.wait_export
    export = export_fixture.NativeExportTests.export
    prepared = release_fixture.GamePatchReleaseTests.prepared
    builder = release_fixture.GamePatchReleaseTests.builder
    wait_patch = release_fixture.GamePatchReleaseTests.wait_patch

    def intake(self, files=None):
        self.prepared(translated=False)
        self.upload_id = uuid4().hex
        self.upload_url = f'/api/v1/projects/{self.project_id}/game-patch-files/{self.upload_id}'
        self.declared = files or [{'path': 'loader.exe', 'size': 6}, {'path': 'fonts/empty.bin', 'size': 0}]
        response = self.client.post(self.upload_url, json={'files': self.declared})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def put(self, index, offset, data):
        return self.client.put(f'{self.upload_url}/files/{index}?offset={offset}', data=data,
                               content_type='application/octet-stream')

    def sealed(self):
        response = self.client.post(self.upload_url + '/seal', json={})
        self.assertIn(response.status_code, (200, 202), response.json)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            value = self.client.get(self.upload_url).json
            if value['state'] != 'sealing':
                self.assertEqual(value['state'], 'sealed', value)
                return value
            time.sleep(.01)
        self.fail('Additional file sealing did not complete')

    def test_folder_paths_zero_bytes_durable_replay_and_opaque_executable(self):
        value = self.intake()
        self.assertEqual(value['received_size'], 0)
        self.assertEqual(value['part_size'], PART_SIZE)
        self.assertEqual(self.put(0, 0, b'MZdata').json['received_size'], 6)
        self.assertEqual(self.put(0, 0, b'MZdata').status_code, 200)
        sealed = self.sealed()
        self.assertEqual(sealed['files'][0]['sha256'], sha256(b'MZdata').hexdigest())
        self.assertEqual(sealed['files'][1]['sha256'], sha256(b'').hexdigest())
        again = GamePatchFiles(self.owner)
        self.assertEqual(again.status(1, self.project_id, self.upload_id), sealed)
        digest, files = again.resolve(1, self.project_id, self.upload_id)
        self.assertEqual(digest, sealed['receipt_digest'])
        self.assertEqual(files[0]['source'].read_bytes(), b'MZdata')
        self.assertEqual(files[1]['path'], 'fonts/empty.bin')
        self.assertNotIn(str(self.runtime.paths.root), json.dumps(sealed))
        self.assertEqual(self.client.post(self.upload_url, json={'files': self.declared}).json, sealed)
        self.assertEqual(self.put(0, 0, b'MZdata').status_code, 409)

    def test_offset_replay_bounds_and_unacknowledged_crash_tail(self):
        self.intake()
        self.assertEqual(self.put(0, 3, b'abc').status_code, 409)
        self.assertEqual(self.put(0, 0, b'MZd').status_code, 200)
        self.assertEqual(self.put(0, 0, b'bad').status_code, 409)
        self.assertEqual(self.put(0, 1, b'Zd').status_code, 200)
        self.assertEqual(self.put(0, 0, b'MZdata').status_code, 409)
        with self.owner.files._path(self.upload_id, 0).open('ab') as stream:
            stream.write(b'uncommitted')
        self.assertEqual(self.client.get(self.upload_url).json['received_size'], 3)
        self.assertEqual(self.put(0, 3, b'ata').status_code, 200)
        self.assertEqual(self.owner.files._path(self.upload_id, 0).read_bytes(), b'MZdata')
        self.assertEqual(self.put(0, 6, b'x').status_code, 409)
        self.assertEqual(self.put(0, 0, b'').status_code, 400)
        self.assertEqual(self.put(0, 0, b'x' * (PART_SIZE + 1)).status_code, 413)
        self.assertEqual(self.client.put(self.upload_url + '/files/0?offset=00', data=b'x',
                                       content_type='application/octet-stream').status_code, 400)

    def test_traversal_reserved_case_and_native_collisions_rejected(self):
        self.prepared(translated=False)
        base = f'/api/v1/projects/{self.project_id}/game-patch-files/'
        paths = ('../x.exe', '/x.exe', 'C:/x.exe', 'dir\\file.exe', '.scriptneko/x',
                 'aux.txt', 'dir./x', 'a//b', 'Cafe\u0301/x', 'a\x00b')
        for path in paths:
            response = self.client.post(base + uuid4().hex, json={'files': [{'path': path, 'size': 1}]})
            self.assertEqual(response.status_code, 400, (path, response.json))
        for files in ([{'path': 'A.exe', 'size': 1}, {'path': 'a.exe', 'size': 1}],
                      [{'path': 'font', 'size': 0}, {'path': 'font/file', 'size': 0}]):
            self.assertEqual(self.client.post(base + uuid4().hex, json={'files': files}).status_code, 400)
        response = self.client.post(base + uuid4().hex, json={'files': [{'path': 'SCENE.INT', 'size': 1}]})
        self.assertEqual((response.status_code, response.json['code']), (409, 'conflict'))
        self.assertEqual(self.client.post(base + uuid4().hex, json={'files': [{'path': 'x', 'size': True}]}).status_code, 400)
        self.assertEqual(self.client.post(base + uuid4().hex, json={'files': [{'path': 'x', 'size': 16 * 1024**3 + 1}]}).status_code, 400)

    def test_authority_ownership_csrf_and_request_shapes(self):
        self.intake()
        other = self.runtime.app.test_client()
        fixture.authenticate(other, admin=False)
        for method, suffix, arguments in (('get', '', {}), ('delete', '', {}),
                ('post', '/seal', {'json': {}}), ('put', '/files/0?offset=0', {'data': b'bad'})):
            self.assertEqual(getattr(other, method)(self.upload_url + suffix, **arguments).status_code, 403)
        anonymous = self.runtime.app.test_client()
        self.assertEqual(anonymous.get(self.upload_url).status_code, 401)
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2")
            work.commit()
        fixture.authenticate(other, admin=False)
        self.assertEqual(other.get(self.upload_url).status_code, 404)
        self.assertEqual(self.client.delete(self.upload_url, headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        self.assertEqual(self.client.post(self.upload_url + '/seal', json={'unexpected': True}).status_code, 400)
        self.assertEqual(self.client.get(self.upload_url + '?x=1').status_code, 400)
        self.assertEqual(self.client.delete(self.upload_url, json={}).status_code, 400)
        self.assertEqual(self.client.post(self.upload_url + '/seal', json={}).status_code, 409)

    def test_quotas_cancel_and_same_id_changed_intent(self):
        self.intake()
        self.assertEqual(self.client.post(self.upload_url, json={'files': [{'path': 'other', 'size': 1}]}).status_code, 409)
        base = self.upload_url.rsplit('/', 1)[0] + '/' + uuid4().hex
        self.assertEqual(self.client.post(base, json={'files': self.declared}).status_code, 409)
        self.put(0, 0, b'MZdata')
        result = self.client.delete(self.upload_url)
        self.assertEqual(result.json['state'], 'cancelled')
        self.assertFalse(self.owner.files._path(self.upload_id, 0).exists())
        self.assertEqual(self.client.delete(self.upload_url).json['state'], 'cancelled')
        with patch('scriptneko.adapters.game_patch_files.MAX_STORAGE', 1):
            self.assertEqual(self.client.post(base, json={'files': self.declared}).status_code, 413)
        with patch('scriptneko.adapters.game_patch_files.shutil.disk_usage') as disk:
            disk.return_value.free = 1
            self.assertEqual(self.client.post(base, json={'files': self.declared}).status_code, 507)
        self.assertEqual(self.client.post(base, json={'files': self.declared}).status_code, 200)

    def test_seal_resume_after_restart_and_corrupt_frozen_receipt(self):
        self.intake()
        self.put(0, 0, b'MZdata')
        with patch.object(self.owner.files.pool, 'submit'):
            self.assertEqual(self.client.post(self.upload_url + '/seal', json={}).json['state'], 'sealing')
        self.owner.files.running.clear()
        replacement = GamePatchFiles(self.owner)
        self.owner.files = replacement
        sealed = self.sealed()
        job = replacement._load(self.upload_id)
        job['files'][0]['sha256'] = '0' * 64
        replacement._save(job)
        response = self.client.get(self.upload_url)
        self.assertEqual((response.status_code, response.json['code']), (409, 'upload_changed'))
        self.assertNotEqual(sealed['files'][0]['sha256'], '0' * 64)

    def test_missing_committed_bytes_and_sealed_payload_changed_are_rejected(self):
        self.intake()
        self.put(0, 0, b'MZdata')
        self.owner.files._path(self.upload_id, 0).write_bytes(b'x')
        self.assertEqual(self.put(0, 0, b'MZdata').status_code, 409)
        self.assertIn(self.client.post(self.upload_url + '/seal', json={}).status_code, (200, 202))
        deadline = time.monotonic() + 10
        while self.client.get(self.upload_url).json['state'] == 'sealing' and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(self.client.get(self.upload_url).json['state'], 'failed')

    def test_frozen_release_extra_sources_cleanup_and_idempotent_replay(self):
        self.intake()
        self.put(0, 0, b'MZdata')
        sealed = self.sealed()
        self.body['extra_upload_id'] = self.upload_id
        def builder(destination, **values):
            self.assertEqual([row['path'] for row in values['extras']], ['loader.exe', 'fonts/empty.bin'])
            self.assertEqual(values['extras'][0]['source'].read_bytes(), b'MZdata')
            self.assertEqual(self.client.delete(self.upload_url).status_code, 409)
            return self.builder(destination, **values)
        with patch('scriptneko.game_patches.builder.create_package', side_effect=builder):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            self.wait_patch()
        intent = self.owner._intent(self.owner._load(self.body['operation_id']))
        self.assertEqual(intent['extra_receipt_digest'], sealed['receipt_digest'])
        self.assertEqual(self.client.delete(self.upload_url).json['state'], 'cancelled')
        self.assertEqual(self.client.post(self.url, json=self.body).json['state'], 'ready')
        changed = self.body | {'extra_upload_id': uuid4().hex}
        self.assertEqual(self.client.post(self.url, json=changed).status_code, 409)
        response = self.client.get(self.url + '/' + self.body['operation_id'] + '/download')
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_unsealed_or_other_project_upload_cannot_be_bound_to_release(self):
        self.intake()
        self.body['extra_upload_id'] = self.upload_id
        response = self.client.post(self.url, json=self.body)
        self.assertEqual((response.status_code, response.json['code']), (409, 'not_ready'))
        self.assertFalse(self.owner._directory(self.body['operation_id']).exists())

    def test_sealing_rejects_equal_size_corruption_of_acknowledged_parts(self):
        self.intake()
        self.put(0, 0, b'MZdata')
        self.owner.files._path(self.upload_id, 0).write_bytes(b'MZeviL')
        self.assertEqual(self.client.post(self.upload_url + '/seal', json={}).status_code, 202)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            value = self.client.get(self.upload_url).json
            if value['state'] != 'sealing':
                self.assertEqual(value['state'], 'failed', value)
                self.assertEqual(value['error']['code'], 'upload_changed')
                return
            time.sleep(.01)
        self.fail('Corrupt upload was not rejected')

    def test_first_receipt_failure_replays_same_id_without_blocking_admission(self):
        self.intake()
        self.client.delete(self.upload_url)
        identity = uuid4().hex
        url = self.upload_url.rsplit('/', 1)[0] + '/' + identity
        with patch.object(self.owner.files, '_save', side_effect=OSError('disposable write failure')):
            self.assertEqual(self.client.post(url, json={'files': self.declared}).status_code, 503)
        self.assertTrue(self.owner.files._directory(identity).is_dir())
        response = self.client.post(url, json={'files': self.declared})
        self.assertEqual((response.status_code, response.json['state']), (200, 'uploading'))

    def real_host_two_file_download(self):
        from scriptneko.game_patches import RUNTIME_VERSION
        from scriptneko.game_patches.package_build import runtime_resource
        from scriptneko.game_patches.reader import load_release

        # Validate the actual checked-in Windows runtime and its build receipt;
        # no package builder or runtime resource is replaced in this case.
        runtime_resource()
        self.intake()
        self.assertEqual(self.put(0, 0, b'MZdata').status_code, 200)
        sealed = self.sealed()
        self.body['extra_upload_id'] = self.upload_id
        response = self.client.post(self.url, json=self.body)
        self.assertEqual(response.status_code, 202, response.json)
        ready = self.wait_patch()
        self.assertEqual(ready['package']['runtime_version'], RUNTIME_VERSION)
        self.assertEqual(ready['package']['changed_files'], 2)
        frozen = self.owner._intent(self.owner._load(self.body['operation_id']))
        self.assertEqual(frozen['extra_receipt_digest'], sealed['receipt_digest'])

        download = self.client.get(self.url + '/' + self.body['operation_id'] + '/download')
        try:
            self.assertEqual(download.status_code, 200)
            package = self.runtime.paths.root / 'downloaded-two-file-patch.zip'
            package.write_bytes(download.get_data())
        finally:
            download.close()
        unpacked = self.runtime.paths.root / 'downloaded-offline-patch'
        unpacked.mkdir()
        with ZipFile(package) as archive:
            self.assertEqual(set(archive.namelist()), {'ScriptNekoPatcher.exe', 'README.txt'})
            for name in ('ScriptNekoPatcher.exe', 'README.txt'):
                (unpacked / name).write_bytes(archive.read(name))
        executable = unpacked / 'ScriptNekoPatcher.exe'
        manifest = load_release(executable)
        self.assertEqual([row['path'] for row in manifest['extras']], ['loader.exe', 'fonts/empty.bin'])
        self.assertTrue(all(row['payload'] is None for row in manifest['files']))
        return executable

    def test_real_host_builder_two_file_download_verifies_embedded_extras(self):
        self.real_host_two_file_download()

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_real_host_builder_two_file_download_installs_extras_and_restores(self):
        from scriptneko.game_patches.install import install_release, restore_originals
        executable = self.real_host_two_file_download()

        game = self.runtime.paths.root / 'disposable-host-extra-game'
        game.mkdir()
        for name, raw in self.inputs.items():
            (game / name).write_bytes(raw)
        original_loader = b'original local launcher, never execute'
        (game / 'loader.exe').write_bytes(original_loader)
        install_release(executable, game, backup=False)
        self.assertEqual((game / 'loader.exe').read_bytes(), b'MZdata')
        self.assertEqual((game / 'fonts/empty.bin').read_bytes(), b'')
        # Reapplying must preserve the first original, including when the
        # ordinary native archive backup checkbox is disabled.
        install_release(executable, game, backup=False)
        restore_originals(executable, game)
        self.assertEqual((game / 'loader.exe').read_bytes(), original_loader)
        self.assertFalse((game / 'fonts/empty.bin').exists())
        for name, raw in self.inputs.items():
            self.assertEqual((game / name).read_bytes(), raw)
