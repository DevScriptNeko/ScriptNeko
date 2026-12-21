"""Real factory/session/CSRF boundaries for durable portable package resources."""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
import unittest
from uuid import uuid4
from zipfile import ZipFile

import test_plugin_app as host_fixture
import test_project_packages as engine_fixture
import test_project_package_transfers as transfer_fixture
from scriptneko.adapters.persistence.sqlite import connect


BASE = '/api/v1/project-packages'


class ProjectPackageHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = engine_fixture.ProjectPackagesTests()
        source.setUp()
        try:
            source.seed_complete()
            cls.archive = source.export(include_chat=True).path.read_bytes()
            for identity, state in (('historical-ai-1', 'completed'), ('historical-ai-2', 'failed')):
                source.conn.execute('''INSERT INTO translation_jobs(id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,document_id,source_context,state,created_at,updated_at)
                    VALUES (?,'Source','a.json',?,1,'synthetic','hash',?,'doc','{"version":1,"document_id":"doc"}',?,1,2)''',
                    (identity, source.project, json.dumps({'api_key': 'private-provider-key',
                        'settings': {'model': 'synthetic-model', 'api_key': 'private-settings-key'}}), state))
            evidence = dict(request=dict(system='Frozen instructions', user='u10::SPEAKER_FEMALE::Frozen literal source',
                source_locale='ja', target_locale='pl', timeout=120, headers={'Authorization': 'private-transport-key'}),
                rows=[dict(unit_id='u10', speaker='alice', character_name='Frozen Alice', source='Frozen literal source')])
            source.conn.execute("INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count,result) VALUES ('historical-batch','historical-ai-1',0,?,'applied','private-local-receipt',1,?)",
                                (json.dumps(evidence), json.dumps({'u10': 'Frozen target'})))
            source.conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at,finished_at,response_text,response_tokens) VALUES ('historical-attempt','historical-batch',1,'received',1,2,'Frozen response',12)")
            source.conn.commit()
            package = source.export(include_ai_history=True)
            cls.ai_archive = package.path.read_bytes()
            cls.ai_evidence = package.ai_history
        finally:
            source.doCleanups()

    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.app = self.stack.enter_context(host_fixture.application_fixture())
        self.runtime = self.app.extensions['scriptneko']
        self.service = self.runtime.project_packages
        self.executor = transfer_fixture.DeferredExecutor()
        self.service.executor = self.executor
        self.admin, self.member, self.guest, self.other = [self.app.test_client() for _ in range(4)]
        host_fixture.authenticate(self.admin)
        host_fixture.authenticate(self.member, admin=False)
        other_id = host_fixture.data().user('other-admin', 'disposable-password', 'admin')
        with self.other.session_transaction() as session:
            session.update(host_fixture.seed_session(host_fixture.credential_user(other_id)))
        self.project = host_fixture.project_id()
        self.runtime.projects.assign(1, self.project, 2)
        (self.runtime.paths.projects / 'Fixture/a.json').write_bytes(b'{"entries":[]}\n')

    def operation_url(self, identity, suffix=''):
        return BASE + '/operations/' + identity + suffix

    def upload(self):
        identity = uuid4().hex
        response = self.admin.post(BASE + '/imports', json=dict(operation_id=identity,
                                     filename='synthetic.zip', size=len(self.archive)))
        self.assertEqual(response.status_code, 201, response.json)
        return identity

    def preview(self):
        identity = self.upload()
        response = self.admin.put(self.operation_url(identity, '/parts/0'), data=self.archive,
            content_type='application/octet-stream', headers={'X-Content-SHA256': sha256(self.archive).hexdigest()})
        self.assertEqual(response.status_code, 200, response.json)
        response = self.admin.post(self.operation_url(identity, '/validate'), json={})
        self.assertEqual(response.status_code, 202, response.json)
        self.executor.drain()
        response = self.admin.get(self.operation_url(identity))
        self.assertEqual(response.json['operation']['status'], 'preview', response.json)
        return identity

    def test_full_package_requires_administrator_even_with_membership_and_guest_download_grants(self):
        host_fixture.set_guest_policy('Fixture', allow_guest_edit=True, download_allow_user=True, download_allow_guest=True)
        url = f'/api/v1/projects/{self.project}/packages'
        for client, expected in ((self.guest, 401), (self.member, 403)):
            with self.subTest(expected=expected):
                response = client.post(url, json={'operation_id': uuid4().hex})
                self.assertEqual(response.status_code, expected, response.json)
                response = client.post(BASE + '/imports', json=dict(operation_id=uuid4().hex, filename='safe.zip', size=4))
                self.assertEqual(response.status_code, expected, response.json)
        self.assertEqual(self.executor.submitted, 0)
        with connect(self.runtime.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM project_package_operations').fetchone()[0], 0)

    def test_csrf_is_required_and_unsupported_overwrite_parameters_never_change_project(self):
        before = self.runtime.projects.get(1, self.project)
        response = self.admin.post(BASE + '/imports', json=dict(operation_id=uuid4().hex, filename='safe.zip', size=4),
                                   headers={'X-CSRF-Token': ''})
        self.assertEqual(response.status_code, 403, response.json)
        response = self.admin.post(f'/api/v1/projects/{self.project}/packages',
            json={'operation_id': uuid4().hex, 'folder': 'existing-project'})
        self.assertEqual(response.status_code, 400)
        identity = self.preview()
        for choices in ({'name': 'Replace', 'project_id': self.project}, {'folder': 'Fixture'}, {'overwrite': True}):
            response = self.admin.post(self.operation_url(identity, '/apply'), json=choices)
            self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.runtime.projects.get(1, self.project), before)
        with connect(self.runtime.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 1)

    def test_import_apply_retry_new_project_and_explicit_mapping_add_no_accounts_acl_or_jobs(self):
        identity = self.preview()
        before = self.admin.get(self.operation_url(identity)).json['operation']
        choices = {'name': 'HTTP cloned synthetic', 'actor_map': {'user:1': 1}}
        response = self.admin.post(self.operation_url(identity, '/apply'), json=choices)
        self.assertEqual(response.status_code, 202, response.json)
        self.executor.drain()
        completed = self.admin.get(self.operation_url(identity)).json['operation']
        self.assertEqual(completed['status'], 'completed', completed)
        self.assertGreater(completed['revision'], before['revision'])
        clone = completed['result']['project_id']
        self.assertNotEqual(clone, self.project)
        replay = self.admin.post(self.operation_url(identity, '/apply'), json=choices)
        self.assertEqual(replay.status_code, 202, replay.json)
        self.assertEqual(replay.json['operation'], completed)
        changed = self.admin.post(self.operation_url(identity, '/apply'), json={'name': 'Another'})
        self.assertEqual(changed.status_code, 409)
        with connect(self.runtime.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 2)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 3)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_project_access WHERE project_id=?', (clone,)).fetchone()[0], 0)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_user_project_roles WHERE project_id=?', (clone,)).fetchone()[0], 0)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0], 0)
            self.assertEqual(connection.execute('SELECT last_edited_by FROM translator_editor_entries ORDER BY id').fetchone()[0], 1)
            self.assertEqual(list(connection.execute('PRAGMA foreign_key_check')), [])

    def test_cross_owner_read_events_download_and_delete_are_denied_without_leaking_receipt(self):
        identity = uuid4().hex
        response = self.admin.post(f'/api/v1/projects/{self.project}/packages',
                                   json={'operation_id': identity, 'include_chat': True})
        self.assertEqual(response.status_code, 202, response.json)
        self.executor.drain()
        for suffix in ('', '/events', '/content'):
            response = self.other.get(self.operation_url(identity, suffix))
            self.assertEqual(response.status_code, 404, response.json)
            self.assertNotIn('result', response.json)
        self.assertEqual(self.other.delete(self.operation_url(identity)).status_code, 404)
        response = self.admin.get(self.operation_url(identity, '/content'))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.mimetype, 'application/zip')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertTrue(response.data.startswith(b'PK'))
        result = self.admin.get(self.operation_url(identity)).json['operation']['result']
        with ZipFile(BytesIO(response.data)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
        self.assertEqual(result['options'], {'chat': True, 'ai_history': False})
        self.assertEqual(result['options'], manifest['options'])
        self.assertEqual(result['project_id'], manifest['source']['project_id'])
        self.assertEqual(result['created_at'], manifest['created_at'])
        self.assertTrue(result['project_name'])
        response.close()

    def test_octet_stream_chunk_checksum_and_replay_are_enforced_then_invalid_zip_is_terminal(self):
        identity = uuid4().hex
        self.assertEqual(self.admin.post(BASE + '/imports', json=dict(operation_id=identity, filename='safe.zip', size=4)).status_code, 201)
        url = self.operation_url(identity, '/parts/0')
        self.assertEqual(self.admin.put(url, data=b'data', content_type='text/plain').status_code, 413)
        self.assertEqual(self.admin.put(url, data=b'data', content_type='application/octet-stream',
                                      headers={'X-Content-SHA256': '0' * 64}).status_code, 400)
        first = self.admin.put(url, data=b'data', content_type='application/octet-stream')
        self.assertEqual(first.status_code, 200, first.json)
        replay = self.admin.put(url, data=b'data', content_type='application/octet-stream')
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(self.admin.put(url, data=b'else', content_type='application/octet-stream').status_code, 409)
        self.assertEqual(self.admin.post(self.operation_url(identity, '/validate'), json={}).status_code, 202)
        self.executor.drain()
        operation = self.admin.get(self.operation_url(identity)).json['operation']
        self.assertEqual(operation['status'], 'failed')
        self.assertEqual(operation['error_code'], 'invalid')
        self.assertEqual(self.admin.post(self.operation_url(identity, '/apply'), json={}).status_code, 409)
        self.assertEqual(self.admin.post(BASE + '/imports', json=dict(operation_id=uuid4().hex,
                         filename='large.zip', size=self.service.engine.limits.max_compressed_bytes + 1)).status_code, 413)

    def test_sse_stream_reports_revision_updates_and_finishes_after_preview(self):
        identity = self.upload()
        response = self.admin.get(self.operation_url(identity, '/events'), buffered=False)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'text/event-stream')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        iterator = iter(response.response)
        first = next(iterator).decode()
        self.assertIn('"status": "uploading"', first)
        self.admin.put(self.operation_url(identity, '/parts/0'), data=self.archive, content_type='application/octet-stream')
        self.admin.post(self.operation_url(identity, '/validate'), json={})
        self.executor.drain()
        terminal = next(iterator).decode()
        self.assertIn('event: progress', terminal)
        self.assertIn('"status": "preview"', terminal)
        with self.assertRaises(StopIteration):
            next(iterator)
        response.close()
        rejected = self.admin.get(self.operation_url(identity, '/events'), headers={'Last-Event-ID': '-1'})
        self.assertEqual(rejected.status_code, 400)

    def test_body_limits_reject_json_and_binary_before_partial_operation_write(self):
        before = self.executor.submitted
        response = self.admin.post(BASE + '/imports', json=dict(operation_id=uuid4().hex,
            filename='x' * (256 * 1024) + '.zip', size=4))
        self.assertEqual(response.status_code, 413, response.json)
        identity = self.upload()
        response = self.admin.put(self.operation_url(identity, '/parts/0'),
            data=b'x' * (8 * 1024 * 1024 + 1), content_type='application/octet-stream')
        self.assertEqual(response.status_code, 413, response.json)
        self.assertEqual(self.executor.submitted, before)
        with connect(self.runtime.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM project_package_parts').fetchone()[0], 0)
        self.assertFalse((self.service._directory(identity) / 'part-0').exists())

    def test_open_event_stream_stops_when_the_captured_login_session_is_revoked(self):
        identity = self.upload()
        with self.admin.session_transaction() as session:
            token = session['auth_session']
        response = self.admin.get(self.operation_url(identity, '/events'), buffered=False)
        iterator = iter(response.response)
        self.assertIn('event: progress', next(iterator).decode())
        self.runtime.sessions.logout(token)
        revoked = next(iterator).decode()
        self.assertIn('event: revoked', revoked)
        self.assertIn('"code":"unauthenticated"', revoked)
        self.assertNotIn('summary', revoked)
        with self.assertRaises(StopIteration):
            next(iterator)
        response.close()
        self.assertEqual(self.admin.get(self.operation_url(identity)).status_code, 401)

    def test_imported_ai_archive_is_admin_only_paginated_read_only_and_never_creates_live_jobs(self):
        self.archive = self.ai_archive
        identity = self.preview()
        self.assertEqual(self.admin.post(self.operation_url(identity, '/apply'), json={}).status_code, 202)
        self.executor.drain()
        operation = self.admin.get(self.operation_url(identity)).json['operation']
        self.assertEqual(operation['status'], 'completed', operation)
        clone = operation['result']['project_id']
        url = f'/api/v1/projects/{clone}/packages/ai-history'
        for client, expected in ((self.guest, 401), (self.member, 403)):
            self.assertEqual(client.get(url).status_code, expected)
            self.assertEqual(client.get(url + '/0').status_code, expected)
        before = self.executor.submitted
        response = self.admin.get(url + '?limit=1&offset=1')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.json, dict(success=True, total=2, limit=1, offset=1,
            items=[dict(position=1, job=self.ai_evidence[1]['job'], attempts=0)]))
        detail = self.admin.get(url + '/0')
        self.assertEqual(detail.status_code, 200, detail.json)
        self.assertEqual(detail.headers['Cache-Control'], 'no-store')
        self.assertEqual(detail.json['username'], 'Synthetic Alice')
        self.assertTrue(detail.json['history']['participant'].startswith('person:'))
        self.assertEqual(detail.json['history']['attempts'], self.ai_evidence[0]['attempts'])
        self.assertEqual(detail.json['history']['attempts'][0]['rows'][0]['target'], 'Frozen target')
        for secret in ('private-provider-key', 'private-settings-key', 'private-transport-key', 'private-local-receipt'):
            self.assertNotIn(secret, json.dumps(detail.json))
        for query in ('limit=0', 'limit=101', 'limit=bad', 'offset=-1', 'offset=bad', 'replay=1'):
            self.assertEqual(self.admin.get(url + '?' + query).status_code, 400, query)
        self.assertEqual(self.admin.get(url + '/999').status_code, 404)
        self.assertEqual(self.admin.post(url + '/0', json={'replay': True}).status_code, 405)
        other_project = f'/api/v1/projects/{self.project}/packages/ai-history'
        self.assertEqual(self.admin.get(other_project).json['items'], [])
        self.assertEqual(self.admin.get(other_project + '/0').status_code, 404)
        self.assertEqual(self.executor.submitted, before)
        self.assertEqual(self.admin.get(self.operation_url(identity)).json['operation'], operation)
        with connect(self.runtime.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM package_ai_history WHERE project_id=?', (clone,)).fetchone()[0], 2)
            for table in ('translation_jobs', 'translation_batches', 'translation_attempts'):
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 0, table)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 3)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_project_access WHERE project_id=?', (clone,)).fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
