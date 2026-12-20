"""Native metadata snapshots serialize real Windows handles with publication."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scriptneko.adapters import game_asset_projects as metadata
from scriptneko.adapters.game_asset_exports import GameAssetExports
from scriptneko.adapters.game_asset_projects import GameAssetProjects


class NativeJobMetadataTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix='native-job-metadata-')
        self.addCleanup(directory.cleanup)
        self.identity = 'a' * 32
        self.project = SimpleNamespace(id='metadata-fixture', folder='Fixture',
                                       metadata={'_game_assets_import': self.identity})
        projects = SimpleNamespace(
            user=lambda actor: {'is_active': True, 'role': 'admin'} if actor == 1 else None,
            get=lambda identity: self.project if identity == self.project.id else None)

        @contextmanager
        def project_work():
            yield SimpleNamespace(projects=projects)

        runtime = SimpleNamespace(paths=SimpleNamespace(root=Path(directory.name)),
                                  executor=lambda workers: None, project_work=project_work)
        self.service = GameAssetProjects(runtime)
        self.exports = GameAssetExports(self.service)
        self.path = self.service._directory(self.identity) / 'job.json'
        self.path.parent.mkdir()
        self.job = {'import_id': self.identity, 'actor_id': 1, 'kind': 'import',
                    'state': 'preparing', 'project': {'id': self.project.id, 'folder': self.project.folder},
                    'intent': {'source_locale': 'en', 'target_locale': 'pl',
                               'import_kinds': ['dialogue', 'image']},
                    'progress': {'phase': 'publishing', 'done': 0, 'total': 2}}
        self.service._save(self.job)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows replacement sharing semantics')
    def test_an_ordinary_open_handle_really_blocks_metadata_replacement(self):
        updated = deepcopy(self.job)
        updated['progress']['done'] = 1
        with self.path.open('rb') as stream:
            self.assertFalse(stream.closed)
            with self.assertRaises(PermissionError):
                self.service._save(updated)
        self.service._save(updated)
        self.assertEqual(self.service._load(self.identity)['progress']['done'], 1)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows replacement sharing semantics')
    def test_unlocked_status_callers_close_their_snapshot_before_progress_replacement(self):
        readers = (
            ('project_status', 'import', 'preparing',
             lambda: self.service.project_status(1, self.project.id)),
            ('export_ready_job', 'export', 'ready',
             lambda: self.exports._ready_job(1, self.project.id, self.identity)),
        )
        for name, kind, state, read in readers:
            with self.subTest(caller=name):
                self.job.update(kind=kind, state=state)
                self.service._save(self.job)
                revision = self.job['revision']
                updated = deepcopy(self.job)
                updated['progress']['done'] = 1
                opened, release, attempted, finished = Event(), Event(), Event(), Event()
                original_open = Path.open

                @contextmanager
                def pause_open(path, mode='r', *args, **kwargs):
                    # Delegate to a real ordinary handle: the regression must
                    # exercise Windows sharing, rather than fake os.replace.
                    with original_open(path, mode, *args, **kwargs) as stream:
                        if path == self.path and mode in ('r', 'rb'):
                            opened.set()
                            if not release.wait(5):
                                raise AssertionError('Metadata reader was not released')
                        yield stream

                def advance():
                    attempted.set()
                    try:
                        self.service._save(updated)
                    finally:
                        finished.set()

                with ThreadPoolExecutor(max_workers=2) as pool, patch.object(Path, 'open', pause_open):
                    reader = pool.submit(read)
                    try:
                        self.assertTrue(opened.wait(5), 'Status did not open its metadata snapshot')
                        writer = pool.submit(advance)
                        self.assertTrue(attempted.wait(5), 'Progress writer did not start')
                        if finished.wait(.2):
                            writer.result(timeout=1)
                            self.fail('Progress replaced metadata while its reader was open')
                    finally:
                        release.set()
                    snapshot = reader.result(timeout=5)
                    writer.result(timeout=5)
                self.assertEqual(snapshot['revision'], revision)
                self.assertEqual(snapshot['progress']['done'], 0)
                stored = self.service._load(self.identity)
                self.assertGreater(stored['revision'], revision)
                self.assertEqual(stored['progress']['done'], 1)

    def test_json_parsing_releases_the_metadata_lock_and_keeps_a_private_snapshot(self):
        entered, release, saved = Event(), Event(), Event()
        original_loads = metadata.json.loads
        revision = self.job['revision']
        updated = deepcopy(self.job)
        updated['progress']['done'] = 1

        def parse(raw, *args, **kwargs):
            # Pause the reader's first parse only. The writer reloads current
            # metadata before preserving cancellation/publication state, and
            # must be free to parse its independent snapshot during this pause.
            if not entered.is_set():
                entered.set()
                if not release.wait(5):
                    raise AssertionError('Metadata parsing was not released')
            return original_loads(raw, *args, **kwargs)

        def advance():
            self.service._save(updated)
            saved.set()

        with ThreadPoolExecutor(max_workers=2) as pool, patch.object(metadata.json, 'loads', side_effect=parse):
            reader = pool.submit(self.service._load, self.identity)
            try:
                self.assertTrue(entered.wait(5))
                writer = pool.submit(advance)
                self.assertTrue(saved.wait(2), 'JSON parsing holds the progress lock')
                writer.result(timeout=2)
            finally:
                release.set()
            snapshot = reader.result(timeout=5)
        self.assertEqual(snapshot['revision'], revision)
        self.assertEqual(snapshot['progress']['done'], 0)
        self.assertEqual(self.service._load(self.identity)['progress']['done'], 1)
