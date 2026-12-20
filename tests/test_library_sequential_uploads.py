"""Local copies retain part receipts while staging one file per source."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scriptneko.adapters.native_game_uploads import NativeGameUploads
from scriptneko.sdk import CodecRef, GameAssetError, GameAssetRule, GameSource


class SequentialIntakeTests(TestCase):
    def setUp(self):
        self.enterContext(patch('scriptneko.adapters.native_game_uploads.PART_SIZE', 4))
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.raw = b'abcdefghijk'
        self.name = 'data/scene.int'
        self.target = self.directory / 'inputs' / self.name
        self.digest = sha256(self.raw).hexdigest()
        file = {'name': self.name, 'size': len(self.raw)}
        frozen = file | {'relative_path': self.name, 'sha256': self.digest,
                         'identity': {'size': len(self.raw), 'mtime_ns': 0}}
        local = {'api_version': 1, 'selection_id': 'a' * 32, 'root': str(self.directory),
                 'store': 'steam', 'store_id': '123456', 'files': [frozen]}
        self.job = {'kind': 'import', 'state': 'receiving', 'actor_id': 1, 'import_id': 'b' * 32,
                    'source_transport': 'library', 'local_source': local, 'input_fingerprints': {},
                    'intent': {'files': [file], 'sources': [self.name]},
                    'upload': {'part_size': 4, 'sealed': False, 'sources': [file | {'parts': {}}]}}
        owner = SimpleNamespace(root=self.directory, lock=RLock(), running=set(),
                                _directory=lambda identity: self.directory, _save=self.save)
        self.uploads = NativeGameUploads(owner)
        rule = GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0'))
        source = GameSource(self.name, CodecRef('fixture:archive', '1.0.0'), (rule,), self.digest)
        self.profile = SimpleNamespace(sources=(source,))

    def save(self, job):
        self.job = deepcopy(job)

    def copy(self, stop=None):
        batch = self.uploads.library_batch(deepcopy(self.job), lambda: None, sequential=True)
        try:
            for position in range(0, stop or len(self.raw), 4):
                self.uploads.part(1, self.job['import_id'], self.name, position, self.raw[position:position + 4],
                                  None, local=True, batch=batch)
        finally:
            batch.close()
        return batch.stage

    def seal(self, stage):
        self.uploads._seal_library_stage(deepcopy(self.job), self.profile, lambda: None, stage)

    def test_partial_uncheckpointed_tail_resumes_and_publishes_the_same_file(self):
        stage = self.copy(4)
        file = stage / self.name
        with file.open('ab') as stream:
            stream.write(self.raw[4:6])
        self.assertEqual(self.uploads.public(self.job)['received_bytes'], 4)
        original = file.stat().st_ino
        self.copy()
        self.assertFalse(self.target.exists())
        self.assertEqual(file.read_bytes(), self.raw)
        self.assertEqual(self.uploads.public(self.job)['received_bytes'], len(self.raw))
        self.assertEqual(self.job['progress']['done'], len(self.raw))
        self.seal(stage)
        self.assertEqual(self.target.stat().st_ino, original)
        self.assertEqual(self.target.read_bytes(), self.raw)
        self.assertEqual(self.job['input_fingerprints'][self.name]['sha256'], self.digest)
        self.uploads._remove_parts(self.job)
        self.assertFalse((self.directory / 'parts').exists())

    def test_conflicting_prefix_is_never_overwritten(self):
        stage = self.copy(4)
        (stage / self.name).write_bytes(b'AAAA')
        with self.assertRaises(GameAssetError) as caught:
            self.copy()
        self.assertEqual(caught.exception.code, 'upload_changed')
        self.assertEqual((stage / self.name).read_bytes(), b'AAAA')
        self.assertFalse(self.target.exists())

    def test_corruption_after_copy_is_rejected_before_publication(self):
        stage = self.copy()
        (stage / self.name).write_bytes(b'X' + self.raw[1:])
        with self.assertRaises(GameAssetError) as caught:
            self.seal(stage)
        self.assertEqual(caught.exception.code, 'upload_changed')
        self.assertFalse(self.target.exists())

    def test_interruption_after_fingerprint_checkpoint_resumes_without_live_game(self):
        stage = self.copy()
        with patch('scriptneko.adapters.native_game_uploads.os.rename', side_effect=OSError):
            with self.assertRaises(OSError):
                self.seal(stage)
        self.assertTrue(self.uploads.can_resume_seal(self.job))
        self.assertFalse(self.uploads._inputs_ready(self.job, lambda: None))
        self.seal(stage)
        self.assertTrue(self.uploads._inputs_ready(self.job, lambda: None))

    def test_legacy_parts_directory_keeps_split_transport(self):
        (self.directory / 'parts').mkdir()
        self.assertIsNone(self.copy())
        self.assertEqual(self.uploads.public(self.job)['received_bytes'], len(self.raw))
        self.uploads._assemble(self.job, self.profile, lambda: None)
        self.assertEqual(self.target.read_bytes(), self.raw)
