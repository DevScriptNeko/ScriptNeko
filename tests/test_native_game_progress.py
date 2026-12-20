"""Native status projections must not monopolize durable progress admission."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from threading import Barrier, Event
from unittest.mock import patch

import test_game_asset_imports as native_fixture
import test_plugin_app as fixture


class NativeGameProgressTests(fixture.AppTestCase):
    setUp = native_fixture.NativeImportTests.setUp

    def job(self, *, preparing=True):
        self.service.begin(1, self.values | {'files': [
            {'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]})
        for name, raw in self.inputs.items():
            self.service.part(1, self.operation, name, 0, raw, sha256(raw).hexdigest())
        job = self.service._load(self.operation)
        if preparing:
            # A preparing native import owns its project and frozen language
            # pair/folder. The unrelated seeded Fixture project cannot serve
            # as its lineage witness, even in a progress-only test.
            intent = job['intent']
            project = self.runtime.projects.create(1, {
                'name': intent['name'], 'folder': intent['folder'], 'status': 'draft',
                'engine': self.runtime.plugins.default_provider(), 'templates': [],
                'source_locale': intent['source_locale'], 'target_locale': intent['target_locale'],
                'prompt_mode': 'default', '_game_assets_import': job['import_id'],
            })
            job.update(state='preparing', project=project,
                       progress={'phase': 'source', 'done': 0, 'total': 2})
            self.service._save(job)
            with self.service.lock:
                self.service.running.add(self.operation)
        return job

    def test_failed_seal_releases_upload_before_first_observable_failure(self):
        from scriptneko.sdk import GameAssetError
        job = self.job(preparing=False)
        service, identity = self.service, self.operation
        service.running.add(identity)
        original = service.lock
        observations = []

        class ObserveRelease:
            depth = 0

            def __enter__(self):
                original.acquire()
                self.depth += 1

            def __exit__(self, *args):
                self.depth -= 1
                try:
                    # Sample exactly what another status reader can see at the
                    # first unlock, without relying on thread scheduling.
                    if not self.depth and job['state'] == 'failed':
                        observations.append(identity in service.running)
                finally:
                    original.release()

        error = GameAssetError('upload_changed', 'Missing part')
        with patch.object(service, 'lock', ObserveRelease()):
            service._failed(job, error)
        self.assertTrue(observations)
        self.assertFalse(observations[0])
        self.assertTrue(service.status(1, identity)['requires_upload'])
        service.running.add(identity)
        try:
            service._failed(job, error, native_worker=False)
            self.assertIn(identity, service.running)
        finally:
            service.running.discard(identity)

    def test_worker_guard_coalesces_refreshes_but_checks_cancellation_each_time(self):
        from scriptneko.sdk import GameAssetError
        job = self.job()
        guard = self.service._guard(job)
        entered, release = Event(), Event()
        original = self.service.authorize

        def authorize(*args):
            entered.set()
            if not release.wait(5):
                raise AssertionError('authorization was not released')
            return original(*args)

        with patch('scriptneko.adapters.game_asset_projects.monotonic', return_value=100), patch.object(
                self.service, 'authorize', side_effect=authorize) as auth, ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(guard) for _ in range(4)]
            try:
                self.assertTrue(entered.wait(5))
            finally:
                release.set()
            self.assertEqual([f.result(timeout=5) for f in futures], [False] * 4)
            self.assertEqual(auth.call_count, 1)
            self.service.cancel_requests.add(self.operation)
            with self.assertRaises(GameAssetError) as cancelled:
                guard()
            self.assertEqual(cancelled.exception.code, 'cancelled')

    def test_live_library_progress_does_not_reopen_every_part(self):
        job = self.job(preparing=False)
        job['source_transport'] = 'library'
        expected = self.service.uploads.public(job)
        with patch.object(self.service.uploads, '_part_path', side_effect=AssertionError('unexpected disk probe')):
            self.assertEqual(self.service._public(job, active=True)['upload'], expected)
        source = job['upload']['sources'][0]
        self.service.uploads._part_path(job, source, 0).unlink()
        self.assertLess(self.service._public(job, active=False)['upload']['received_bytes'], expected['received_bytes'])

    def slow_public(self):
        entered, release = Event(), Event()
        original = self.service.uploads.public

        def read(job):
            entered.set()
            if not release.wait(5):
                raise AssertionError('Status projection was not released')
            return original(job)

        return entered, release, patch.object(self.service.uploads, 'public', side_effect=read)

    def deactivate(self):
        with self.runtime.project_work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
            work.commit()

    def test_slow_status_witnesses_do_not_block_progress_and_keep_a_private_revision(self):
        job = self.job()
        initial_revision = job['revision']
        entered, release, projection = self.slow_public()
        with ThreadPoolExecutor(max_workers=2) as pool, projection:
            status = pool.submit(self.service.status, 1, self.operation)
            try:
                self.assertTrue(entered.wait(5))
                progress = pool.submit(self.service._progress(job), {'phase': 'source', 'done': 1, 'total': 2})
                # Propagate worker failures instead of misreporting them as a
                # missing Event signal. Projection is still blocked here, so
                # completion also proves it does not hold the progress lock.
                progress.result(timeout=2)
                stored = self.service._load(self.operation)
                self.assertEqual(stored['progress']['done'], 1)
                self.assertGreater(stored['revision'], initial_revision)
            finally:
                release.set()
            snapshot = status.result(timeout=5)
        self.assertEqual(snapshot['revision'], initial_revision)
        self.assertEqual(snapshot['progress']['done'], 0)
        self.assertEqual(snapshot['upload']['received_bytes'], sum(map(len, self.inputs.values())))
        self.assertFalse(snapshot['requires_upload'])

    def test_receiving_status_freezes_active_admission_with_its_receipt_snapshot(self):
        job = self.job(preparing=False)
        entered, release, projection = self.slow_public()
        with ThreadPoolExecutor(max_workers=1) as pool, projection:
            future = pool.submit(self.service.status, 1, self.operation)
            try:
                self.assertTrue(entered.wait(5))
                with self.service.lock:
                    self.service.running.add(self.operation)
                self.assertEqual(self.service._load(self.operation)['revision'], job['revision'])
            finally:
                release.set()
            snapshot = future.result(timeout=5)
        self.assertTrue(snapshot['requires_upload'])
        self.assertEqual(snapshot['revision'], job['revision'])

    def test_simultaneous_status_restarts_a_preparing_job_only_once(self):
        self.job()
        with self.service.lock:
            self.service.running.discard(self.operation)
        admitted = Barrier(2)
        original = self.service.uploads.public

        def read(job):
            admitted.wait(timeout=5)
            return original(job)

        with ThreadPoolExecutor(max_workers=2) as pool, \
                patch.object(self.service.pool, 'submit') as restart, \
                patch.object(self.service.uploads, 'public', side_effect=read):
            results = [pool.submit(self.service.status, 1, self.operation) for _ in range(2)]
            snapshots = [future.result(timeout=10) for future in results]
        restart.assert_called_once_with(self.service._run_import, self.operation)
        self.assertEqual([item['state'] for item in snapshots], ['preparing', 'preparing'])
        self.assertTrue(all(not item['requires_upload'] for item in snapshots))

    def test_status_rechecks_authority_after_slow_filesystem_projection(self):
        self.job()
        entered, release, projection = self.slow_public()
        with ThreadPoolExecutor(max_workers=1) as pool, projection:
            future = pool.submit(self.service.status, 1, self.operation)
            try:
                self.assertTrue(entered.wait(5))
                self.deactivate()
            finally:
                release.set()
            with self.assertRaises(ValueError) as caught:
                future.result(timeout=5)
        self.assertEqual(caught.exception.code, 'unauthenticated')

    def test_sse_observes_a_revision_written_during_projection_without_lost_notify(self):
        job = self.job()
        initial_revision = job['revision']
        stream = self.service.events(1, self.operation)
        self.addCleanup(stream.close)
        entered, release, projection = self.slow_public()
        with ThreadPoolExecutor(max_workers=1) as pool, projection:
            future = pool.submit(next, stream)
            try:
                self.assertTrue(entered.wait(5))
                job['state'] = 'ready'
                self.service._progress(job)({'phase': 'complete', 'total': 2})
            finally:
                release.set()
            first = future.result(timeout=5)
            self.assertEqual(json.loads(first.split('data: ', 1)[1])['revision'], initial_revision)
            with patch.object(self.service.changed, 'wait', side_effect=AssertionError('SSE lost an already committed revision')):
                latest = next(stream)
        self.assertTrue(latest.startswith('event: progress\n'))
        value = json.loads(latest.split('data: ', 1)[1])
        self.assertGreater(value['revision'], initial_revision)
        self.assertEqual((value['state'], value['progress']['done']), ('ready', 2))
        with self.assertRaises(StopIteration):
            next(stream)

    def test_sse_revokes_before_emitting_a_snapshot_when_authority_changes_during_projection(self):
        self.job()
        stream = self.service.events(1, self.operation)
        self.addCleanup(stream.close)
        entered, release, projection = self.slow_public()
        with ThreadPoolExecutor(max_workers=1) as pool, projection:
            future = pool.submit(next, stream)
            try:
                self.assertTrue(entered.wait(5))
                self.deactivate()
            finally:
                release.set()
            message = future.result(timeout=5)
        self.assertTrue(message.startswith('event: revoked\n'))
        self.assertEqual(json.loads(message.split('data: ', 1)[1]), {'code': 'unauthenticated'})
        with self.assertRaises(StopIteration):
            next(stream)

    def test_unauthorized_or_different_owner_status_never_checks_source_witnesses(self):
        job = self.job()
        with patch.object(self.service.uploads, 'public', side_effect=AssertionError('Unauthorized source inspection')):
            for actor, code in ((None, 'unauthenticated'), (2, 'forbidden')):
                with self.subTest(actor=actor), self.assertRaises(ValueError) as caught:
                    self.service.status(actor, self.operation)
                self.assertEqual(caught.exception.code, code)
            job['actor_id'] = 2
            self.service._save(job)
            with self.assertRaises(ValueError) as caught:
                self.service.status(1, self.operation)
            self.assertEqual(caught.exception.code, 'not_found')
