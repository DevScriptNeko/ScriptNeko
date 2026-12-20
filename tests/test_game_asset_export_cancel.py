"""Durable export cancellation; all bytes and codecs are disposable fixtures."""
from contextlib import nullcontext
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4
import unittest

from jsonschema import Draft202012Validator

import test_plugin_app as host
import test_game_asset_exports as export_fixture
from test_game_asset_workspace import ArchiveCodec, archive
from scriptneko.adapters.game_asset_exports import GameAssetExports, _digest
from scriptneko.adapters.game_asset_projects import GameAssetProjects
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import GameAssetError


PROJECT = 'a' * 32
SOURCE = 'b' * 32
OPERATION = 'c' * 32


class ManualExecutor:
    def __init__(self):
        self.jobs = []

    def submit(self, function, *arguments):
        self.jobs.append((function, arguments))

    def run(self):
        function, arguments = self.jobs.pop(0)
        function(*arguments)


def seed(owner, *, state='preparing', identity=OPERATION, project=PROJECT):
    directory = owner._directory(identity)
    directory.mkdir(exist_ok=True)
    job = {'import_id': identity, 'actor_id': 1, 'kind': 'export',
           'source_import_id': SOURCE, 'project': {'id': project}, 'state': state,
           'progress': {'phase': 'snapshot', 'done': 0, 'total': 1},
           'include_images': False, 'selection': {'include_images': False},
           'outputs': [], 'error': None}
    owner._save(job)
    return job


class ExportCancellationTests(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(TemporaryDirectory())
        self.pool = ManualExecutor()
        self.runtime = SimpleNamespace(paths=SimpleNamespace(root=Path(temporary)),
            executor=lambda _: self.pool, closing=Event())
        self.imports = self.make_imports()
        self.exporter = GameAssetExports(self.imports)
        self.runtime.game_asset_exports = self.exporter

    def make_imports(self):
        owner = GameAssetProjects(self.runtime)
        def authorize(actor, project=None):
            if actor not in (1, 2):
                raise GameAssetError('unauthenticated', 'Active administrator required')
            if project is not None and project not in (PROJECT, 'd' * 32):
                raise GameAssetError('not_found', 'Project not found')
        owner.authorize = Mock(side_effect=authorize)
        return owner

    def test_queued_worker_acknowledges_only_after_callback_exit_and_never_enters_codec(self):
        seed(self.imports)
        self.imports.running.add(OPERATION)
        self.pool.submit(self.exporter._run, OPERATION)
        with patch.object(self.exporter, '_source') as source:
            first = self.exporter.cancel(1, PROJECT, OPERATION)
            self.assertEqual(first['state'], 'cancelling')
            self.assertFalse(first['can_cancel'])
            self.assertFalse(first['selection']['include_images'])
            self.assertEqual(self.exporter.cancel(1, PROJECT, OPERATION)['state'], 'cancelling')
            # The scoped entry guard runs before any source or codec access.
            self.pool.run()
            source.assert_not_called()
        self.assertEqual(self.exporter.status(1, OPERATION)['state'], 'cancelled')
        self.assertNotIn(OPERATION, self.imports.running)
        self.assertEqual(self.pool.jobs, [])

    def test_orphan_cancellation_is_terminal_and_never_resumes_after_restart(self):
        seed(self.imports, state='cancelling')
        restarted = self.make_imports()
        exporter = GameAssetExports(restarted)
        with patch.object(exporter, '_source', side_effect=AssertionError('Cancelled export was resumed')):
            self.assertEqual(exporter.status(1, OPERATION)['state'], 'cancelled')
            replay = exporter.prepare(1, PROJECT, OPERATION, include_images=False)
            self.assertEqual(replay['state'], 'cancelled')
            self.assertEqual(exporter.cancel(1, PROJECT, OPERATION)['state'], 'cancelled')
            self.assertIsNone(exporter.failure_code(1, PROJECT, OPERATION))
        self.assertEqual(self.pool.jobs, [])
        self.assertEqual(restarted.running, set())

    def test_stale_progress_and_failure_cannot_undo_a_durable_stop(self):
        job = seed(self.imports)
        stale = deepcopy(job)
        self.imports.running.add(OPERATION)
        self.exporter.cancel(1, PROJECT, OPERATION)
        stale['progress'] = {'phase': 'rebuilding', 'done': 99, 'total': 100}
        with self.assertRaises(GameAssetError) as error:
            self.imports._save(stale)
        self.assertEqual(error.exception.code, 'cancelled')
        self.imports._failed(stale, RuntimeError('Late plugin exception'), native_worker=False)
        self.assertEqual(self.imports._load(OPERATION)['state'], 'cancelling')
        self.imports._worker_finished(OPERATION)
        final = self.imports._load(OPERATION)
        self.assertEqual(final['state'], 'cancelled')
        self.assertIsNone(final['error'])
        self.assertEqual(final['progress'], job['progress'])

    def test_running_sdk_stream_observes_cancel_and_terminal_receipt_waits_for_unwind(self):
        job = seed(self.imports)
        entered, release, exited = Event(), Event(), Event()
        class BlockingCodec(ArchiveCodec):
            def inspect(self, stream, config):
                entered.set()
                if not release.wait(5):
                    raise AssertionError('Test did not release the codec')
                try:
                    # No explicit cancel callback: the SDK-owned stream must
                    # inherit the export Invocation and reject this next read.
                    return super().inspect(stream, config)
                finally:
                    exited.set()
        registry = GameAssetRegistry()
        registry.register_archive_codec(BlockingCodec())
        def work(*_):
            registry.inspect('fixture:archive', BytesIO(archive({'tiny.bin': b'original'})))
            raise AssertionError('Cancelled codec returned successfully')
        self.imports.running.add(OPERATION)
        with patch.object(self.exporter, '_run_scoped', side_effect=work):
            worker = Thread(target=self.exporter._run, args=(OPERATION,))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.exporter.cancel(1, PROJECT, OPERATION)['state'], 'cancelling')
                self.assertEqual(self.exporter.status(1, OPERATION)['state'], 'cancelling')
                self.assertFalse(exited.is_set())
                self.assertTrue(worker.is_alive())
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
        self.assertTrue(exited.is_set())
        self.assertEqual(self.exporter.status(1, OPERATION)['state'], 'cancelled')
        self.assertFalse((self.imports._directory(OPERATION) / 'delivery').exists())
        self.assertEqual(job['outputs'], [])

    def test_explicit_cancel_wins_shutdown_and_delayed_worker_callbacks(self):
        seed(self.imports)
        self.imports.running.add(OPERATION)
        self.exporter.cancel(1, PROJECT, OPERATION)
        self.runtime.closing.set()
        self.exporter._run(OPERATION)
        self.assertEqual(self.imports._load(OPERATION)['state'], 'cancelled')
        self.runtime.closing.clear()
        with patch.object(self.exporter, '_source', side_effect=AssertionError('Cancelled export resumed')):
            self.assertEqual(self.exporter.status(1, OPERATION)['state'], 'cancelled')

    def test_final_publication_cannot_overwrite_accepted_cancellation(self):
        job = seed(self.imports)
        self.imports.running.add(OPERATION)
        manifest, publication, state = {}, {}, {}
        workspace = SimpleNamespace(manifest=manifest, native_context=object())
        snapshot = {'include_images': False, 'selection': {'include_images': False},
            'replacements': {'images': {}}, 'manifest_hash': _digest(manifest),
            'publication_hash': _digest(publication), 'witness': _digest(state)}
        directory = self.imports._directory(OPERATION)
        (directory / 'staged-delivery').mkdir()
        self.runtime.project_work = lambda **_: nullcontext(Mock())
        self.exporter.cancel(1, PROJECT, OPERATION)
        with patch.object(self.exporter, '_verify_outputs'), patch.object(self.exporter, '_source',
                return_value=({}, SOURCE, workspace, publication)), patch.object(self.exporter, '_state', return_value=state), \
                patch('scriptneko.adapters.game_asset_exports.os.replace') as replace:
            with self.assertRaises(GameAssetError) as error:
                self.exporter._publish(job, SOURCE, publication, snapshot, directory, [])
            self.assertEqual(error.exception.code, 'cancelled')
            replace.assert_not_called()
        self.assertEqual(self.imports._load(OPERATION)['state'], 'cancelling')
        self.imports._worker_finished(OPERATION)
        self.assertEqual(self.exporter.status(1, OPERATION)['state'], 'cancelled')

    def test_completed_or_failed_exports_are_unchanged_and_cannot_be_reopened(self):
        for state in ('ready', 'failed', 'cancelled'):
            identity = uuid4().hex
            original = seed(self.imports, identity=identity, state=state)
            before = (self.imports._directory(identity) / 'job.json').read_bytes()
            with self.subTest(state=state):
                receipt = self.exporter.cancel(1, PROJECT, identity)
                self.assertEqual(receipt['state'], state)
                self.assertFalse(receipt['can_cancel'])
                self.assertEqual(receipt['revision'], original['revision'])
                self.assertEqual((self.imports._directory(identity) / 'job.json').read_bytes(), before)
        self.assertEqual(self.pool.jobs, [])

    def test_ownership_project_and_kind_are_checked_without_creating_or_touching_jobs(self):
        seed(self.imports)
        before = (self.imports._directory(OPERATION) / 'job.json').read_bytes()
        for actor, project, identity in ((2, PROJECT, OPERATION), (1, 'd' * 32, OPERATION),
                                          (1, PROJECT, 'e' * 32)):
            with self.subTest(actor=actor, project=project, identity=identity), self.assertRaises(GameAssetError) as error:
                self.exporter.cancel(actor, project, identity)
            self.assertEqual(error.exception.code, 'not_found')
        self.assertEqual((self.imports._directory(OPERATION) / 'job.json').read_bytes(), before)
        self.assertFalse(self.imports._directory('e' * 32).exists())
        job = self.imports._load(OPERATION)
        job.update(kind='import', state='receiving')
        self.imports._save(job)
        with self.assertRaises(GameAssetError) as error:
            self.exporter.cancel(1, PROJECT, OPERATION)
        self.assertEqual(error.exception.code, 'not_found')
        self.assertEqual(self.imports._load(OPERATION)['state'], 'receiving')


class ExportCancelHTTPTests(host.AppTestCase):
    def setUp(self):
        self.runtime = host.application._get_current_object()
        self.client = self.runtime.app.test_client()
        host.authenticate(self.client)
        self.project = host.project_id()
        self.identity = uuid4().hex
        self.owner = self.runtime.game_asset_projects
        self.exporter = self.runtime.game_asset_exports
        seed(self.owner, identity=self.identity, project=self.project)
        self.url = f'/api/v1/projects/{self.project}/game-assets/exports/{self.identity}/cancel'

    def check(self, value):
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/game-assets.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/Operation', 'components': document['components']}).validate(value)

    def test_cancelled_receipt_schema_idempotence_and_sse_acknowledgement(self):
        response = self.client.post(self.url, json={})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['state'], 'cancelled')
        self.assertIs(response.json['selection']['include_images'], False)
        self.assertFalse(response.json['can_cancel'])
        self.check(response.json)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(self.client.post(self.url, json={}).json, response.json)
        event = self.client.get(f'/api/v1/game-assets/imports/{self.identity}/events')
        self.assertEqual(event.status_code, 200)
        values = [json.loads(line[6:]) for line in event.get_data(as_text=True).splitlines() if line.startswith('data: ')]
        event.close()
        self.assertEqual(len(values), 1)
        self.assertEqual(values[0], response.json)
        self.check(values[0])

    def test_strict_empty_body_query_and_csrf_fail_without_requesting_cancellation(self):
        with patch.object(self.exporter, 'cancel', wraps=self.exporter.cancel) as cancel:
            for value in (None, [], {'cancel': True}, {'operation_id': self.identity}):
                with self.subTest(value=value):
                    response = self.client.post(self.url, data=json.dumps(value), content_type='application/json')
                    self.assertEqual(response.status_code, 400, response.json)
            self.assertEqual(self.client.post(self.url, data='{}', content_type='text/plain').status_code, 400)
            self.assertEqual(self.client.post(self.url + '?force=1', json={}).status_code, 400)
            self.assertEqual(self.client.post(self.url, json={}, headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
            cancel.assert_not_called()
        self.assertEqual(self.owner._load(self.identity)['state'], 'preparing')

    def test_authorization_and_owned_project_precede_parsing_or_mutation(self):
        anonymous = self.runtime.app.test_client()
        self.assertEqual(anonymous.post(self.url, data='broken', content_type='application/json').status_code, 401)
        member = self.runtime.app.test_client()
        host.authenticate(member, admin=False)
        self.assertEqual(member.post(self.url, data='broken', content_type='application/json').status_code, 403)
        unknown = self.url.replace(self.project, 'f' * 32)
        response = self.client.post(unknown, data='broken', content_type='application/json')
        self.assertEqual(response.status_code, 404, response.json)
        unknown = self.url.replace(self.identity, 'e' * 32)
        self.assertEqual(self.client.post(unknown, data='broken', content_type='application/json').status_code, 404)
        job = self.owner._load(self.identity)
        job['actor_id'] = 2
        self.owner._save(job)
        self.assertEqual(self.client.post(self.url, data='broken', content_type='application/json').status_code, 404)
        self.assertEqual(self.owner._load(self.identity)['state'], 'preparing')


class ExportCancelWorkspaceTests(host.AppTestCase):
    setUp = export_fixture.NativeExportTests.setUp
    post = export_fixture.NativeExportTests.post
    ready = export_fixture.NativeExportTests.ready
    imported = export_fixture.NativeExportTests.imported
    translated_and_approved = export_fixture.NativeExportTests.translated_and_approved

    def test_actual_codec_cancel_retains_import_originals_and_never_publishes_delivery(self):
        self.translated_and_approved()
        exporter = self.runtime.game_asset_exports
        codec = self.runtime.game_assets.get_archive_codec('fixture:archive')
        rebuild = codec.rebuild
        entered, release, exited = Event(), Event(), Event()
        def blocked(*args):
            entered.set()
            if not release.wait(10):
                raise AssertionError('Test did not release the real codec')
            try:
                return rebuild(*args)
            finally:
                exited.set()
        identity = uuid4().hex
        with patch.object(codec, 'rebuild', side_effect=blocked):
            exporter.prepare(1, self.project_id, identity, include_images=True)
            try:
                self.assertTrue(entered.wait(10))
                response = exporter.cancel(1, self.project_id, identity)
                self.assertEqual(response['state'], 'cancelling')
                self.assertFalse(exited.is_set())
                self.assertIn(identity, self.service.running)
            finally:
                release.set()
            with self.service.changed:
                self.assertTrue(self.service.changed.wait_for(lambda: identity not in self.service.running, timeout=10))
        self.assertTrue(exited.is_set())
        result = exporter.status(1, identity)
        self.assertEqual(result['state'], 'cancelled', result)
        self.assertIsNone(result['error'])
        self.assertFalse((self.service._directory(identity) / 'delivery').exists())
        for name, original in self.inputs.items():
            self.assertEqual((self.service._directory(self.operation) / 'inputs' / name).read_bytes(), original)
        with patch.object(exporter, '_source', side_effect=AssertionError('Cancelled codec resumed')):
            self.assertEqual(exporter.prepare(1, self.project_id, identity, include_images=True)['state'], 'cancelled')


if __name__ == '__main__':
    unittest.main()
