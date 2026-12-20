"""Startup evidence uses fixed metadata and disposable files; no server/profile run."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scriptneko.bootstrap.startup_timings import (
    LAST, PREVIOUS, MAX_BYTES, MAX_RECORDS, STAGES, StartupTimings, _checked_report, _safe_file,
)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class StartupTimingTests(unittest.TestCase):
    def collector(self, root, clock=None):
        result = StartupTimings(clock=clock or Clock())
        result.bind(root)
        return result

    def ready(self, collector):
        queued = []
        collector.waiting_for_listener()
        collector.ready(queued.append)
        self.assertEqual(len(queued), 1)
        queued[0]()

    def test_monotonic_fixed_stages_and_ready_flush_is_owned_and_deferred(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            clock = Clock()
            timing = self.collector(root, clock)
            timing.transition('factory.imports')
            clock.now = .125
            timing.transition('factory.composition')
            clock.now = .250
            timing.stop_transition()
            timing.waiting_for_listener()
            clock.now = .300
            queued = []
            timing.ready(queued.append)
            self.assertEqual(list(root.iterdir()), [], 'Listener callback must not access report files')
            timing.ready(queued.append)
            self.assertEqual(len(queued), 1)
            queued[0]()
            result = json.loads((root / LAST).read_text('utf8'))
            self.assertEqual(result['outcome'], 'ready')
            self.assertEqual(result['total_ms'], 300)
            self.assertEqual([row['duration_ms'] for row in result['stages']], [125, 125, 50])
            self.assertTrue(_checked_report((root / LAST).read_bytes()))

    def test_failure_records_no_exception_paths_config_or_unknown_labels(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            timing = self.collector(root)
            for value in ('secret-password', 'C:\\private\\path', ['not', 'a', 'label']):
                timing.transition(value)
                with timing.phase(value):
                    pass
            error = ValueError('password=top-secret C:\\private\\path')
            with self.assertRaises(ValueError) as caught:
                with timing.phase('factory.database'):
                    raise error
            self.assertIs(caught.exception, error)
            timing.failed()
            raw = (root / LAST).read_text('utf8')
            self.assertNotIn('password', raw)
            self.assertNotIn('private', raw)
            result = json.loads(raw)
            self.assertEqual(result['outcome'], 'failed')
            self.assertEqual(result['stages'], [{'stage': 'factory.database', 'duration_ms': 0.0, 'outcome': 'failed'}])

    def test_only_last_and_one_bounded_previous_report_survive_three_starts(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for elapsed in (1, 2, 3):
                clock = Clock()
                timing = self.collector(root, clock)
                clock.now = elapsed
                self.ready(timing)
            self.assertEqual(json.loads((root / LAST).read_text('utf8'))['total_ms'], 3000)
            self.assertEqual(json.loads((root / PREVIOUS).read_text('utf8'))['total_ms'], 2000)
            self.assertEqual({p.name for p in root.iterdir()}, {LAST, PREVIOUS})
            self.assertTrue(all(p.stat().st_size <= MAX_BYTES for p in root.iterdir()))

    def test_invalid_duplicate_key_previous_is_not_copied_as_diagnostic_content(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / LAST).write_text('{"schema_version":1,"outcome":"secret","outcome":"ready","total_ms":1,"stages":[]}', encoding='utf8')
            self.ready(self.collector(root))
            self.assertFalse((root / PREVIOUS).exists())
            self.assertNotIn('secret', (root / LAST).read_text('utf8'))
            self.assertFalse(_checked_report(b'{"schema_version":true,"outcome":"ready","total_ms":0,"stages":[]}'))
            self.assertFalse(_checked_report(('{"schema_version":1,"outcome":"ready","total_ms":' + '9' * 500 + ',"stages":[]}').encode()))

    def test_record_count_is_bounded_and_repeated_stage_labels_are_not_unbounded(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            timing = self.collector(root)
            for _ in range(100):
                for name in STAGES:
                    with timing.phase(name):
                        pass
            self.ready(timing)
            result = json.loads((root / LAST).read_text('utf8'))
            self.assertLessEqual(len(result['stages']), MAX_RECORDS)
            self.assertEqual(len({row['stage'] for row in result['stages']}), len(result['stages']))
            self.assertLessEqual((root / LAST).stat().st_size, MAX_BYTES)

    def test_storage_or_thread_admission_failure_never_changes_startup(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            timing = self.collector(root)
            with patch('scriptneko.bootstrap.startup_timings._write_new', side_effect=OSError('disk failure')):
                self.ready(timing)
            self.assertFalse((root / LAST).exists())
            other = self.collector(root)
            other.ready(Mock(side_effect=RuntimeError('thread unavailable')))
            self.assertFalse((root / LAST).exists())

    def test_reparse_and_directory_targets_are_rejected(self):
        fake = Mock()
        fake.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_size=12,
                                                   st_file_attributes=0x400)
        self.assertFalse(_safe_file(fake))
        fake.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_size=0,
                                                   st_file_attributes=0)
        self.assertFalse(_safe_file(fake))

    def test_setup_rejection_never_removes_preexisting_pending_slots(self):
        for case in ('root-reparse', 'last-oversized', 'last-directory', 'pending-directory'):
            with self.subTest(case=case), TemporaryDirectory() as temporary:
                root = Path(temporary)
                pending = root / 'startup-timings.pending.json'
                previous_pending = root / 'startup-timings.previous.pending.json'
                previous_pending.write_bytes(b'keep previous pending')
                if case == 'pending-directory':
                    pending.mkdir()
                else:
                    pending.write_bytes(b'keep pending')
                if case == 'last-oversized':
                    (root / LAST).write_bytes(b'x' * (MAX_BYTES + 1))
                elif case == 'last-directory':
                    (root / LAST).mkdir()
                original_lstat = Path.lstat
                def inspect(path):
                    if case == 'root-reparse' and path == root:
                        return SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_size=0,
                                               st_file_attributes=0x400)
                    return original_lstat(path)
                with patch.object(Path, 'lstat', inspect):
                    self.ready(self.collector(root))
                self.assertEqual(previous_pending.read_bytes(), b'keep previous pending')
                if case == 'pending-directory':
                    self.assertTrue(pending.is_dir())
                else:
                    self.assertEqual(pending.read_bytes(), b'keep pending')

    def test_link_targets_are_never_followed_or_replaced(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            outside = root / 'outside.txt'
            outside.write_bytes(b'private-original')
            target = root / LAST
            try:
                target.symlink_to(outside)
            except OSError as error:
                self.skipTest('File symlinks require an unavailable Windows privilege: ' + type(error).__name__)
            self.ready(self.collector(root))
            self.assertTrue(target.is_symlink())
            self.assertEqual(outside.read_bytes(), b'private-original')

    def test_embedded_factory_default_does_not_create_timing_report(self):
        from scriptneko.bootstrap.factory import create_app
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runtime = SimpleNamespace()
            app = SimpleNamespace(extensions={'scriptneko': runtime})
            with patch('scriptneko.bootstrap.factory._create_app', return_value=app):
                create_app(root)
            runtime.data_lease.close()
            self.assertFalse((root / LAST).exists())

    def test_factory_failure_is_reported_before_lease_release_and_preserves_error(self):
        from scriptneko.bootstrap.factory import create_app
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            timing = StartupTimings(clock=Clock())
            error = RuntimeError('Do not log this private value')
            with patch('scriptneko.bootstrap.factory._create_app', side_effect=error):
                with self.assertRaises(RuntimeError) as caught:
                    create_app(root, startup_timings=timing)
            self.assertIs(caught.exception, error)
            self.assertEqual(json.loads((root / LAST).read_text('utf8'))['outcome'], 'failed')
            self.assertNotIn('private', (root / LAST).read_text('utf8'))
            from scriptneko.bootstrap.locking import DataDirectoryLock
            with DataDirectoryLock(root):
                pass

    def test_cli_print_and_password_recovery_never_enable_startup_reports(self):
        from scriptneko.bootstrap.cli import main
        with TemporaryDirectory() as temporary, \
                patch('scriptneko.bootstrap.cli.StartupTimings', side_effect=AssertionError('Unexpected diagnostics')), \
                redirect_stdout(StringIO()):
            main(['--data-dir', temporary, '--print-data-dir'])
            with patch('tools.reset_admin_password.main', return_value=0):
                main(['--data-dir', temporary, '--reset-admin-password'])

    def test_runtime_ready_uses_existing_owned_background_path_after_grace_admission(self):
        from scriptneko.bootstrap.lifecycle import Runtime
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runtime = Runtime(SimpleNamespace(), {}, SimpleNamespace(), defer_workers=True)
            runtime.startup_timings = self.collector(root)
            runtime.startup_timings.waiting_for_listener()
            queued = []
            def background(target):
                queued.append(target)
                return target
            with patch.object(runtime, 'start_background', side_effect=background):
                returned = runtime.resume_workers_after()
            self.assertEqual(len(queued), 2)
            self.assertIs(returned, queued[0], 'The existing worker-grace thread remains the return value')
            self.assertFalse((root / LAST).exists())
            queued[1]()
            self.assertEqual(json.loads((root / LAST).read_text('utf8'))['outcome'], 'ready')
