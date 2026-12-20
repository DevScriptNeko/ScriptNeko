"""Offline native cancellation across receipt, worker and publication races."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as host
import test_game_asset_imports as native
import test_game_library_intake as library_fixture
from scriptneko.adapters import native_blob_preload, native_graphic_capacity
from scriptneko.adapters.game_asset_projects import GameAssetProjects
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.sdk import ImageDocument, ImageFrame
from scriptneko.services.edits import Actor


class NativeJournalReadTests(TestCase):
    def test_snapshot_read_is_sized_from_the_open_handle_and_rejects_changed_or_oversized_files(self):
        identity = 'a' * 32
        raw = json.dumps({'import_id': identity, 'actor_id': 1, 'kind': 'import', 'state': 'receiving'}).encode()

        class Reader(BytesIO):
            def __init__(self):
                super().__init__(raw)
                self.requests = []

            def fileno(self):
                return 42

            def read(self, size):
                self.requests.append(size)
                return super().read(size)

        with TemporaryDirectory() as temporary:
            service = object.__new__(GameAssetProjects)
            service.root, service.lock = Path(temporary), RLock()
            directory = service._directory(identity)
            directory.mkdir()
            (directory / 'job.json').write_bytes(raw)
            for size, expected in ((len(raw), None), (len(raw) - 1, 'unavailable'),
                                   (len(raw) + 1, 'unavailable'), (64 * 1024**2 + 1, 'limit')):
                reader = Reader()
                with self.subTest(size=size), patch.object(Path, 'open', return_value=reader), patch(
                        'scriptneko.adapters.game_asset_projects.os.fstat',
                        return_value=SimpleNamespace(st_size=size)) as stat:
                    if expected is None:
                        self.assertEqual(service._load(identity)['state'], 'receiving')
                    else:
                        with self.assertRaises(GameAssetError) as caught:
                            service._load(identity)
                        self.assertEqual(caught.exception.code, expected)
                    stat.assert_called_once_with(42)
                self.assertEqual(reader.requests, [] if expected == 'limit' else [size + 1])


class NativeImportCancellationTests(host.AppTestCase):
    setUp = native.NativeImportTests.setUp
    ready = native.NativeImportTests.ready

    def begin(self):
        self.manifest = self.values | {'files': [
            {'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        return self.service.begin(1, self.manifest)

    def receive(self):
        for name, raw in self.inputs.items():
            self.service.part(1, self.operation, name, 0, raw, sha256(raw).hexdigest())

    def cancelled(self):
        deadline = monotonic() + 15
        while monotonic() < deadline:
            receipt = self.service.status(1, self.operation)
            if receipt['state'] == 'cancelled':
                self.assertFalse(receipt['can_cancel'])
                self.assertFalse(receipt['requires_upload'])
                self.assertNotIn(self.operation, self.service.running)
                return receipt
            self.assertEqual(receipt['state'], 'cancelling', receipt)
            sleep(.01)
        self.fail('Requested cancellation did not finish')

    def check_schema(self, value):
        source = Path(__file__).resolve().parents[1] / 'schemas/game-assets.openapi.json'
        contract = json.loads(source.read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/Operation',
                              'components': contract['components']}).validate(value)

    def test_receiving_stop_is_durable_idempotent_and_blocks_even_committed_part_replay(self):
        self.assertTrue(self.begin()['can_cancel'])
        self.receive()
        stale = self.service._load(self.operation)
        result = self.service.cancel(1, self.operation)
        self.assertEqual(result['state'], 'cancelled')
        self.check_schema(result)
        directory = self.service._directory(self.operation)
        self.assertEqual({path.name for path in directory.iterdir()}, {'job.json'})
        revision = result['revision']
        self.assertEqual(self.service.cancel(1, self.operation)['revision'], revision)
        self.assertEqual(self.service.status(1, self.operation)['revision'], revision)
        for action in (
                lambda: self.service.begin(1, self.manifest),
                lambda: self.service.part(1, self.operation, 'scene.int', 0,
                    self.inputs['scene.int'], sha256(self.inputs['scene.int']).hexdigest()),
                lambda: self.service.seal(1, self.operation),
                lambda: self.service._save(stale)):
            with self.assertRaises(GameAssetError) as caught:
                action()
            self.assertEqual(caught.exception.code, 'cancelled')
        with patch.object(self.service.pool, 'submit', side_effect=AssertionError('Cancelled operation resumed')):
            self.service = GameAssetProjects(self.runtime)
            self.assertEqual(self.service.status(1, self.operation)['state'], 'cancelled')
        events = list(self.service.events(1, self.operation))
        self.assertEqual(len(events), 1)
        self.assertIn('"state": "cancelled"', events[0])

    def test_seal_worker_stop_wins_over_stale_progress_without_creating_a_project(self):
        self.begin()
        self.receive()
        entered, release = Event(), Event()

        def paused(*args, cancel, **kwargs):
            entered.set()
            release.wait(10)
            cancel()
            raise AssertionError('Inspection continued after stop')

        with patch('scriptneko.adapters.game_asset_projects.inspect_sources', side_effect=paused):
            self.service.seal(1, self.operation)
            self.assertTrue(entered.wait(5))
            try:
                stale = self.service._load(self.operation)
                result = self.service.cancel(1, self.operation)
                self.assertEqual(result['state'], 'cancelling')
                self.check_schema(result)
                stale['progress'] = {'phase': 'extract', 'done': 99, 'total': 100}
                with self.assertRaises(GameAssetError):
                    self.service._save(stale)
                self.assertEqual(self.service._load(self.operation)['state'], 'cancelling')
                # A simultaneous process shutdown must not turn an explicit
                # user stop back into a resumable interrupted upload.
                self.runtime.closing.set()
            finally:
                release.set()
            try:
                result = self.cancelled()
            finally:
                self.runtime.closing.clear()
        self.assertIsNone(result['project'])
        self.assertTrue(self.service._load(self.operation)['cancel_cleanup_complete'])

    def test_extraction_stop_preserves_created_draft_and_user_files(self):
        self.begin()
        self.receive()
        entered, release = Event(), Event()

        def paused(*args, cancel, **kwargs):
            entered.set()
            release.wait(10)
            cancel()
            raise AssertionError('Extraction continued after stop')

        with patch('scriptneko.adapters.game_asset_projects.create_workspace', side_effect=paused):
            self.service.seal(1, self.operation)
            self.assertTrue(entered.wait(5))
            draft = self.service._load(self.operation)['project']
            root = self.runtime.paths.projects / draft['folder']
            root.mkdir(parents=True, exist_ok=True)
            sentinel = root / 'user-note.txt'
            sentinel.write_text('User-owned content', encoding='utf-8')
            try:
                self.assertEqual(self.service.cancel(1, self.operation)['state'], 'cancelling')
            finally:
                release.set()
            result = self.cancelled()
        self.assertEqual(result['project']['id'], draft['id'])
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'User-owned content')
        self.assertEqual(self.runtime.projects.get(1, draft['id'])['status'], 'draft')

    def test_restart_finalizes_accepted_stop_without_requeueing_a_queued_seal(self):
        self.begin()
        self.receive()
        with patch.object(self.service.pool, 'submit'):
            self.service.seal(1, self.operation)
        self.assertEqual(self.service.cancel(1, self.operation)['state'], 'cancelling')
        replacement = GameAssetProjects(self.runtime)
        with patch.object(replacement.pool, 'submit', side_effect=AssertionError('Cancelled seal resumed')):
            result = replacement.status(1, self.operation)
        self.assertEqual(result['state'], 'cancelled')
        self.assertFalse((replacement._directory(self.operation) / 'parts').exists())
        self.service.running.discard(self.operation)

    def test_cancel_before_publication_latch_prevents_first_user_document_commit(self):
        self.begin()
        self.receive()
        entered, release = Event(), Event()
        publish = self.service._publish_import

        def paused(job, result, snapshots):
            entered.set()
            release.wait(10)
            return publish(job, result, snapshots)

        with patch.object(self.service, '_publish_import', side_effect=paused):
            self.service.seal(1, self.operation)
            self.assertTrue(entered.wait(5))
            try:
                self.assertEqual(self.service.cancel(1, self.operation)['state'], 'cancelling')
            finally:
                release.set()
            result = self.cancelled()
        self.assertFalse(self.service._load(self.operation).get('publication_started'))
        with self.runtime.project_work() as work:
            count = work.connection.execute('SELECT COUNT(*) FROM documents WHERE project_id=?',
                                            (result['project']['id'],)).fetchone()[0]
        self.assertEqual(count, 0)

    def _blobs(self, project):
        with self.runtime.project_work() as work:
            return dict(work.connection.execute(
                'SELECT content,id FROM project_graphic_blobs WHERE project_id=?', (project,)))

    @contextmanager
    def _before_preloaded_publication(self):
        self.begin()
        self.receive()
        entered, release = Event(), Event()
        publish = self.service._publish_import

        def paused(*args, **kwargs):
            entered.set()
            release.wait(15)
            return publish(*args, **kwargs)

        with (patch.object(native_blob_preload, 'MIN_IMAGES', 1),
              patch.object(native_graphic_capacity, 'image_workers', return_value=(4, 4)),
              patch.object(self.service, '_publish_import', side_effect=paused)):
            self.service.seal(1, self.operation)
            try:
                self.assertTrue(entered.wait(10))
                job = self.service._load(self.operation)
                self.assertTrue(job['preloaded_graphics'])
                self.assertFalse(job.get('publication_started'))
                project = job['project']['id']
                self.assertEqual(self.runtime.project_graphics.page(Actor(1), project)['total'], 0)
                yield project
            finally:
                release.set()
                with self.service.changed:
                    self.assertTrue(self.service.changed.wait_for(
                        lambda: self.operation not in self.service.running, timeout=10))

    def test_cancel_before_publication_reclaims_only_unadopted_preloaded_bytes(self):
        red, blue, green = (native.png(color) for color in ('red', 'blue', 'green'))
        codec = self.runtime.game_assets.get_image_codec('fixture:image')
        document = ImageDocument(codec.codec_id, red, (ImageFrame('first', red, 2, 2),
                                                       ImageFrame('second', blue, 2, 2)))
        with patch.object(codec, 'decode', return_value=document), self._before_preloaded_publication() as project:
            blobs = self._blobs(project)
            self.assertEqual(set(blobs), {red, blue})
            # A normal user upload adopts one of this operation's preloaded blobs.
            self.runtime.project_graphics.import_asset(
                Actor(1), project, dict(operation_id=uuid4().hex, name='User image'), BytesIO(red), 'user.png')
            # An unrelated unreferenced blob is outside this operation's ownership.
            other = uuid4().hex
            with self.runtime.project_work(write=True) as work:
                work.connection.execute(
                    '''INSERT INTO project_graphic_blobs(id,project_id,sha256,mime,size,width,height,content)
                       VALUES(?,?,?,'image/png',?,2,2,?)''',
                    (other, project, sha256(green).hexdigest(), len(green), green))
                work.commit()
            self.assertEqual(self.service.cancel(1, self.operation)['state'], 'cancelling')
        self.cancelled()
        self.assertFalse(self.service._load(self.operation).get('publication_started'))
        self.assertEqual(self._blobs(project), {red: blobs[red], green: other})
        with self.runtime.project_work() as work:
            versions = work.connection.execute(
                'SELECT blob_id FROM project_graphic_versions WHERE project_id=?', (project,))
            self.assertEqual([row[0] for row in versions], [blobs[red]])

    def test_restart_reclaims_interrupted_preload_before_resume(self):
        # Leave the same durable journal and committed bytes as a process exit
        # after preload, before either publication or exception cleanup.
        try:
            with patch.object(native_blob_preload, 'reclaim'), self._before_preloaded_publication() as project:
                self.runtime.closing.set()
        finally:
            self.runtime.closing.clear()
        self.assertEqual(self.service._load(self.operation)['state'], 'preparing')
        self.assertEqual(set(self._blobs(project)), {native.png('red')})
        self.service = GameAssetProjects(self.runtime)
        self.assertEqual(self._blobs(project), {})
        self.assertEqual(self.ready()['project']['id'], project)
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), project)['total'], 1)
        self.assertEqual(set(self._blobs(project)), {native.png('red')})

    def test_recovery_with_only_the_database_reclaims_private_unadopted_blobs(self):
        try:
            with patch.object(native_blob_preload, 'reclaim'), self._before_preloaded_publication() as project:
                self.runtime.closing.set()
        finally:
            self.runtime.closing.clear()
        native_blob_preload.reclaim_missing_journals(self.runtime, self.service.root)
        self.assertEqual(set(self._blobs(project)), {native.png('red')})
        with TemporaryDirectory() as restored_root:
            native_blob_preload.reclaim_missing_journals(self.runtime, Path(restored_root))
        self.assertEqual(self._blobs(project), {})

    def test_preload_failure_does_not_cross_publication_boundary(self):
        self.begin()
        self.receive()
        with (patch.object(native_blob_preload, 'MIN_IMAGES', 1),
              patch.object(native_graphic_capacity, 'image_workers', return_value=(4, 4)),
              patch.object(native_graphic_capacity, 'require_disk',
                           side_effect=GameAssetError('disk_space', 'Test volume full'))):
            self.service.seal(1, self.operation)
            with self.service.changed:
                self.assertTrue(self.service.changed.wait_for(
                    lambda: self.operation not in self.service.running, timeout=15))
        job = self.service._load(self.operation)
        self.assertEqual(job['state'], 'failed')
        self.assertEqual(job['error']['code'], 'disk_space')
        self.assertFalse(job.get('publication_started'))
        self.assertEqual(self._blobs(job['project']['id']), {})

    def test_publication_cutoff_cannot_be_cancelled_and_terminal_replays_are_read_only(self):
        import scriptneko.adapters.game_asset_projects as adapter
        self.begin()
        self.receive()
        entered, release = Event(), Event()
        # A fresh document is hashed inline as it is copied. Stop at the
        # subsequent codec pin, after the latch and before the first DB write.
        original = adapter._format_pin

        def paused(registry, reference):
            if self.service._load(self.operation).get('publication_started') and not entered.is_set():
                entered.set()
                release.wait(10)
            return original(registry, reference)

        with patch.object(adapter, '_format_pin', side_effect=paused):
            self.service.seal(1, self.operation)
            self.assertTrue(entered.wait(5))
            try:
                status = self.service.status(1, self.operation)
                self.assertFalse(status['can_cancel'])
                response = self.client.post('/api/v1/game-assets/imports/' + self.operation + '/cancel', json={})
                self.assertEqual(response.status_code, 409, response.json)
                self.assertEqual(response.json['code'], 'publication_started')
            finally:
                release.set()
            result = self.ready()
        self.assertFalse(result['can_cancel'])
        replay = self.service.cancel(1, self.operation)
        self.assertEqual((replay['state'], replay['revision']), ('ready', result['revision']))
        # Failed is also terminal for a stop command; it is not a hidden retry.
        job = self.service._load(self.operation)
        job['state'] = 'failed'
        self.service._save(job)
        self.assertEqual(self.service.cancel(1, self.operation)['revision'], job['revision'])

    def test_http_command_requires_owned_admin_csrf_and_exact_empty_json(self):
        self.begin()
        url = '/api/v1/game-assets/imports/' + self.operation + '/cancel'
        self.assertEqual(self.runtime.app.test_client().post(url, json={}).status_code, 401)
        member = self.runtime.app.test_client()
        host.authenticate(member, admin=False)
        self.assertEqual(member.post(url, json={}).status_code, 403)
        other_id = host.data().user('other-cancel-admin', 'disposable-password', 'admin')
        other = self.runtime.app.test_client()
        with other.session_transaction() as session:
            session.update(host.seed_session(host.credential_user(other_id)))
        self.assertEqual(other.post(url, json={}).status_code, 404)
        self.assertEqual(self.client.post(url, json={}, headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        for options in ({'json': {'operation_id': self.operation}}, {'json': []},
                        {'data': '{}', 'content_type': 'text/plain'}, {'json': None}):
            self.assertEqual(self.client.post(url, **options).status_code, 400)
        self.assertEqual(self.client.post(url + '?unexpected=1', json={}).status_code, 400)
        self.assertEqual(self.service._load(self.operation)['state'], 'receiving')
        result = self.client.post(url, json={})
        self.assertEqual(result.status_code, 200, result.json)
        self.check_schema(result.json)
        self.assertEqual(result.json['state'], 'cancelled')


class LocalImportCancellationTests(host.AppTestCase):
    setUp = library_fixture.LocalLibraryTests.setUp
    detect = library_fixture.LocalLibraryTests.detect
    plan = library_fixture.LocalLibraryTests.plan
    check_schema = library_fixture.LocalLibraryTests.check_schema
    cancelled = NativeImportCancellationTests.cancelled

    def test_local_copy_stops_without_reopening_or_changing_the_installation(self):
        plan = self.plan()
        entered, release = Event(), Event()
        part = self.service.uploads.part

        def paused(*args, **kwargs):
            if not entered.is_set():
                entered.set()
                release.wait(10)
            return part(*args, **kwargs)

        with patch.object(self.service.uploads, 'part', side_effect=paused):
            self.library.start_import(1, plan)
            self.assertTrue(entered.wait(5))
            try:
                result = self.service.cancel(1, self.operation)
                self.assertEqual(result['state'], 'cancelling')
            finally:
                release.set()
            result = self.cancelled()
        self.assertIsNone(result['project'])
        self.assertFalse(self.library.is_copying(self.operation))
        self.assertEqual({name: (self.game_root / name).read_bytes() for name in self.inputs}, self.inputs)
        with patch.object(self.library.copy_pool, 'submit', side_effect=AssertionError('Local stop resumed')):
            self.assertEqual(self.service.status(1, self.operation)['state'], 'cancelled')
            with self.assertRaises(GameAssetError) as caught:
                self.library.start_import(1, plan)
        self.assertEqual(caught.exception.code, 'cancelled')
