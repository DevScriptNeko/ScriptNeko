"""Offline native part receipts, bounded intake and crash recovery."""
from hashlib import sha256
import threading
import time
from unittest.mock import patch

import test_plugin_app as fixture
import test_game_asset_imports as native_fixture
from scriptneko.adapters.game_asset_projects import GameAssetProjects
from scriptneko.adapters.native_game_uploads import PART_SIZE
from scriptneko.sdk import GameAssetError


class NativePartUploadTests(fixture.AppTestCase):
    setUp = native_fixture.NativeImportTests.setUp
    ready = native_fixture.NativeImportTests.ready

    def declarations(self, inputs=None):
        inputs = self.inputs if inputs is None else inputs
        return self.values | {'files': [{'name': name, 'size': len(raw)} for name, raw in inputs.items()]}

    def small_parts(self):
        override = patch('scriptneko.adapters.native_game_uploads.PART_SIZE', 32)
        override.start()
        self.addCleanup(override.stop)
        return 32

    def begin_library_batch(self):
        files = [{'name': name, 'relative_path': name, 'size': len(raw), 'sha256': sha256(raw).hexdigest(),
                  'identity': {'size': len(raw), 'mtime_ns': 0}} for name, raw in self.inputs.items()]
        local = {'api_version': 1, 'selection_id': 'a' * 32, 'root': str(self.service.root),
                 'store': 'steam', 'store_id': '123456', 'files': files}
        self.service.uploads.begin(1, self.declarations(), local_source=local)
        job = self.service._load(self.operation)
        return self.service.uploads.library_batch(job, self.service._guard(job))

    @patch('scriptneko.adapters.native_game_uploads.PART_SIZE', 4)
    @patch('scriptneko.adapters.native_game_uploads.monotonic', return_value=0)
    def test_library_batch_checkpoints_by_count_time_and_final_flush(self, clock):
        batch = self.begin_library_batch()
        initial = batch.job['revision']
        def receive(name, offset):
            raw = self.inputs[name][offset:offset + 4]
            self.service.uploads.part(1, self.operation, name, offset, raw, None, local=True, batch=batch)

        def checkpoint(writes, done):
            persisted = self.service._load(self.operation)
            self.assertEqual(persisted['revision'], initial + writes)
            self.assertEqual(persisted['progress']['done'], done)
            self.assertEqual(self.service.uploads.public(persisted)['received_bytes'], done)

        for offset in range(0, 60, 4):
            receive('scene.int', offset)
        checkpoint(0, 0)
        receive('scene.int', 60)
        checkpoint(1, 64)
        clock.return_value = .3
        receive('image.int', 0)
        checkpoint(2, 68)
        receive('image.int', 4)
        checkpoint(2, 68)
        batch.flush()
        batch.flush()
        checkpoint(3, 72)

    @patch('scriptneko.adapters.native_game_uploads.monotonic', return_value=0)
    def test_library_batch_replays_orphan_and_repairs_missing_part_once(self, _clock):
        uploads = self.service.uploads
        raw = self.inputs['scene.int']
        def receive(batch, data):
            uploads.part(1, self.operation, 'scene.int', 0, data, None, local=True, batch=batch)

        first = self.begin_library_batch()
        receive(first, raw)
        path = uploads._part_path(first.job, first.sources['scene.int'], 0)
        self.assertEqual(path.read_bytes(), raw)
        # Simulate a process exit after the part rename but before the journal checkpoint.
        job = self.service._load(self.operation)
        self.assertEqual(uploads.public(job)['received_bytes'], 0)
        retry = uploads.library_batch(job, self.service._guard(job))
        with self.assertRaises(GameAssetError) as caught:
            receive(retry, bytes([raw[0] ^ 1]) + raw[1:])
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(path.read_bytes(), raw)
        with patch('scriptneko.adapters.native_game_uploads.os.rename') as rename:
            receive(retry, raw)
            rename.assert_not_called()
        retry.flush()
        committed = self.service._load(self.operation)
        self.assertEqual(uploads.public(committed)['received_bytes'], len(raw))
        revision = committed['revision']
        replay = uploads.library_batch(committed, self.service._guard(committed))
        receive(replay, raw)
        replay.flush()
        self.assertEqual(self.service._load(self.operation)['revision'], revision)
        path.unlink()
        receive(replay, raw)
        replay.flush()
        repaired = self.service._load(self.operation)
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(repaired['progress']['done'], len(raw))
        self.assertEqual(uploads.public(repaired)['received_bytes'], len(raw))

    @patch('scriptneko.adapters.native_game_uploads.monotonic', return_value=0)
    def test_library_batch_flush_does_not_overwrite_accepted_cancellation(self, _clock):
        batch = self.begin_library_batch()
        self.service.uploads.part(1, self.operation, 'scene.int', 0, self.inputs['scene.int'],
                                  None, local=True, batch=batch)
        stopped = self.service._load(self.operation)
        stopped['state'] = 'cancelling'
        self.service._save(stopped)
        with self.assertRaises(GameAssetError) as caught:
            batch.flush()
        self.assertEqual(caught.exception.code, 'cancelled')
        self.assertEqual(self.service._load(self.operation), stopped)

    def test_assembled_receipts_do_not_resolve_parts_being_removed(self):
        self.service.begin(1, self.declarations())
        self.receive()
        job = self.service._load(self.operation)
        self.service.uploads._assemble(job, self.profile, lambda: None)
        with patch.object(self.service.uploads, '_part_path', side_effect=AssertionError('Stable assembled receipts touched disposable part paths')):
            receipt = self.service.uploads.public(job)
        self.assertEqual(receipt['received_bytes'], sum(len(raw) for raw in self.inputs.values()))
        self.assertTrue(all(source['parts'] for source in receipt['sources']))

    def receive(self, size=PART_SIZE, inputs=None):
        for name, raw in (self.inputs if inputs is None else inputs).items():
            for position in range(0, len(raw), size):
                data = raw[position:position + size]
                self.service.part(1, self.operation, name, position, data, sha256(data).hexdigest())

    def test_begin_freezes_canonical_declarations_and_requires_double_disk_admission(self):
        values = self.declarations()
        total = sum(len(raw) for raw in self.inputs.values())
        class Usage:
            free = 2 * total + 128 * 1024**2 - 1
        with patch('scriptneko.adapters.native_game_uploads.shutil.disk_usage', return_value=Usage()):
            with self.assertRaises(GameAssetError) as caught:
                self.service.begin(1, values)
        self.assertEqual(caught.exception.code, 'disk_space')
        self.assertEqual(list(self.service.root.iterdir()), [])
        first = self.service.begin(1, values)
        self.assertEqual(first['upload']['part_size'], 8 * 1024**2)
        self.assertEqual(first['upload']['total_bytes'], total)
        self.assertTrue(first['requires_upload'])
        self.assertEqual(self.service.begin(1, values)['import_id'], self.operation)
        changed = self.declarations()
        changed['files'][0]['size'] += 1
        with self.assertRaises(GameAssetError) as caught:
            self.service.begin(1, changed)
        self.assertEqual(caught.exception.code, 'conflict')

    def test_part_bounds_hash_and_immutable_replay_are_strict(self):
        self.service.begin(1, self.declarations())
        raw = self.inputs['scene.int']
        digest = sha256(raw).hexdigest()
        first = self.service.part(1, self.operation, 'scene.int', 0, raw, digest)
        self.assertEqual(first['part'], {'source_name': 'scene.int', 'position': 0, 'size': len(raw), 'sha256': digest})
        replay = self.service.part(1, self.operation, 'scene.int', 0, raw, digest)
        self.assertEqual(replay['revision'], first['revision'])
        for name, position, data, sha in (
                ('other.int', 0, raw, digest), ('scene.int', 1, raw, digest),
                ('scene.int', False, raw, digest), ('scene.int', -PART_SIZE, raw, digest),
                ('scene.int', 0, raw[:-1], digest), ('scene.int', 0, raw, 'A' * 64),
                ('scene.int', 0, raw, '0' * 64)):
            with self.subTest(position=position, name=name), self.assertRaises(GameAssetError):
                self.service.part(1, self.operation, name, position, data, sha)
        changed = bytes([raw[0] ^ 1]) + raw[1:]
        with self.assertRaises(GameAssetError) as caught:
            self.service.part(1, self.operation, 'scene.int', 0, changed, sha256(changed).hexdigest())
        self.assertEqual(caught.exception.code, 'conflict')
        with self.assertRaises(GameAssetError) as caught:
            self.service.seal(1, self.operation)
        self.assertEqual(caught.exception.code, 'upload_incomplete')
        self.assertIsNone(self.service._load(self.operation)['project'])

    def test_out_of_order_parts_restart_and_seal_publish_exact_sources(self):
        size = self.small_parts()
        self.service.begin(1, self.declarations())
        for name, raw in self.inputs.items():
            for position in reversed(range(0, len(raw), size)):
                data = raw[position:position + size]
                self.service.part(1, self.operation, name, position, data, sha256(data).hexdigest())
        self.service = GameAssetProjects(self.runtime)
        status = self.service.status(1, self.operation)
        self.assertEqual(status['state'], 'receiving')
        self.assertTrue(status['requires_upload'])
        self.assertEqual(status['upload']['received_bytes'], status['upload']['total_bytes'])
        self.service.seal(1, self.operation)
        result = self.ready()
        self.assertTrue(result['upload']['sealed'])
        self.assertFalse((self.service._directory(self.operation) / 'parts').exists())
        for name, raw in self.inputs.items():
            self.assertEqual((self.service._directory(self.operation) / 'inputs' / name).read_bytes(), raw)
            # Replies after sealing validate actual source slices, even though
            # the temporary part copies have already been removed.
            for position in range(0, len(raw), size):
                data = raw[position:position + size]
                self.assertEqual(self.service.part(1, self.operation, name, position, data, sha256(data).hexdigest())['state'], 'ready')

    def test_part_rename_without_receipt_recovers_same_bytes_and_rejects_changed_bytes(self):
        self.service.begin(1, self.declarations())
        raw = self.inputs['scene.int']
        with patch.object(self.service, '_save', side_effect=RuntimeError('Simulated receipt crash')):
            with self.assertRaises(RuntimeError):
                self.service.part(1, self.operation, 'scene.int', 0, raw, sha256(raw).hexdigest())
        changed = bytes([raw[0] ^ 1]) + raw[1:]
        with self.assertRaises(GameAssetError) as caught:
            self.service.part(1, self.operation, 'scene.int', 0, changed, sha256(changed).hexdigest())
        self.assertEqual(caught.exception.code, 'conflict')
        self.service.part(1, self.operation, 'scene.int', 0, raw, sha256(raw).hexdigest())
        self.assertEqual(self.service.status(1, self.operation)['upload']['received_bytes'], len(raw))

    def test_sealed_receiving_recovers_after_shutdown_without_upload_or_duplicate_project(self):
        self.service.begin(1, self.declarations())
        self.receive()
        entered = threading.Event()
        def stopped(job, profile):
            self.runtime.closing.set()
            entered.set()
            raise GameAssetError('cancelled', 'Simulated shutdown after archive publication')
        try:
            with patch.object(self.service, '_prepare', side_effect=stopped):
                self.service.seal(1, self.operation)
                self.assertTrue(entered.wait(10))
                deadline = time.monotonic() + 10
                while self.operation in self.service.running and time.monotonic() < deadline:
                    time.sleep(.02)
                status = self.service.status(1, self.operation)
                self.assertEqual(status['state'], 'receiving')
                self.assertTrue(status['upload']['sealed'])
                self.assertNotIn(self.operation, self.service.running)
            self.runtime.closing.clear()
            self.service = GameAssetProjects(self.runtime)
            result = self.ready()
            self.assertEqual(result['state'], 'ready')
        finally:
            self.runtime.closing.clear()

    def test_accepted_seal_survives_restart_before_any_worker_reads_parts(self):
        self.service.begin(1, self.declarations())
        self.receive()
        with patch.object(self.service.pool, 'submit') as queued:
            response = self.service.seal(1, self.operation)
        queued.assert_called_once()
        self.assertEqual(response['state'], 'receiving')
        self.assertTrue(response['upload']['sealed'])
        directory = self.service._directory(self.operation)
        self.assertFalse((directory / 'inputs').exists())
        self.assertEqual(self.service._load(self.operation)['input_fingerprints'], {})
        self.service = GameAssetProjects(self.runtime)
        result = self.ready()
        self.assertEqual(result['state'], 'ready')
        for name, raw in self.inputs.items():
            self.assertEqual((directory / 'inputs' / name).read_bytes(), raw)

    def test_corrupted_part_fails_before_project_creation(self):
        self.service.begin(1, self.declarations())
        self.receive()
        job = self.service._load(self.operation)
        source = job['upload']['sources'][0]
        path = self.service.uploads._part_path(job, source, 0)
        original = path.read_bytes()
        path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        with self.assertRaises(GameAssetError) as caught:
            self.service.part(1, self.operation, source['name'], 0, original, sha256(original).hexdigest())
        self.assertEqual(caught.exception.code, 'upload_changed')
        self.service.seal(1, self.operation)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            job = self.service._load(self.operation)
            if job['state'] == 'failed':
                break
            time.sleep(.02)
        self.assertEqual(job['state'], 'failed')
        self.assertIsNone(job['project'])
        self.assertEqual(job['error']['code'], 'upload_changed')
        self.assertFalse((self.service._directory(self.operation) / 'inputs').exists())

    def test_complete_wrong_edition_fingerprint_never_publishes_inputs_or_project(self):
        from test_game_asset_workspace import archive
        changed = dict(self.inputs)
        changed['scene.int'] = archive({'script.cst': self.text.replace(b'Hello', b'Wrong')})
        self.service.begin(1, self.declarations(changed))
        self.receive(inputs=changed)
        self.service.seal(1, self.operation)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            job = self.service._load(self.operation)
            if job['state'] == 'failed':
                break
            time.sleep(.02)
        self.assertEqual(job['state'], 'failed', {'progress': job['progress'], 'active': self.operation in self.service.running})
        self.assertEqual(job['error']['code'], 'source_fingerprint')
        self.assertIsNone(job['project'])
        self.assertFalse((self.service._directory(self.operation) / 'inputs').exists())

    def test_eight_mib_boundary_cannot_be_exceeded_in_one_part(self):
        values = self.declarations({'scene.int': b'x'})
        values['files'][0]['size'] = PART_SIZE + 1
        self.service.begin(1, values)
        with self.assertRaises(GameAssetError) as caught:
            self.service.part(1, self.operation, 'scene.int', 0, b'x' * (PART_SIZE + 1), '0' * 64)
        self.assertEqual(caught.exception.code, 'limit')
        self.assertFalse((self.service._directory(self.operation) / 'parts').exists())

    def test_authority_precedes_inspection_of_part_payload_and_metadata(self):
        class NotReadable:
            def __len__(self):
                raise AssertionError('Unauthorized native bytes were inspected')
        for operation in (
                lambda: self.service.begin(None, {'files': NotReadable()}),
                lambda: self.service.part(None, self.operation, 'scene.int', 0, NotReadable(), '0' * 64),
                lambda: self.service.seal(None, self.operation)):
            with self.assertRaises(ValueError) as caught:
                operation()
            self.assertEqual(caught.exception.code, 'unauthenticated')
        self.assertEqual(list(self.service.root.iterdir()), [])
