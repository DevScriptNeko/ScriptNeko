# SPDX-License-Identifier: GPL-3.0-only
"""Patch release authority, durable lifecycle and frozen native export binding.

All sources and game profiles are tiny disposable fixture archives. The builder
is replaced only at its package boundary; native import/export stays real.
"""
from hashlib import sha256
import base64
import json
import os
from pathlib import Path
from threading import Event
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
import test_game_asset_exports as export_fixture
from test_game_patches import FIXTURE_LICENSE, synthetic_runtime
from scriptneko.adapters.game_patch_releases import GamePatchReleases
from scriptneko.sdk import GameAssetError


class GamePatchReleaseTests(fixture.AppTestCase):
    setUp = export_fixture.NativeExportTests.setUp
    post = export_fixture.NativeExportTests.post
    ready = export_fixture.NativeExportTests.ready
    imported = export_fixture.NativeExportTests.imported
    translated_and_approved = export_fixture.NativeExportTests.translated_and_approved
    wait_export = export_fixture.NativeExportTests.wait_export
    export = export_fixture.NativeExportTests.export

    def prepared(self, translated=True):
        self.translated_and_approved() if translated else self.imported()
        self.export_id, self.receipt = self.export()
        self.owner = self.runtime.game_patch_releases
        self.url = f'/api/v1/projects/{self.project_id}/game-patches'
        self.body = {'operation_id': uuid4().hex, 'export_id': self.export_id,
                     'branding': {'title': 'Fixture patch', 'version': '1.2', 'author': 'Fixture',
                         'accent': '#8b5cf6', 'welcome': 'Witaj', 'instructions': 'Wybierz folder gry.',
                         'changelog': 'Poprawki.', 'credits': 'Zespół', 'completion': 'Gotowe', 'banner': None}}

    def wait_patch(self, state='ready', identity=None):
        identity = identity or self.body['operation_id']
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            value = self.owner.status(1, self.project_id, identity)
            if value['state'] in ('ready', 'failed', 'cancelled'):
                self.assertEqual(value['state'], state, value)
                return value
            time.sleep(.02)
        self.fail('Patch release did not complete')

    def builder(self, destination, **values):
        values['checkpoint']()
        self.assertEqual(values['locale'], 'pl')
        self.assertEqual(set(values['originals']), set(self.inputs))
        for name, path in values['originals'].items():
            self.assertEqual(path.read_bytes(), self.inputs[name])
        self.assertEqual(values['plan']['project_id'], self.project_id)
        self.assertEqual({item['name'] for item in values['outputs']}, set(self.inputs))
        values['on_progress']({'phase': 'package', 'done': 1, 'total': 2,
                               'path': str(self.runtime.paths.root)})
        raw = b'fixture-zip-payload'
        destination.write_bytes(raw)
        return {'size': len(raw), 'sha256': sha256(raw).hexdigest(),
                'changed_files': 2, 'payload_size': len(raw), 'runtime_version': '1'}

    def schema(self, value):
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/game-patches.openapi.json').read_text('utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/Operation',
                             'components': document['components']}).validate(value)

    def test_ready_release_replay_download_events_and_strict_public_projection(self):
        self.prepared()
        with patch('scriptneko.game_patches.builder.create_package', side_effect=self.builder) as builder:
            response = self.client.post(self.url, json=self.body)
            self.assertEqual(response.status_code, 202, response.json)
            self.schema(response.json)
            ready = self.wait_patch()
            self.schema(ready)
            replay = self.client.post(self.url, json=self.body)
            self.assertEqual(replay.status_code, 200, replay.json)
            self.assertEqual(replay.json, ready)
            self.assertEqual(builder.call_count, 1)
        download = self.client.get(self.url + '/' + self.body['operation_id'] + '/download')
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.mimetype, 'application/zip')
        self.assertIn('attachment;', download.headers['Content-Disposition'])
        self.assertIn('Fixture-patch_scriptneko_patch_1.2.zip', download.headers['Content-Disposition'])
        self.assertEqual(download.get_data(), b'fixture-zip-payload')
        self.assertIn('no-store', download.headers['Cache-Control'])
        self.assertEqual(download.headers['X-Content-Type-Options'], 'nosniff')
        download.close()
        events = self.client.get(self.url + '/' + self.body['operation_id'] + '/events')
        self.assertEqual(events.status_code, 200)
        self.assertIn('event: progress', events.get_data(as_text=True))
        self.assertIn('"state": "ready"', events.get_data(as_text=True))
        events.close()
        self.assertNotIn(str(self.runtime.paths.root), json.dumps(ready))
        self.assertNotIn('branding', ready)

    def test_member_unauthenticated_other_project_and_other_admin_cannot_access(self):
        self.prepared()
        with patch('scriptneko.game_patches.builder.create_package', side_effect=self.builder):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            self.wait_patch()
        stranger = self.runtime.app.test_client()
        fixture.authenticate(stranger, admin=False)
        base = self.url + '/' + self.body['operation_id']
        for suffix in ('', '/download', '/events'):
            self.assertEqual(stranger.get(base + suffix).status_code, 403)
        self.assertEqual(stranger.post(self.url, data='x' * 100, content_type='application/json').status_code, 403)
        self.assertEqual(stranger.post(base + '/cancel', json={}).status_code, 403)
        anonymous = self.runtime.app.test_client()
        self.assertEqual(anonymous.get(base).status_code, 401)
        self.assertEqual(self.client.get(f'/api/v1/projects/{fixture.project_id()}/game-patches/{self.body["operation_id"]}').status_code, 404)
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2")
            work.commit()
        fixture.authenticate(stranger, admin=False)
        self.assertEqual(stranger.get(base).status_code, 404)
        self.assertEqual(stranger.get(base + '/download').status_code, 404)

    def test_changed_intent_conflicts_and_malformed_bodies_do_not_create_jobs(self):
        self.prepared()
        with patch('scriptneko.game_patches.builder.create_package', side_effect=self.builder):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            self.wait_patch()
        changed = self.body | {'branding': self.body['branding'] | {'version': '2'}}
        self.assertEqual(self.client.post(self.url, json=changed).status_code, 409)
        for value in (None, [], {}, self.body | {'unknown': True}, self.body | {'export_id': '../bad'},
                      self.body | {'operation_id': 'A' * 32}, self.body | {'branding': {'banner': {'mime': 'text/html', 'data': 'eA=='}}}):
            response = self.client.post(self.url, json=value)
            self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.client.post(self.url + '?x=1', json=self.body).status_code, 400)
        self.assertEqual(self.client.post(self.url, data='{}', content_type='text/plain').status_code, 400)
        self.assertEqual(self.client.post(self.url, data=b' ' * (4 * 1024**2 + 1), content_type='application/json').status_code, 413)

    def test_changed_export_output_or_original_is_rejected(self):
        self.prepared()
        output, _ = self.runtime.game_asset_exports.file(1, self.project_id, self.export_id, 'scene.int')
        output.write_bytes(b'changed')
        response = self.client.post(self.url, json=self.body)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(response.json['code'], 'output_changed')
        self.assertFalse(self.owner._directory(self.body['operation_id']).exists())

    def test_worker_checks_each_delivery_against_one_snapshot_then_reauthorizes(self):
        from scriptneko.adapters import game_patch_releases as releases
        self.prepared()
        exports = self.runtime.game_asset_exports
        admission = self.owner._context(1, self.project_id, self.export_id, verify_outputs=False)[0]
        with patch.object(exports, '_ready_job', wraps=exports._ready_job) as ready, \
                patch.object(exports, '_bound_source_receipt', wraps=exports._bound_source_receipt) as source, \
                patch.object(exports, 'file', side_effect=AssertionError('per-file receipt lookup')), \
                patch.object(releases, '_file_hash', wraps=releases._file_hash) as hashed:
            result = self.owner._context(1, self.project_id, self.export_id, expected=admission)
        self.assertEqual(ready.call_count, 2)
        source.assert_called_once()
        self.assertEqual([call.args[0] for call in hashed.call_args_list], [o['path'] for o in result[2]])
        self.assertEqual([{k:v for k,v in row.items() if k != 'path'} for row in result[2]],
                         self.receipt['outputs'])
        # A queued operation from an older installation has no delivery hash.
        legacy = {key: value for key, value in admission.items() if key != 'outputs_hash'}
        self.assertEqual(self.owner._context(1, self.project_id, self.export_id, expected=legacy)[0], legacy)

    def test_switching_an_already_read_output_receipt_during_streaming_fails(self):
        from scriptneko.adapters import game_patch_releases as releases
        self.prepared()
        original = releases._file_hash
        switched = []

        def switch(path, checkpoint):
            digest = original(path, checkpoint)
            if not switched:
                job = self.service._load(self.export_id)
                self.assertGreater(len(job['outputs']), 1)
                job['outputs'][0]['sha256'] = '0' * 64
                self.service._save(job)
                switched.append(path)
            return digest

        with patch.object(releases, '_file_hash', side_effect=switch), self.assertRaises(GameAssetError) as rejected:
            self.owner._context(1, self.project_id, self.export_id)
        self.assertEqual(len(switched), 1)
        self.assertEqual(rejected.exception.code, 'output_changed')

    def test_changed_delivery_receipt_between_build_and_publication_is_rejected(self):
        self.prepared()

        def changed(destination, **values):
            result = self.builder(destination, **values)
            job = self.service._load(self.export_id)
            job['outputs'][0]['sha256'] = '0' * 64
            self.service._save(job)
            return result

        with patch('scriptneko.game_patches.builder.create_package', side_effect=changed):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            failed = self.wait_patch('failed')
        self.assertEqual(failed['error']['code'], 'source_changed')
        self.assertFalse((self.owner._directory(self.body['operation_id']) / 'patch.zip').exists())

    def test_worker_rejects_same_length_delivery_tamper_before_builder(self):
        self.prepared()
        path, item = self.runtime.game_asset_exports.file(1, self.project_id, self.export_id, 'scene.int')
        path.write_bytes(b'x' * item['size'])
        with patch('scriptneko.game_patches.builder.create_package') as builder:
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            failed = self.wait_patch('failed')
            builder.assert_not_called()
        self.assertEqual(failed['error']['code'], 'output_changed')

    def test_package_tamper_is_not_downloaded(self):
        self.prepared()
        with patch('scriptneko.game_patches.builder.create_package', side_effect=self.builder):
            self.client.post(self.url, json=self.body)
            self.wait_patch()
        path = self.owner._directory(self.body['operation_id']) / 'patch.zip'
        path.write_bytes(b'x' * path.stat().st_size)
        response = self.client.get(self.url + '/' + self.body['operation_id'] + '/download')
        self.assertEqual((response.status_code, response.json['code']), (409, 'output_changed'))

    def test_original_tamper_fails_worker_before_builder(self):
        self.prepared()
        _, _, workspace, _ = self.runtime.game_asset_exports._source(1, self.project_id)
        original = workspace.root / workspace.manifest['sources'][0]['original_path']
        original.write_bytes(b'x' * original.stat().st_size)
        with patch('scriptneko.game_patches.builder.create_package', side_effect=AssertionError('Tampered original reached builder')):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            failed = self.wait_patch('failed')
        self.assertEqual(failed['error']['code'], 'source_changed')

    def test_export_must_be_ready_and_from_same_current_project(self):
        self.prepared()
        wrong_export = self.body | {'export_id': self.operation}
        response = self.client.post(self.url, json=wrong_export)
        self.assertEqual(response.status_code, 404, response.json)
        changed = self.service._load(self.export_id)
        changed['state'] = 'preparing'
        self.service._save(changed)
        response = self.client.post(self.url, json=self.body)
        self.assertEqual(response.status_code, 404, response.json)
        self.assertFalse(self.owner._directory(self.body['operation_id']).exists())

    def test_only_one_release_and_cancellation_waits_for_worker_exit(self):
        self.prepared()
        entered, proceed = Event(), Event()
        def stalled(destination, **values):
            entered.set()
            self.assertTrue(proceed.wait(10))
            values['checkpoint']()
            return self.builder(destination, **values)
        try:
            with patch('scriptneko.game_patches.builder.create_package', side_effect=stalled):
                self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
                self.assertTrue(entered.wait(10))
                other = self.client.post(self.url, json=self.body | {'operation_id': uuid4().hex})
                self.assertEqual((other.status_code, other.json['code']), (409, 'busy'))
                base = self.url + '/' + self.body['operation_id']
                self.assertEqual(self.client.post(base + '/cancel', json={'bad': True}).status_code, 400)
                response = self.client.post(base + '/cancel', json={})
                self.assertEqual(response.json['state'], 'cancelling')
                self.assertFalse(response.json['can_cancel'])
                self.assertEqual(self.client.get(base + '/download').status_code, 409)
                proceed.set()
                self.wait_patch('cancelled')
        finally:
            proceed.set()
        self.assertFalse((self.owner._directory(self.body['operation_id']) / 'patch.zip').exists())

    def test_project_change_during_build_cannot_publish(self):
        self.prepared()
        def changed(destination, **values):
            result = self.builder(destination, **values)
            with self.runtime.project_work(write=True) as work:
                work.connection.execute('''UPDATE translator_editor_entries SET target_text='changed', revision=revision+1
                    WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)''', (self.project_id,))
                work.commit()
            return result
        with patch('scriptneko.game_patches.builder.create_package', side_effect=changed):
            self.client.post(self.url, json=self.body)
            failed = self.wait_patch('failed')
        self.assertEqual(failed['error']['code'], 'snapshot_changed')
        self.assertNotIn(str(self.runtime.paths.root), json.dumps(failed))
        self.assertFalse((self.owner._directory(self.body['operation_id']) / 'patch.zip').exists())

    def test_owner_revocation_during_build_fails_before_publication(self):
        self.prepared()
        def revoked(destination, **values):
            result = self.builder(destination, **values)
            with self.runtime.project_work(write=True) as work:
                work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
                work.commit()
            return result
        with patch('scriptneko.game_patches.builder.create_package', side_effect=revoked):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            deadline = time.monotonic() + 10
            while self.body['operation_id'] in self.owner.running and time.monotonic() < deadline:
                time.sleep(.02)
            failed = self.owner._load(self.body['operation_id'])
        self.assertEqual(failed['state'], 'failed')
        self.assertIn(failed['error']['code'], ('forbidden', 'unauthenticated'))
        self.assertFalse((self.owner._directory(self.body['operation_id']) / 'patch.zip').exists())

    def test_orphan_preparation_resumes_same_frozen_intent_and_cancelled_orphan_does_not_build(self):
        self.prepared()
        # Simulate a process lost before executor admission without touching
        # another application's threads or the live installation.
        with patch.object(self.owner.pool, 'submit') as submit:
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
            self.assertEqual(submit.call_count, 1)
        self.owner.running.clear()
        recovered = GamePatchReleases(self.runtime)
        with patch('scriptneko.game_patches.builder.create_package', side_effect=self.builder):
            recovered.status(1, self.project_id, self.body['operation_id'])
            self.owner = recovered
            self.wait_patch()
        self.assertEqual(recovered._intent(recovered._load(self.body['operation_id']))['export_id'], self.export_id)
        second = self.body | {'operation_id': uuid4().hex}
        with patch.object(recovered.pool, 'submit'):
            recovered.prepare(1, self.project_id, second)
        recovered.running.clear()
        job = recovered._load(second['operation_id'])
        job['state'] = 'cancelling'
        recovered._save(job)
        again = GamePatchReleases(self.runtime)
        with patch('scriptneko.game_patches.builder.create_package', side_effect=AssertionError('Cancelled orphan executed')):
            self.assertEqual(again.status(1, self.project_id, second['operation_id'])['state'], 'cancelled')

    def http_real_delta_package(self):
        self.prepared()
        self.body['branding']['readme_text'] = 'Moje instrukcje instalacji 日本語.\nUruchom plik EXE.'
        from scriptneko.game_patches.reader import load_release
        resource = self.runtime.paths.root / 'fixture-runtime.exe'
        # A trusted test resource replaces only the prebuilt GUI executable.
        # Real builder, deltas, manifests and offline native installer run below.
        resource.write_bytes(synthetic_runtime())
        evidence = {'size': resource.stat().st_size, 'sha256': sha256(resource.read_bytes()).hexdigest()}
        with patch('scriptneko.game_patches.package_build.runtime_resource', return_value=(resource, evidence)), patch(
                'scriptneko.game_patches.package_build._runtime_notice', return_value=FIXTURE_LICENSE):
            response = self.client.post(self.url, json=self.body)
            self.assertEqual(response.status_code, 202, response.json)
            ready = self.wait_patch()
        self.schema(ready)
        self.assertEqual(ready['package']['changed_files'], 2)
        package, _ = self.owner.download(1, self.project_id, self.body['operation_id'])
        unpacked = self.runtime.paths.root / 'fixture-offline-patch'
        unpacked.mkdir()
        with ZipFile(package) as archive:
            names = set(archive.namelist())
            self.assertEqual(names, {'ScriptNekoPatcher.exe', 'README.txt'})
            readme = archive.read('README.txt')
            self.assertTrue(readme.startswith(self.body['branding']['readme_text'].encode('utf-8')))
            self.assertTrue(readme.endswith(FIXTURE_LICENSE))
            self.assertNotIn('scene.int', names)
            self.assertNotIn('image.int', names)
            self.assertTrue(all('..' not in Path(name).parts and not Path(name).is_absolute() for name in names))
            archive.extractall(unpacked)
        executable = unpacked / 'ScriptNekoPatcher.exe'
        manifest = load_release(executable)
        self.assertEqual(manifest['locale'], 'pl')
        self.assertEqual({row['name'] for row in manifest['files']}, set(self.inputs))
        return executable

    def test_http_release_real_delta_builder_and_verified_two_file_download(self):
        self.http_real_delta_package()

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_http_release_real_delta_builder_offline_install_and_restore(self):
        from scriptneko.game_patches.install import install_release, restore_originals
        executable = self.http_real_delta_package()
        game = self.runtime.paths.root / 'fixture-game-installation'
        game.mkdir()
        for name, raw in self.inputs.items():
            (game / name).write_bytes(raw)
        install_release(executable, game, backup=True)
        for name in self.inputs:
            exported, _ = self.runtime.game_asset_exports.file(1, self.project_id, self.export_id, name)
            self.assertEqual((game / name).read_bytes(), exported.read_bytes())
        restore_originals(executable, game)
        for name, raw in self.inputs.items():
            self.assertEqual((game / name).read_bytes(), raw)

    def test_banner_intent_is_separate_and_progress_writes_are_throttled(self):
        self.prepared()
        from test_game_asset_workspace import png
        self.body['branding']['banner'] = {'mime': 'image/png',
                                           'data': base64.b64encode(png('red')).decode('ascii')}
        with patch.object(self.owner.pool, 'submit'):
            self.assertEqual(self.client.post(self.url, json=self.body).status_code, 202)
        identity = self.body['operation_id']
        job = self.owner._load(identity)
        self.assertNotIn('intent', job)
        self.assertRegex(job['intent_digest'], r'^[a-f0-9]{64}$')
        job_raw = (self.owner._directory(identity) / 'job.json').read_text('utf-8')
        intent_path = self.owner._directory(identity) / 'intent.json'
        frozen = self.owner._intent(job)
        self.assertLess(len(job_raw.encode('utf-8')), 8192)
        self.assertNotIn('banner', job_raw)
        self.assertNotIn(frozen['branding']['banner']['data'], job_raw)
        self.assertIn(frozen['branding']['banner']['data'], intent_path.read_text('utf-8'))
        with patch.object(self.owner, '_save', wraps=self.owner._save) as save:
            with patch('scriptneko.adapters.game_patch_releases.monotonic', return_value=100):
                self.owner._progress(job, {'phase': 'delta', 'done': 1, 'total': 1000})
                for done in range(2, 21):
                    self.owner._progress(job, {'phase': 'delta', 'done': done, 'total': 1000})
                self.assertEqual(save.call_count, 1)
            with patch('scriptneko.adapters.game_patch_releases.monotonic', return_value=100.26):
                self.owner._progress(job, {'phase': 'delta', 'done': 21, 'total': 1000})
                self.owner._progress(job, {'phase': 'packaging', 'done': 1, 'total': 100})
                self.owner._progress(job, {'phase': 'packaging', 'done': 100, 'total': 100})
                self.owner._progress(job, {'phase': 'packaging', 'done': 100, 'total': 100})
                self.assertEqual(save.call_count, 4)
        self.owner.running.clear()
        self.assertEqual(self.owner.cancel(1, self.project_id, identity)['state'], 'cancelled')
