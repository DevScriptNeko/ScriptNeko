"""Coordinator boundaries using injected ports; never an installed game or native picker."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Condition, Event, Thread
from unittest.mock import Mock, patch
from types import SimpleNamespace
import unittest

from scriptneko.services.projects import ProjectError
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_application.native import GameApplicationError


PROJECT = 'a' * 32
OTHER_PROJECT = 'b' * 32
SOURCE = 'c' * 32
OPERATION = 'd' * 32
OTHER_OPERATION = 'e' * 32
LOCATION_REVISION = 'a' * 64
PUBLIC_ERRORS = (ProjectError, GameAssetError)


def launch_id(operation):
    return sha256(('application-launch:' + operation).encode()).hexdigest()[:32]


class SimulatedPowerLoss(BaseException):
    pass


class ManualExecutor:
    def __init__(self):
        self.jobs = []

    def submit(self, function, *arguments):
        self.jobs.append((function, arguments))

    def run(self):
        function, arguments = self.jobs.pop(0)
        function(*arguments)


class ObservedCondition(Condition):
    def __init__(self):
        super().__init__()
        self.waiting = Event()
        self.wait_count = 0

    def wait(self, timeout=None):
        self.wait_count += 1
        self.waiting.set()
        return super().wait(timeout)


class FakeInstallation:
    def __init__(self, fixture):
        self.fixture = fixture
        self.root = fixture.root / 'synthetic-game-root'
        self.root.mkdir()
        self.active_leases = 0
        self.leases = 0
        self.revision = LOCATION_REVISION
        self.executable = {'filename': 'Synthetic.exe'}
        self.launches = []
        self.launch_state = 'launched'
        self.launch_error = None
        self.after_launch = None
        self.launch_exception = None

    def authorize(self, actor, project_id):
        self.fixture.authorize(actor, project_id)

    def get_directory(self, actor, project_id):
        self.authorize(actor, project_id)
        self.fixture.reads.append('directory')
        return self.root

    def location(self, actor, project_id):
        self.authorize(actor, project_id)
        return {'success': True, 'available': True, 'executable': deepcopy(self.executable), 'revision': self.revision,
                'directory': {'name': self.root.name}}

    def launch_after_application(self, actor, project_id, operation_id, *, expected_revision, application_id):
        self.authorize(actor, project_id)
        assert self.active_leases == 0, 'process handoff must follow the complete application lease release'
        assert expected_revision == self.revision, 'launch must use the reviewed installation revision'
        self.launches.append((actor, project_id, operation_id, expected_revision, application_id))
        if self.after_launch:
            self.after_launch()
        if self.launch_exception:
            raise self.launch_exception
        return self.status(actor, project_id, operation_id)

    def status(self, actor, project_id, operation_id):
        self.authorize(actor, project_id)
        return {'success': True, 'operation_id': operation_id, 'kind': 'launch', 'state': self.launch_state,
                'revision': 1, 'binding': {'filename': 'Synthetic.exe'}, 'error': deepcopy(self.launch_error)}

    def events(self, actor, project_id, operation_id):
        yield self.status(actor, project_id, operation_id)

    @contextmanager
    def lease_directory(self, actor, project_id, *, expected_revision=None):
        self.authorize(actor, project_id)
        if expected_revision is not None and expected_revision != self.revision:
            raise ProjectError('binding_changed', 'Synthetic stale installation binding')
        self.leases += 1
        self.active_leases += 1
        try:
            yield self.root
        finally:
            self.active_leases -= 1


class FakeExports:
    def __init__(self, fixture):
        self.fixture = fixture
        self.plan = {'schema_version': 1, 'project_id': PROJECT, 'source_import_id': SOURCE,
                     'fingerprint': 'f' * 64,
                     'files': [{'name': 'scene.int', 'path': 'data/scene.int', 'size': 4, 'sha256': '1' * 64}]}
        self.receipt = {'import_id': OTHER_OPERATION, 'kind': 'export', 'project': {'id': PROJECT},
                        'source_import_id': SOURCE, 'state': 'ready', 'revision': 1,
                        'outputs': [{'name': 'scene.int', 'size': 8, 'sha256': '2' * 64}]}
        self.prepared = []
        self.image_choices = []
        self.status_calls = 0
        self.failure_reads = []
        self.files = []
        self.after_prepare = None
        self.cancelled = []

    def application_plan(self, actor, project_id):
        self.fixture.authorize(actor, project_id)
        self.fixture.reads.append('plan')
        return deepcopy(self.plan)

    def prepare(self, actor, project_id, operation_id, *, include_images):
        self.fixture.authorize(actor, project_id)
        self.prepared.append(operation_id)
        self.image_choices.append(include_images)
        self.receipt['import_id'] = operation_id
        self.receipt['selection'] = {'include_images': include_images}
        if self.after_prepare:
            self.after_prepare()
        return deepcopy(self.receipt)

    def status(self, actor, operation_id):
        self.fixture.authorize(actor, PROJECT)
        self.status_calls += 1
        return deepcopy(self.receipt)

    def cancel(self, actor, project_id, operation_id):
        self.fixture.authorize(actor, project_id)
        self.cancelled.append(operation_id)
        if self.receipt['state'] == 'preparing':
            self.receipt.update(state='cancelled', revision=self.receipt['revision'] + 1)
        return deepcopy(self.receipt)

    def failure_code(self, actor, project_id, operation_id):
        self.fixture.authorize(actor, project_id)
        self.failure_reads.append(operation_id)
        if self.receipt.get('project', {}).get('id') != project_id or self.receipt['import_id'] != operation_id:
            raise GameAssetError('not_found', 'Synthetic child is unavailable')
        return (self.receipt.get('error') or {}).get('code') if self.receipt['state'] == 'failed' else None

    def file(self, actor, project_id, operation_id, name):
        self.fixture.authorize(actor, project_id)
        self.files.append(name)
        return self.fixture.root / 'synthetic-delivery.int', deepcopy(self.receipt['outputs'][0])


class FakeEngine:
    def __init__(self, fixture):
        self.fixture = fixture
        self.runs = []
        self.recoveries = []
        self.pending = False
        self.error = None
        self.after_run = None

    def inspect(self, root, plan):
        return {'pending': self.pending}

    def run(self, root, plan, outputs, operation_id, backup=True, on_progress=None, *, checkpoint=None):
        assert self.fixture.installation.active_leases == 1, 'writes require an active folder lease'
        self.runs.append((root, deepcopy(plan), deepcopy(outputs), operation_id, backup))
        if checkpoint:
            checkpoint('applying')
        if on_progress:
            on_progress({'phase': 'applying', 'done': 1, 'total': 2})
        if self.error:
            raise self.error
        if self.after_run:
            self.after_run()
        if checkpoint:
            checkpoint('committing')
        return {'status': 'completed', 'changed': 1, 'backup': backup, 'operationId': operation_id}

    def recover(self, root, plan, on_progress=None):
        assert self.fixture.installation.active_leases == 1
        self.recoveries.append((root, deepcopy(plan)))
        if self.error:
            raise self.error
        self.pending = False
        return {'status': 'recovered', 'operationId': OPERATION}


class ExportFailureProjectionTests(unittest.TestCase):
    def test_failure_query_cannot_schedule_work_and_requires_matching_owner_project_and_kind(self):
        from scriptneko.adapters.game_asset_exports import GameAssetExports
        imports = SimpleNamespace(runtime=SimpleNamespace(), lock=Condition(), authorize=Mock(),
                                  _owned=Mock(), pool=Mock())
        exports = GameAssetExports(imports)
        receipt = {'kind': 'export', 'project': {'id': PROJECT}, 'state': 'failed',
                   'error': {'code': 'disk_space', 'message': 'C:/private/example'}}
        imports._owned.return_value = receipt
        self.assertEqual(exports.failure_code(1, PROJECT, OPERATION), 'disk_space')
        imports.authorize.assert_called_with(1, PROJECT)
        imports._owned.assert_called_with(1, OPERATION)
        for state in ('preparing', 'ready', 'cancelled'):
            imports._owned.return_value = receipt | {'state': state}
            self.assertIsNone(exports.failure_code(1, PROJECT, OPERATION))
        for change in ({'project': {'id': OTHER_PROJECT}}, {'kind': 'import'}):
            imports._owned.return_value = receipt | change
            with self.assertRaises(GameAssetError) as caught:
                exports.failure_code(1, PROJECT, OPERATION)
            self.assertEqual(caught.exception.code, 'not_found')
        imports._owned.side_effect = GameAssetError('not_found', 'Other owner')
        with self.assertRaises(GameAssetError):
            exports.failure_code(2, PROJECT, OPERATION)
        imports.pool.submit.assert_not_called()


class NativeGameApplicationServiceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.allowed = {(1, PROJECT), (1, OTHER_PROJECT), (2, PROJECT)}
        self.reads = []
        self.executor = ManualExecutor()
        self.installation = FakeInstallation(self)
        self.exports = FakeExports(self)
        self.engine = FakeEngine(self)
        self.changed = ObservedCondition()
        self.runtime = SimpleNamespace(closing=Event(), game_launcher=self.installation,
                                       game_asset_exports=self.exports,
                                       game_asset_projects=SimpleNamespace(authorize=self.authorize, changed=self.changed))

    def authorize(self, actor, project_id):
        if (actor, project_id) not in self.allowed:
            raise ProjectError('forbidden', 'Synthetic access denied')

    def make(self, executor=None):
        from scriptneko.adapters.native_game_application import NativeGameApplications
        service = NativeGameApplications(self.root / 'private-application', self.runtime,
                                         engine=self.engine, executor=executor or self.executor)
        self.addCleanup(service.stop)
        return service

    def run_apply(self, service, operation_id=OPERATION, **options):
        options.setdefault('location_revision', LOCATION_REVISION)
        receipt = service.begin(1, PROJECT, operation_id, **options)
        self.assertEqual(receipt['state'], 'preparing', receipt)
        self.executor.run()
        return service.status(1, PROJECT, operation_id)

    def assert_public(self, value):
        encoded = json.dumps(value)
        self.assertNotIn(str(self.root), encoded)
        self.assertNotIn('synthetic-game-root', encoded)
        self.assertNotIn('synthetic-delivery', encoded)
        self.assertNotIn('private-application', encoded)

    def test_explicit_begin_snapshots_export_under_folder_lease_and_does_not_disclose_local_paths(self):
        service = self.make()
        before = service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        self.assertEqual(before['state'], 'preparing')
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(len(self.executor.jobs), 1)
        self.executor.run()
        result = service.status(1, PROJECT, OPERATION)
        self.assertEqual(result['state'], 'completed', result)
        self.assertEqual(result['kind'], 'apply')
        self.assertEqual(result['result']['changed'], 1)
        self.assertTrue(result['result']['backup'])
        self.assertEqual(self.exports.files, ['scene.int'])
        self.assertEqual(len(self.engine.runs), 1)
        self.assertEqual(self.installation.active_leases, 0)
        self.assert_public(before)
        self.assert_public(result)

    def test_native_export_disk_failure_preserves_actionable_safe_cause_without_installed_writes(self):
        self.exports.receipt.update(state='failed', error={'code': 'disk_space', 'message': str(self.root / 'private-error')})
        service = self.make()
        result = self.run_apply(service, launch_game=True)
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['error']['code'], 'storage_full')
        self.assertEqual(result['result'], None)
        self.assertEqual(result['launch'], None)
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])
        self.assert_public(result)

    def test_bc1_refusal_is_actionable_and_never_exposes_plugin_message(self):
        self.exports.receipt.update(state='failed', error={'code': 'bc1_alpha_ambiguous', 'message': str(self.root / 'private-error')})
        service = self.make()
        result = self.run_apply(service, launch_game=True)
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['error']['code'], 'bc1_alpha_ambiguous')
        self.assertNotIn('private-error', result['error']['message'])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])
        self.assert_public(result)

    def test_bc1_palette_refusal_is_actionable_and_private(self):
        self.exports.receipt.update(state='failed', error={'code': 'bc1_palette_unsupported', 'message': str(self.root / 'private-error')})
        service = self.make()
        result = self.run_apply(service, launch_game=True)
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['error']['code'], 'bc1_palette_unsupported')
        self.assertNotIn('private-error', result['error']['message'])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])
        self.assert_public(result)

    def legacy_export_failure(self):
        self.exports.receipt.update(state='failed', error={'code': 'disk_space', 'message': str(self.root / 'private-error')})
        service = self.make()
        self.run_apply(service)
        with service._db() as connection:
            row = connection.execute('SELECT record FROM operations WHERE operation_id=?', (OPERATION,)).fetchone()
            job = json.loads(row['record'])
            job['error'] = {'code': 'export_failed', 'message': 'The verified native export did not finish successfully.'}
            service._save(connection, job)
        return service

    def test_historical_failed_receipts_are_projected_read_only_with_no_export_resume(self):
        service = self.legacy_export_failure()
        with service._db() as connection:
            before = connection.execute('SELECT record FROM operations WHERE operation_id=?', (OPERATION,)).fetchone()['record']
        with patch.object(self.exports, 'status', side_effect=AssertionError('Diagnostics must not resume exports')):
            values = [service.status(1, PROJECT, OPERATION), service.latest(1, PROJECT), *service.events(1, PROJECT, OPERATION)]
        self.assertEqual(len(values), 3)
        for value in values:
            self.assertEqual(value['state'], 'failed')
            self.assertEqual(value['error']['code'], 'storage_full')
            self.assert_public(value)
        with service._db() as connection:
            after = connection.execute('SELECT record FROM operations WHERE operation_id=?', (OPERATION,)).fetchone()['record']
        self.assertEqual(before, after)
        self.assertEqual(self.executor.jobs, [])
        self.assertEqual(len(self.exports.prepared), 1)
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])
        self.assertEqual(self.exports.failure_reads, [sha256(('local-application-export:' + OPERATION).encode()).hexdigest()[:32]] * 3)

    def test_historical_bc1_refusal_projects_the_safe_specific_code(self):
        service = self.legacy_export_failure()
        self.exports.receipt.update(state='failed', error={'code': 'bc1_alpha_ambiguous', 'message': str(self.root / 'private-error')})
        result = service.status(1, PROJECT, OPERATION)
        self.assertEqual(result['error']['code'], 'bc1_alpha_ambiguous')
        self.assertNotIn('private-error', result['error']['message'])
        self.assertEqual(self.executor.jobs, [])
        self.assertEqual(self.engine.runs, [])
        self.assert_public(result)

    def test_historical_diagnostics_missing_unknown_or_nonterminal_child_remain_generic(self):
        service = self.legacy_export_failure()
        for state, code in [('failed', 'unknown-code'), ('preparing', 'disk_space')]:
            self.exports.receipt.update(state=state, error={'code': code, 'message': str(self.root / 'private-error')})
            self.assertEqual(service.status(1, PROJECT, OPERATION)['error']['code'], 'export_failed')
        with patch.object(self.exports, 'failure_code', side_effect=GameAssetError('not_found', 'Missing child')):
            self.assertEqual(service.status(1, PROJECT, OPERATION)['error']['code'], 'export_failed')
        self.assertEqual(self.exports.status_calls, 0)
        self.assertEqual(self.executor.jobs, [])

    def test_historical_diagnostic_authority_is_rechecked_and_never_crosses_an_owner(self):
        service = self.legacy_export_failure()
        for actor, project in [(2, PROJECT), (1, OTHER_PROJECT)]:
            with self.subTest(actor=actor, project=project), self.assertRaises(PUBLIC_ERRORS):
                service.status(actor, project, OPERATION)
        with patch.object(self.exports, 'failure_code', side_effect=ProjectError('forbidden', 'Revoked')):
            with self.assertRaises(ProjectError) as caught:
                service.status(1, PROJECT, OPERATION)
        self.assertEqual(caught.exception.code, 'forbidden')

    def test_lost_ack_repeated_id_is_stable_and_mismatched_intent_is_rejected(self):
        service = self.make()
        first = service.begin(1, PROJECT, OPERATION, backup=True, location_revision=LOCATION_REVISION)
        self.assertEqual(service.begin(1, PROJECT, OPERATION, backup=True, location_revision=LOCATION_REVISION), first)
        self.assertEqual(len(self.executor.jobs), 1)
        with self.assertRaises(PUBLIC_ERRORS):
            service.begin(1, PROJECT, OPERATION, backup=False, location_revision=LOCATION_REVISION)
        self.executor.run()
        final = service.status(1, PROJECT, OPERATION)
        self.assertEqual(service.begin(1, PROJECT, OPERATION, backup=True, location_revision=LOCATION_REVISION), final)
        self.assertEqual(len(self.engine.runs), 1)
        self.assertEqual(len(self.exports.prepared), 1)
        self.assertEqual(self.executor.jobs, [])
        with self.assertRaises(PUBLIC_ERRORS):
            service.begin(1, PROJECT, OPERATION, recover=True, location_revision=LOCATION_REVISION)
        with self.assertRaises(PUBLIC_ERRORS):
            service.begin(1, PROJECT, OPERATION, location_revision='0' * 64)

    def test_a_stale_installation_revision_cannot_prepare_an_export_or_start_writes(self):
        service = self.make()
        try:
            service.begin(1, PROJECT, OPERATION, location_revision='0' * 64)
        except PUBLIC_ERRORS as error:
            self.assertIn(error.code, ('binding_changed', 'conflict'))
        else:
            self.executor.run()
            final = service.status(1, PROJECT, OPERATION)
            self.assertEqual(final['state'], 'failed', final)
            self.assertEqual(final['error']['code'], 'binding_changed')
        self.assertEqual(self.exports.prepared, [])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.active_leases, 0)

    def test_authorization_precedes_private_reads_and_operation_ownership_is_enforced(self):
        service = self.make()
        for method in (lambda: service.begin(99, PROJECT, OPERATION, location_revision=LOCATION_REVISION),
                       lambda: service.status(99, PROJECT, OPERATION),
                       lambda: service.pending(99, PROJECT),
                       lambda: next(service.events(99, PROJECT, OPERATION))):
            with self.assertRaises(PUBLIC_ERRORS):
                method()
        self.assertEqual(self.reads, [])
        self.assertEqual(self.executor.jobs, [])
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        for actor, project_id in ((2, PROJECT), (1, OTHER_PROJECT)):
            with self.subTest(actor=actor, project_id=project_id):
                with self.assertRaises(PUBLIC_ERRORS) as error:
                    service.status(actor, project_id, OPERATION)
                self.assertEqual(error.exception.code, 'not_found')
        self.allowed.remove((1, PROJECT))
        with self.assertRaises(PUBLIC_ERRORS):
            service.status(1, PROJECT, OPERATION)

    def test_source_import_and_fresh_plan_must_match_before_any_write(self):
        for mutate in ('source_import', 'fingerprint'):
            with self.subTest(mutate=mutate):
                # Separate private journals avoid reusing a completed operation across subtests.
                operation = OPERATION if mutate == 'source_import' else OTHER_OPERATION
                service = self.make()
                if mutate == 'source_import':
                    self.exports.receipt['source_import_id'] = '0' * 32
                else:
                    self.exports.after_prepare = lambda: self.exports.plan.update(fingerprint='0' * 64)
                final = self.run_apply(service, operation)
                self.assertEqual(final['state'], 'failed', final)
                self.assertIsNotNone(final['error'])
                self.assertEqual(self.engine.runs, [])
                self.assertEqual(self.installation.active_leases, 0)
                self.assert_public(final)
                service.stop()
                self.exports.receipt['source_import_id'] = SOURCE

    def test_failed_export_stops_before_resolving_delivery_files_or_running_engine(self):
        self.exports.receipt.update(state='failed', error={'code': 'synthetic', 'message': str(self.root / 'private-error')})
        service = self.make()
        final = self.run_apply(service)
        self.assertEqual(final['state'], 'failed', final)
        self.assertEqual(self.exports.files, [])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.active_leases, 0)
        self.assert_public(final)

    def test_explicit_backup_choice_is_preserved_and_delivery_evidence_cannot_change(self):
        service = self.make()
        final = self.run_apply(service, backup=False)
        self.assertEqual(final['state'], 'completed', final)
        self.assertFalse(final['result']['backup'])
        self.assertFalse(self.engine.runs[0][-1])
        original_file = self.exports.file

        def changed_file(*arguments):
            path, evidence = original_file(*arguments)
            return path, evidence | {'size': evidence['size'] + 1}

        self.exports.file = changed_file
        final = self.run_apply(service, OTHER_OPERATION)
        self.assertEqual(final['state'], 'failed', final)
        self.assertEqual(final['error']['code'], 'output_mismatch')
        self.assertEqual(len(self.engine.runs), 1)
        self.assertEqual(self.installation.active_leases, 0)

    def test_export_wait_uses_notification_and_releases_lease_after_completion(self):
        self.exports.receipt['state'] = 'preparing'
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        worker = Thread(target=self.executor.run, daemon=True)
        worker.start()
        try:
            self.assertTrue(self.changed.waiting.wait(5), 'worker did not wait on durable export notifications')
            self.assertEqual(self.engine.runs, [])
            with self.changed:
                self.exports.receipt['state'] = 'ready'
                self.exports.receipt['revision'] += 1
                self.changed.notify_all()
            worker.join(5)
            self.assertFalse(worker.is_alive(), 'ready notification did not wake the worker')
            final = service.status(1, PROJECT, OPERATION)
            self.assertEqual(final['state'], 'completed', final)
            self.assertLessEqual(self.exports.status_calls, 4)
            self.assertLessEqual(self.changed.wait_count, 2)
            self.assertEqual(self.installation.active_leases, 0)
        finally:
            self.runtime.closing.set()
            with self.changed:
                self.changed.notify_all()
            worker.join(5)

    def test_queued_operation_after_restart_is_not_automatically_replayed(self):
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        self.assertTrue(service.pending(1, PROJECT))
        service.stop()
        next_executor = ManualExecutor()
        restarted = self.make(next_executor)
        receipt = restarted.status(1, PROJECT, OPERATION)
        self.assertEqual(receipt['state'], 'failed', receipt)
        self.assertEqual(next_executor.jobs, [])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.exports.prepared, [])
        self.assertEqual(restarted.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION), receipt)
        self.assertEqual(next_executor.jobs, [])

    def test_a_delayed_executor_callback_cannot_start_writes_after_stop(self):
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        service.stop()
        self.executor.run()
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.exports.prepared, [])
        self.assertEqual(self.installation.active_leases, 0)

    def test_stop_wakes_an_export_waiter_without_starting_installed_writes(self):
        self.exports.receipt['state'] = 'preparing'
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        worker = Thread(target=self.executor.run, daemon=True)
        worker.start()
        self.assertTrue(self.changed.waiting.wait(5))
        service.stop()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.active_leases, 0)

    def test_revoked_access_during_export_prevents_installed_writes(self):
        self.exports.receipt['state'] = 'preparing'
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        worker = Thread(target=self.executor.run, daemon=True)
        worker.start()
        self.assertTrue(self.changed.waiting.wait(5))
        self.allowed.remove((1, PROJECT))
        with self.changed:
            self.changed.notify_all()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.active_leases, 0)

    def test_explicit_recovery_uses_same_bound_folder_without_creating_an_export(self):
        self.engine.pending = True
        service = self.make()
        receipt = service.begin(1, PROJECT, OPERATION, recover=True, location_revision=LOCATION_REVISION)
        self.assertEqual(receipt['kind'], 'recover')
        self.executor.run()
        final = service.status(1, PROJECT, OPERATION)
        self.assertEqual(final['state'], 'completed', final)
        self.assertEqual(final['result']['status'], 'recovered')
        self.assertEqual(len(self.engine.recoveries), 1)
        self.assertEqual(self.engine.recoveries[0][0], self.installation.root)
        self.assertEqual(self.exports.prepared, [])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.active_leases, 0)

    def test_engine_failures_are_public_codes_and_cannot_leak_exception_paths(self):
        self.engine.error = OSError(str(self.root / 'private-worker-error'))
        service = self.make()
        final = self.run_apply(service)
        self.assertIn(final['state'], ('failed', 'recovery_required'), final)
        self.assertIsNotNone(final['error'])
        self.assertEqual(self.installation.active_leases, 0)
        self.assert_public(final)

    def test_lost_completion_receipt_does_not_report_a_verified_commit_as_failed_or_repeat_it(self):
        service = self.make()
        complete = service._complete

        def interrupted_ack(*arguments, **values):
            raise sqlite3.OperationalError('Synthetic failure publishing completion')

        service._complete = interrupted_ack
        final = self.run_apply(service)
        service._complete = complete
        self.assertIn(final['state'], ('completed', 'recovery_required'), final)
        self.assertEqual(len(self.engine.runs), 1)
        self.assertEqual(service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION), final)
        self.assertEqual(self.executor.jobs, [])
        self.assertEqual(self.installation.active_leases, 0)

    def test_known_recovery_failure_survives_restart_and_blocks_a_new_apply(self):
        self.engine.error = GameApplicationError('recovery_required')
        service = self.make()
        final = self.run_apply(service)
        self.assertEqual(final['state'], 'recovery_required', final)
        self.assertTrue(service.pending(1, PROJECT))
        service.stop()
        restarted = self.make(ManualExecutor())
        self.assertTrue(restarted.pending(1, PROJECT))
        self.assertEqual(restarted.status(1, PROJECT, OPERATION)['state'], 'recovery_required')
        with self.assertRaises(PUBLIC_ERRORS):
            restarted.begin(1, PROJECT, OTHER_OPERATION, location_revision=LOCATION_REVISION)
        self.assertEqual(len(self.engine.runs), 1)

    def test_pending_covers_another_project_or_account_using_the_same_or_nested_installation(self):
        self.engine.error = GameApplicationError('recovery_required')
        service = self.make()
        self.assertEqual(self.run_apply(service)['state'], 'recovery_required')
        self.assertTrue(service.pending(1, OTHER_PROJECT))
        self.assertTrue(service.pending(2, PROJECT))
        child = self.installation.root / 'nested-game'
        child.mkdir()
        self.installation.root = child
        self.assertTrue(service.pending(1, OTHER_PROJECT))
        unrelated = self.root / 'unrelated-installation'
        unrelated.mkdir()
        self.installation.root = unrelated
        self.assertFalse(service.pending(1, OTHER_PROJECT))

    def test_recovery_cannot_silently_retarget_a_different_selected_directory(self):
        self.engine.error = GameApplicationError('recovery_required')
        service = self.make()
        self.assertEqual(self.run_apply(service)['state'], 'recovery_required')
        replacement = self.root / 'another-installation'
        replacement.mkdir()
        self.installation.root = replacement
        self.engine.error = None
        try:
            service.begin(1, PROJECT, OTHER_OPERATION, recover=True, location_revision=LOCATION_REVISION)
        except PUBLIC_ERRORS:
            pass
        else:
            self.executor.run()
            self.assertIn(service.status(1, PROJECT, OTHER_OPERATION)['state'], ('failed', 'recovery_required'))
        self.assertEqual(self.engine.recoveries, [])
        self.assertTrue(service.pending(1, PROJECT))

    def test_events_publish_receipts_and_do_not_schedule_or_repeat_work(self):
        service = self.make()
        receipt = service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        events = service.events(1, PROJECT, OPERATION)
        self.addCleanup(events.close)
        first = next(events)
        self.assertEqual(first, receipt)
        self.assertEqual(len(self.executor.jobs), 1)
        self.executor.run()
        final = next(events)
        self.assertEqual(final['state'], 'completed', final)
        self.assertGreater(final['revision'], first['revision'])
        self.assert_public(final)
        self.assertEqual(self.executor.jobs, [])
        self.assertEqual(len(self.engine.runs), 1)

    def test_queued_cancellation_is_durable_idempotent_and_never_exports_writes_or_launches(self):
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True)
        requested = service.cancel(1, PROJECT, OPERATION)
        self.assertTrue(requested['cancellation_requested'])
        self.assertEqual(service.cancel(1, PROJECT, OPERATION), requested)
        self.executor.run()
        final = service.status(1, PROJECT, OPERATION)
        self.assertEqual(final['state'], 'cancelled', final)
        self.assertEqual(final['progress'], {'phase': 'cancelled'})
        self.assertIsNone(final['result'])
        self.assertIsNone(final['error'])
        self.assertIsNone(final['launch'])
        self.assertFalse(service.pending(1, PROJECT))
        self.assertEqual(service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True), final)
        self.assertEqual(service.cancel(1, PROJECT, OPERATION), final)
        self.assertEqual(self.exports.prepared, [])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])

    def test_export_cancellation_wakes_immediately_and_waits_for_the_child_terminal_ack(self):
        service = self.make()
        self.exports.receipt['state'] = 'preparing'
        child_cancelling = Event()
        def cancel_child(actor, project, operation):
            self.authorize(actor, project)
            self.exports.cancelled.append(operation)
            if self.exports.receipt['state'] == 'preparing':
                self.exports.receipt.update(state='cancelling', revision=2)
            child_cancelling.set()
            return deepcopy(self.exports.receipt)
        self.exports.cancel = cancel_child
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True)
        worker = Thread(target=self.executor.run, daemon=True)
        worker.start()
        self.assertTrue(self.changed.waiting.wait(5))
        service.cancel(1, PROJECT, OPERATION)
        self.assertTrue(child_cancelling.wait(2), 'request must wake the export observer, not wait for its heartbeat')
        self.assertEqual(service.status(1, PROJECT, OPERATION)['state'], 'running')
        self.assertTrue(worker.is_alive(), 'parent cannot finish while the export worker is cancelling')
        with self.changed:
            self.exports.receipt.update(state='cancelled', revision=3)
            self.changed.notify_all()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(service.status(1, PROJECT, OPERATION)['state'], 'cancelled')
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])
        self.assertEqual(self.installation.active_leases, 0)

    def test_engine_cancel_is_checked_before_commit_and_failed_rollback_needs_recovery(self):
        service = self.make()
        self.engine.after_run = lambda: service.cancel(1, PROJECT, OPERATION)
        cancelled = self.run_apply(service, launch_game=True)
        self.assertEqual(cancelled['state'], 'cancelled', cancelled)
        self.assertTrue(cancelled['cancellation_requested'])
        self.assertEqual(self.installation.launches, [])
        def rollback_failure():
            service.cancel(1, PROJECT, OTHER_OPERATION)
            raise GameApplicationError('recovery_required')
        self.engine.after_run = rollback_failure
        failed = self.run_apply(service, OTHER_OPERATION)
        self.assertEqual(failed['state'], 'recovery_required', failed)
        self.assertTrue(failed['cancellation_requested'])

    def test_durable_commit_cutoff_rejects_late_cancel_without_preventing_requested_launch(self):
        service = self.make()
        observed = []
        def at_cutoff():
            service._checkpoint(1, PROJECT, OPERATION, 'committing')
            observed.append(service.cancel(1, PROJECT, OPERATION))
        self.engine.after_run = at_cutoff
        final = self.run_apply(service, launch_game=True)
        self.assertEqual(observed[0]['progress']['phase'], 'committing')
        self.assertFalse(observed[0]['cancellation_requested'])
        self.assertEqual(final['state'], 'completed', final)
        self.assertFalse(final['cancellation_requested'])
        self.assertEqual(final['launch']['state'], 'launched')
        self.assertEqual(service.cancel(1, PROJECT, OPERATION), final)
        self.assertEqual(len(self.installation.launches), 1)

    def test_cancellation_cannot_access_another_owner_or_project_or_cancel_recovery(self):
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, recover=True)
        for actor, project in ((2, PROJECT), (1, OTHER_PROJECT), (99, PROJECT)):
            with self.subTest(actor=actor, project=project), self.assertRaises(PUBLIC_ERRORS):
                service.cancel(actor, project, OPERATION)
        with self.assertRaises(GameAssetError) as caught:
            service.cancel(1, PROJECT, OPERATION)
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertFalse(service.status(1, PROJECT, OPERATION)['cancellation_requested'])

    def test_restart_keeps_queued_cancel_terminal_and_requires_recovery_for_a_pinned_interruption(self):
        service = self.make()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        service.cancel(1, PROJECT, OPERATION)
        service.stop()
        restarted = self.make(ManualExecutor())
        self.assertEqual(restarted.status(1, PROJECT, OPERATION)['state'], 'cancelled')
        restarted.begin(1, PROJECT, OTHER_OPERATION, location_revision=LOCATION_REVISION)
        restarted._update(1, PROJECT, OTHER_OPERATION, state='running', root=str(self.installation.root))
        restarted.cancel(1, PROJECT, OTHER_OPERATION)
        restarted.stop()
        again = self.make(ManualExecutor())
        receipt = again.status(1, PROJECT, OTHER_OPERATION)
        self.assertEqual(receipt['state'], 'recovery_required')
        self.assertTrue(receipt['cancellation_requested'])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])

    def test_graphics_choice_is_strict_immutable_and_forwarded_to_the_export(self):
        service = self.make()
        for invalid in (None, 0, 1, 'true', [], {}):
            with self.subTest(invalid=invalid), self.assertRaises(PUBLIC_ERRORS):
                service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, include_images=invalid)
        first = service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, include_images=False)
        self.assertIs(first['include_images'], False)
        self.assertEqual(service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, include_images=False), first)
        with self.assertRaises(GameAssetError) as caught:
            service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, include_images=True)
        self.assertEqual(caught.exception.code, 'conflict')
        self.executor.run()
        final = service.status(1, PROJECT, OPERATION)
        self.assertEqual(final['state'], 'completed', final)
        self.assertIs(final['include_images'], False)
        self.assertEqual(self.exports.image_choices, [False])
        self.assertEqual(len(self.engine.runs), 1)
        self.assertEqual(service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, include_images=False), final)
        self.assertEqual(self.executor.jobs, [])

    def test_export_graphics_scope_must_exactly_match_the_frozen_application_intent(self):
        for index, selection in enumerate(({}, {'include_images': True}, {'include_images': 0}, {'include_images': None})):
            with self.subTest(selection=selection):
                self.exports.after_prepare = lambda: self.exports.receipt.update(selection=selection)
                service = self.make()
                final = self.run_apply(service, f'{index + 1:032x}', include_images=False, launch_game=True)
                self.assertEqual(final['state'], 'failed', final)
                self.assertEqual(final['error']['code'], 'binding_changed')
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])
        self.assertEqual(self.exports.files, [])

    def test_recovery_retains_interrupted_graphics_choice_but_never_exports_again(self):
        service = self.make()
        self.engine.error = GameApplicationError('recovery_required')
        failed = self.run_apply(service, include_images=False)
        self.assertEqual(failed['state'], 'recovery_required')
        self.assertIs(failed['include_images'], False)
        self.engine.error = None
        recovery = service.begin(1, PROJECT, OTHER_OPERATION, recover=True, location_revision=LOCATION_REVISION)
        self.assertIs(recovery['include_images'], False)
        self.executor.run()
        final = service.status(1, PROJECT, OTHER_OPERATION)
        self.assertEqual(final['state'], 'completed', final)
        self.assertIs(final['include_images'], False)
        self.assertEqual(self.exports.image_choices, [False])
        self.assertEqual(len(self.engine.recoveries), 1)
        self.assertEqual(service.begin(1, PROJECT, OTHER_OPERATION, recover=True, location_revision=LOCATION_REVISION), final)
        self.assertEqual(self.installation.launches, [])

    def test_historical_application_without_graphics_choice_migrates_to_original_behavior(self):
        service = self.make()
        final = self.run_apply(service)
        with service._db() as connection:
            row = connection.execute('SELECT record FROM operations WHERE operation_id=?', (OPERATION,)).fetchone()
            record = json.loads(row['record'])
            record.pop('include_images')
            connection.execute('UPDATE operations SET record=? WHERE operation_id=?', (json.dumps(record), OPERATION))
        service.stop()
        restarted = self.make()
        self.assertEqual(restarted.status(1, PROJECT, OPERATION), final)
        self.assertIs(final['include_images'], True)
        self.assertEqual(len(self.exports.prepared), 1)
        self.assertEqual(len(self.engine.runs), 1)

    def test_launch_choice_is_a_strict_boolean_and_part_of_the_operation_intent(self):
        service = self.make()
        for invalid in (None, 0, 1, 'true', [], {}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(PUBLIC_ERRORS):
                    service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=invalid)
        self.assertEqual(self.executor.jobs, [])
        with self.assertRaises(PUBLIC_ERRORS):
            service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, recover=True, launch_game=True)
        first = service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True)
        self.assertTrue(first['launch_game'])
        self.assertIsNone(first['launch'])
        self.assertEqual(service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True), first)
        with self.assertRaises(PUBLIC_ERRORS):
            service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=False)
        self.assertEqual(len(self.executor.jobs), 1)

    def test_successful_apply_is_durable_before_private_launch_after_releasing_the_lease(self):
        service = self.make()
        observed = []
        def inspect_handoff():
            durable = service.status(1, PROJECT, OPERATION)
            self.assertEqual(durable['state'], 'launching')
            self.assertEqual(durable['progress']['phase'], 'launching')
            self.assertEqual(durable['result']['status'], 'completed')
            self.assertEqual(durable['result']['changed'], 1)
            self.assertIsNone(durable['error'])
            self.assertEqual(len(self.engine.runs), 1)
            self.assertEqual(self.installation.active_leases, 0)
            observed.append(durable)
        self.installation.after_launch = inspect_handoff
        final = self.run_apply(service, launch_game=True)
        child = launch_id(OPERATION)
        self.assertEqual(self.installation.launches, [(1, PROJECT, child, LOCATION_REVISION, OPERATION)])
        self.assertEqual(len(observed), 1)
        self.assertEqual(final['state'], 'completed')
        self.assertTrue(final['launch_game'])
        self.assertEqual(final['launch'], {'operation_id': child, 'state': 'launched', 'error': None})
        self.assertIsNone(final['error'])
        self.assert_public(final)

    def test_child_failed_or_uncertain_does_not_turn_applied_files_into_an_application_failure(self):
        service = self.make()
        for operation, state in ((OPERATION, 'failed'), (OTHER_OPERATION, 'uncertain')):
            with self.subTest(state=state):
                self.installation.launch_state = state
                self.installation.launch_error = {'code': 'source_changed' if state == 'failed' else 'uncertain',
                                                  'message': 'The selected executable could not be confirmed.'}
                final = self.run_apply(service, operation, launch_game=True)
                self.assertEqual(final['state'], 'completed', final)
                self.assertEqual(final['result']['status'], 'completed')
                self.assertEqual(final['result']['changed'], 1)
                self.assertIsNone(final['error'])
                self.assertEqual(final['launch']['operation_id'], launch_id(operation))
                self.assertEqual(final['launch']['state'], state)
                self.assertIsNotNone(final['launch']['error'])
                self.assert_public(final)

    def test_opt_out_failed_apply_recovery_and_reads_never_launch_a_game(self):
        service = self.make()
        final = self.run_apply(service)
        self.assertFalse(final['launch_game'])
        self.assertIsNone(final['launch'])
        service.status(1, PROJECT, OPERATION)
        service.latest(1, PROJECT)
        list(service.events(1, PROJECT, OPERATION))
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION)
        self.engine.error = GameApplicationError('output_mismatch')
        self.assertEqual(self.run_apply(service, OTHER_OPERATION, launch_game=True)['state'], 'failed')
        self.engine.error = None
        recovered = self.run_apply(service, 'f' * 32, recover=True)
        self.assertEqual(recovered['state'], 'completed')
        self.assertFalse(recovered['launch_game'])
        self.assertIsNone(recovered['launch'])
        self.assertEqual(self.installation.launches, [])

    def test_lost_launch_ack_is_uncertain_and_never_replayed_by_reads_or_repeated_apply(self):
        service = self.make()
        self.installation.launch_exception = OSError('Synthetic acknowledgement lost after native launch intent')
        final = self.run_apply(service, launch_game=True)
        self.assertEqual(final['state'], 'completed', final)
        self.assertEqual(final['result']['status'], 'completed')
        self.assertEqual(final['launch']['state'], 'uncertain')
        self.assertIsNone(final['error'])
        self.assertEqual(service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True), final)
        self.assertEqual(service.latest(1, PROJECT), final)
        self.assertEqual(list(service.events(1, PROJECT, OPERATION)), [final])
        self.assertEqual(len(self.installation.launches), 1)
        self.assertEqual(len(self.engine.runs), 1)
        self.assertEqual(self.executor.jobs, [])

    def test_restart_of_a_committed_launching_intent_preserves_result_without_launch_replay(self):
        service = self.make()
        self.installation.launch_exception = SimulatedPowerLoss()
        service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True)
        with self.assertRaises(SimulatedPowerLoss):
            self.executor.run()
        service.stop()
        self.installation.launch_exception = None
        restarted_executor = ManualExecutor()
        restarted = self.make(restarted_executor)
        final = restarted.status(1, PROJECT, OPERATION)
        self.assertEqual(final['state'], 'completed', final)
        self.assertEqual(final['result']['status'], 'completed')
        self.assertEqual(final['result']['changed'], 1)
        self.assertTrue(final['launch_game'])
        self.assertEqual(final['launch']['operation_id'], launch_id(OPERATION))
        self.assertEqual(final['launch']['state'], 'uncertain')
        self.assertIsNone(final['error'])
        self.assertEqual(restarted.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True), final)
        self.assertEqual(restarted_executor.jobs, [])
        self.assertEqual(len(self.installation.launches), 1)
        self.assertEqual(len(self.engine.runs), 1)

    def test_launch_without_a_selected_executable_is_rejected_before_export_or_writes(self):
        service = self.make()
        self.installation.executable = None
        with self.assertRaises(PUBLIC_ERRORS) as raised:
            service.begin(1, PROJECT, OPERATION, location_revision=LOCATION_REVISION, launch_game=True)
        self.assertEqual(raised.exception.code, 'executable_required')
        self.assertEqual(self.exports.prepared, [])
        self.assertEqual(self.engine.runs, [])
        self.assertEqual(self.installation.launches, [])
        self.assertEqual(self.executor.jobs, [])
        final = self.run_apply(service, launch_game=False)
        self.assertEqual(final['state'], 'completed')
        self.assertFalse(final['launch_game'])
        self.assertIsNone(final['launch'])

    def test_completed_launch_replay_does_not_require_a_new_executable_or_new_admission(self):
        service = self.make()
        final = self.run_apply(service, launch_game=True)
        self.installation.executable = None
        self.assertEqual(service.begin(1, PROJECT, OPERATION,
            location_revision=LOCATION_REVISION, launch_game=True), final)
        self.assertEqual(len(self.installation.launches), 1)
        self.assertEqual(len(self.engine.runs), 1)
        self.assertEqual(self.executor.jobs, [])


if __name__ == '__main__':
    unittest.main()

