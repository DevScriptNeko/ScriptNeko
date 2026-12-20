"""Native public HTTP lifecycle responses conform to the published contract."""
from hashlib import sha256
import json
from pathlib import Path
import time
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as host_fixture
import test_game_asset_imports as import_fixture


class GameAssetsOpenAPITests(host_fixture.AppTestCase):
    setUp = import_fixture.NativeImportTests.setUp
    post = import_fixture.NativeImportTests.post
    ready = import_fixture.NativeImportTests.ready

    def check(self, schema, value):
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/game-assets.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/' + schema,
                              'components': document['components']}).validate(value)

    def imported(self):
        response = self.post()
        self.assertEqual(response.status_code, 202, response.json)
        self.check('Operation', response.json)
        value = self.ready()
        self.check('Operation', value)
        return value['project']['id']

    def test_manifest_transport_allows_large_json_but_remains_bounded(self):
        # Legal JSON serialization can exceed 64 KiB before its bounded
        # descriptors are parsed. The native manifest has its own ceiling;
        # unrelated HTTP endpoints keep their existing limits.
        manifest = self.values | {'files': [
            {'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        encoded = json.dumps(manifest).encode()
        # Documented native manifest envelope: 64 MiB, independent of binary
        # part limits. Exercise the accepted boundary and one byte over it.
        raw = encoded + b' ' * (64 * 1024**2 - len(encoded))
        response = self.client.post('/api/v1/game-assets/imports',
                                    data=raw, content_type='application/json')
        self.assertEqual(response.status_code, 202, response.json)
        self.assertEqual(response.json['state'], 'receiving')
        self.check('Operation', response.json)
        oversized = self.client.post('/api/v1/game-assets/imports',
            data=raw + b' ', content_type='application/json')
        self.assertEqual(oversized.status_code, 413, oversized.json)
        self.assertEqual(oversized.json['code'], 'limit')
        self.assertEqual(self.service._load(self.operation)['state'], 'receiving')

    def wait_export(self, identity):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            response = self.client.get('/api/v1/game-assets/imports/' + identity)
            self.assertEqual(response.status_code, 200, response.json)
            self.check('Operation', response.json)
            if response.json['state'] in ('ready', 'failed'):
                return response.json
            time.sleep(.02)
        self.fail('Native export did not reach a terminal state')

    def test_profile_catalog_import_replay_and_terminal_events_conform(self):
        catalog = self.client.get('/api/v1/game-assets/profiles')
        self.assertEqual(catalog.status_code, 200, catalog.json)
        for profile in catalog.json['items']:
            self.check('Profile', profile)
        project_id = self.imported()
        replay = self.post()
        self.assertEqual(replay.status_code, 200, replay.json)
        self.check('Operation', replay.json)
        self.assertEqual(replay.json['project']['id'], project_id)
        event = self.client.get('/api/v1/game-assets/imports/' + self.operation + '/events')
        self.assertEqual(event.status_code, 200)
        self.assertEqual(event.mimetype, 'text/event-stream')
        payloads = [json.loads(line[6:]) for line in event.get_data(as_text=True).splitlines() if line.startswith('data: ')]
        event.close()
        self.assertEqual(len(payloads), 1)
        self.check('Operation', payloads[0])
        self.assertEqual(payloads[0]['state'], 'ready')

    def test_export_prepare_ready_scope_and_verified_output_evidence_conform(self):
        project_id = self.imported()
        identity = uuid4().hex
        response = self.client.post(f'/api/v1/projects/{project_id}/game-assets/exports', json={'operation_id': identity, 'include_images': True})
        self.assertEqual(response.status_code, 202, response.json)
        self.check('Operation', response.json)
        self.assertEqual(response.json['source_import_id'], self.operation)
        self.assertIs(response.json['selection']['include_images'], True)
        ready = self.wait_export(identity)
        self.assertEqual(ready['state'], 'ready', ready)
        self.assertEqual(ready['project']['id'], project_id)
        self.assertEqual(ready['source_import_id'], self.operation)
        self.assertIs(ready['selection']['include_images'], True)
        self.assertEqual({item['name'] for item in ready['outputs']}, set(self.inputs))
        total = 0
        for output in ready['outputs']:
            download = self.client.get(f'/api/v1/projects/{project_id}/game-assets/exports/{identity}/files/{output["name"]}')
            self.assertEqual(download.status_code, 200)
            data = download.get_data()
            download.close()
            self.assertEqual(data, self.inputs[output['name']])
            self.assertEqual(len(data), output['size'])
            self.assertEqual(sha256(data).hexdigest(), output['sha256'])
            self.assertEqual(download.headers['X-Content-Type-Options'], 'nosniff')
            self.assertIn('no-store', download.headers['Cache-Control'])
            total += output['size']
        self.assertEqual(total, sum(map(len, self.inputs.values())))
        output = ready['outputs'][0]
        path, _ = self.runtime.game_asset_exports.file(1, project_id, identity, output['name'])
        path.write_bytes(path.read_bytes() + b'tampered')
        rejected = self.client.get(f'/api/v1/projects/{project_id}/game-assets/exports/{identity}/files/{output["name"]}')
        self.assertEqual(rejected.status_code, 409, rejected.json)
        self.check('Error', rejected.json)
        self.assertEqual(rejected.json['code'], 'output_changed')

    def test_failed_durable_export_is_a_valid_operation_with_safe_diagnostic(self):
        project_id = self.imported()
        self.runtime.templates.registry.get('fixture:text').version = '2.0.0'
        identity = uuid4().hex
        response = self.client.post(f'/api/v1/projects/{project_id}/game-assets/exports', json={'operation_id': identity, 'include_images': True})
        self.assertEqual(response.status_code, 202, response.json)
        self.check('Operation', response.json)
        failed = self.wait_export(identity)
        self.assertEqual(failed['state'], 'failed')
        self.assertEqual(failed['error']['code'], 'version')
        self.assertFalse(failed['outputs'])
        self.assertNotIn(str(self.runtime.paths.root), json.dumps(failed['error']))

    def test_export_requires_an_explicit_boolean_graphics_choice_without_legacy_request_shape(self):
        from unittest.mock import patch
        project_id = self.imported()
        url = f'/api/v1/projects/{project_id}/game-assets/exports'
        valid = {'operation_id': uuid4().hex, 'include_images': False}
        invalid = [{'operation_id': valid['operation_id']}, valid | {'path': 'C:/game'}, *(
            valid | {'include_images': value} for value in (0, 1, None, 'false', [], {}))]
        with patch.object(self.runtime.game_asset_exports, 'prepare') as prepare:
            for value in invalid:
                with self.subTest(value=value):
                    response = self.client.post(url, json=value)
                    self.assertEqual(response.status_code, 400, response.json)
                    self.check('Error', response.json)
            self.assertEqual(self.client.post(url + '?include_images=true', json=valid).status_code, 400)
            prepare.assert_not_called()
        response = self.client.post(url, json=valid)
        self.assertEqual(response.status_code, 202, response.json)
        self.assertIs(response.json['selection']['include_images'], False)
        self.check('Operation', response.json)
        ready = self.wait_export(valid['operation_id'])
        self.assertEqual(ready['state'], 'ready', ready)
        self.assertIs(ready['selection']['include_images'], False)
        self.assertEqual({output['name'] for output in ready['outputs']}, set(self.inputs))

    def test_errors_and_other_owner_requests_conform_without_job_disclosure(self):
        project_id = self.imported()
        invalid = self.client.post(f'/api/v1/projects/{project_id}/game-assets/exports', json={})
        self.assertEqual(invalid.status_code, 400, invalid.json)
        self.check('Error', invalid.json)
        bad_query = self.client.get('/api/v1/game-assets/profiles?unexpected=1')
        self.assertEqual(bad_query.status_code, 400, bad_query.json)
        self.check('Error', bad_query.json)
        other_id = host_fixture.data().user('other-native-admin', 'disposable-password', 'admin')
        other = self.runtime.app.test_client()
        with other.session_transaction() as session:
            session.update(host_fixture.seed_session(host_fixture.credential_user(other_id)))
        response = other.get('/api/v1/game-assets/imports/' + self.operation)
        self.assertEqual(response.status_code, 404, response.json)
        self.check('Error', response.json)
        self.assertNotIn('project', response.json)
