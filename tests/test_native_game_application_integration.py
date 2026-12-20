"""Actual NTFS engine, launcher ledger and coordinator; only synthetic game bytes.

Native pickers are injected ports and the process port is never invoked. This
tests the complete remembered-installation boundary without starting a game.
"""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Condition, Event
from types import SimpleNamespace
import unittest

from scriptneko.adapters.local_game_launcher import GameLaunchError, LocalGameLauncher
from scriptneko.adapters.native_game_application import NativeGameApplications
from scriptneko.game_application.native import NativeGameApplication
from scriptneko.services.projects import ProjectError


PROJECT = '1' * 32
OTHER_PROJECT = '2' * 32
SOURCE = '3' * 32
SELECT = '4' * 32
FIRST = '5' * 32
NOOP = '6' * 32
REVISED = '7' * 32
FOLDER = '8' * 32


def _digest(content):
    return {'size': len(content), 'sha256': sha256(content).hexdigest()}


def _synthetic_pe():
    value = bytearray(512)
    value[:2] = b'MZ'
    struct.pack_into('<I', value, 60, 64)
    value[64:68] = b'PE\0\0'
    struct.pack_into('<HH', value, 68, 0x14C, 1)
    struct.pack_into('<HH', value, 84, 224, 0x102)
    struct.pack_into('<H', value, 88, 0x10B)
    struct.pack_into('<H', value, 156, 2)
    return bytes(value)


class _ManualExecutor:
    def __init__(self):
        self.jobs = []

    def submit(self, function, *arguments):
        self.jobs.append((function, arguments))

    def run(self):
        function, arguments = self.jobs.pop(0)
        function(*arguments)


class _ImmediateExecutor:
    """Runs an injected native worker synchronously; never starts a real process."""
    def submit(self, function, *arguments):
        function(*arguments)


class _Picker:
    def __init__(self, selected):
        self.selected, self.initial_directories = selected, []

    def capture_context(self):
        return None

    def __call__(self, *, initial_directory=None, context):
        self.initial_directories.append(initial_directory)
        return self.selected


class _AttestedExports:
    """Frozen, real files with independent receipts, not a fake filesystem engine."""
    def __init__(self, fixture):
        self.fixture, self.prepared, self.snapshots = fixture, [], {}
        self.target = {name: b'translated ' + value for name, value in fixture.original.items()}
        self.after_prepare = None

    def application_plan(self, actor, project):
        self.fixture.authorize(actor, project)
        return deepcopy(self.fixture.plan)

    def prepare(self, actor, project, operation, *, include_images):
        self.fixture.authorize(actor, project)
        if operation not in self.snapshots:
            directory = self.fixture.root / 'attested-exports' / operation
            directory.mkdir(parents=True)
            outputs, paths = [], {}
            for index, (name, content) in enumerate(self.target.items()):
                path = directory / str(index)
                path.write_bytes(content)
                outputs.append({'name': name, **_digest(content)})
                paths[name] = path
            receipt = {'import_id': operation, 'kind': 'export', 'project': {'id': project},
                       'source_import_id': SOURCE, 'state': 'ready', 'revision': 1, 'outputs': outputs,
                       'selection': {'include_images': include_images}}
            self.snapshots[operation] = (receipt, paths)
            self.prepared.append(operation)
        if self.snapshots[operation][0]['selection']['include_images'] is not include_images:
            raise AssertionError('Synthetic operation reused with another image selection')
        if self.after_prepare:
            self.after_prepare()
        return deepcopy(self.snapshots[operation][0])

    def file(self, actor, project, operation, name):
        self.fixture.authorize(actor, project)
        receipt, paths = self.snapshots[operation]
        evidence = next(item for item in receipt['outputs'] if item['name'] == name)
        if _digest(paths[name].read_bytes()) != {key: evidence[key] for key in ('size', 'sha256')}:
            raise AssertionError('Synthetic delivery changed after attestation')
        return paths[name], deepcopy(evidence)


@unittest.skipUnless(os.name == 'nt', 'Real Windows file-sharing and NTFS replacement semantics')
class NativeGameApplicationIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.installation = self.root / 'installation'
        self.installation.mkdir()
        self.original = {'scene.int': b'original scenario', 'data/image.int': b'original image'}
        for name, content in self.original.items():
            path = self.installation / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
        self.executable = self.installation / 'bin' / 'x64' / 'Game.exe'
        self.executable.parent.mkdir(parents=True)
        self.executable.write_bytes(_synthetic_pe())
        self.plan = {'schema_version': 1, 'project_id': PROJECT, 'source_import_id': SOURCE,
                     'fingerprint': 'a' * 64,
                     'files': [{'name': name, 'path': name, **_digest(content)}
                               for name, content in self.original.items()]}
        self.exe_picker, self.folder_picker = _Picker(self.executable), _Picker(self.installation)
        self.executions = []
        self.exports = _AttestedExports(self)
        self.runtime = SimpleNamespace(closing=Event(), game_asset_exports=self.exports,
            game_asset_projects=SimpleNamespace(authorize=self.authorize, changed=Condition()))
        self.start_services()

    def authorize(self, actor, project):
        if actor != 1 or project not in {PROJECT, OTHER_PROJECT}:
            raise ProjectError('forbidden', 'Synthetic project access denied')

    def start_services(self):
        self.launch_executor, self.apply_executor = _ManualExecutor(), _ManualExecutor()
        self.launcher = LocalGameLauncher(self.root / 'private-launcher', authorize=self.authorize,
            picker=self.exe_picker, folder_picker=self.folder_picker, launcher=self.executions.append,
            initial_directory=lambda actor, project: self.installation,
            application_busy=lambda actor, project, **options: self.runtime.game_applications.pending(actor, project, **options),
            executor=self.launch_executor, supported=True)
        self.runtime.game_launcher = self.launcher
        self.applications = NativeGameApplications(self.root / 'private-application', self.runtime,
            engine=NativeGameApplication(), executor=self.apply_executor)
        self.runtime.game_applications = self.applications
        self.addCleanup(self.launcher.stop)
        self.addCleanup(self.applications.stop)

    def select_executable(self):
        self.assertEqual(self.launcher.select(1, PROJECT, SELECT)['state'], 'selecting')
        self.launch_executor.run()
        self.assertEqual(self.launcher.status(1, PROJECT, SELECT)['state'], 'selected')

    def apply(self, operation, *, launch_game=False):
        revision = self.launcher.location(1, PROJECT)['revision']
        self.assertEqual(self.applications.begin(1, PROJECT, operation,
            location_revision=revision, launch_game=launch_game)['state'], 'preparing')
        self.apply_executor.run()
        receipt = self.applications.status(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'completed', receipt)
        self.assertNotIn(str(self.root), json.dumps(receipt))
        self.assertEqual(self.launcher.location(1, PROJECT)['revision'], revision)
        return receipt

    def read_installed(self):
        return {name: (self.installation / name).read_bytes() for name in self.original}

    def operation(self, identity):
        return self.installation / '.scriptneko' / 'operations' / identity

    def test_executable_first_reuses_installation_for_apply_repeat_revision_and_restart(self):
        self.select_executable()
        self.assertEqual(self.exe_picker.initial_directories, [self.installation])
        before_location = self.launcher.location(1, PROJECT)
        self.assertEqual(before_location['directory'], {'name': 'installation'})
        self.assertEqual(before_location['executable'], {'filename': 'Game.exe'})
        self.assertEqual(self.launcher.get_directory(1, PROJECT), self.installation)
        first = self.apply(FIRST)
        self.assertEqual(first['result']['changed'], 2)
        self.assertEqual(self.read_installed(), self.exports.target)
        self.assertEqual((self.operation(FIRST) / 'originals' / '0.bin').read_bytes(), self.original['scene.int'])
        self.assertFalse((self.installation / '.scriptneko' / 'application.json').exists())
        noop = self.apply(NOOP)
        self.assertEqual(noop['result']['changed'], 0)
        self.assertFalse(self.operation(NOOP).exists())
        first_translation = deepcopy(self.exports.target)
        self.exports.target = {name: value + b' revised' for name, value in self.exports.target.items()}
        self.assertEqual(self.apply(REVISED)['result']['changed'], 2)
        self.assertEqual(self.read_installed(), self.exports.target)
        self.assertEqual((self.operation(FIRST) / 'originals' / '0.bin').read_bytes(), self.original['scene.int'])
        self.assertEqual((self.operation(REVISED) / 'originals' / '0.bin').read_bytes(), first_translation['scene.int'])
        state = json.loads((self.installation / '.scriptneko' / ('state-' + PROJECT + '.json')).read_text())
        self.assertEqual(state['schema_version'], 1)
        self.assertEqual(state['files'][0]['applied'], _digest(self.exports.target['scene.int']))
        self.launcher.stop()
        self.applications.stop()
        self.start_services()
        self.assertEqual(self.launcher.location(1, PROJECT), before_location)
        self.assertEqual(self.launcher.get_directory(1, PROJECT), self.installation)
        self.assertEqual(self.applications.latest(1, PROJECT)['state'], 'completed')
        self.assertEqual(self.launch_executor.jobs, [])
        self.assertEqual(self.apply_executor.jobs, [])
        self.assertEqual(self.folder_picker.initial_directories, [])
        self.assertEqual(self.executions, [])

    def test_cancel_during_real_installed_replacement_restores_bytes_and_never_launches(self):
        self.select_executable()
        observed = []
        def fault(event, details):
            if event == 'after_replace' and details['path'] == 'scene.int' and not observed:
                observed.append(self.applications.cancel(1, PROJECT, FIRST))
        self.applications.engine = NativeGameApplication(fault=fault)
        self.applications.begin(1, PROJECT, FIRST, location_revision=self.launcher.location(1, PROJECT)['revision'], launch_game=True)
        self.apply_executor.run()
        final = self.applications.status(1, PROJECT, FIRST)
        self.assertEqual(final['state'], 'cancelled', final)
        self.assertTrue(final['cancellation_requested'])
        self.assertIsNone(final['result'])
        self.assertIsNone(final['launch'])
        self.assertEqual(self.read_installed(), self.original)
        self.assertFalse((self.installation / '.scriptneko/application.json').exists())
        self.assertFalse(self.applications.pending(1, PROJECT))
        self.assertEqual(self.launch_executor.jobs, [])
        self.assertEqual(self.executions, [])

    def test_folder_first_applies_then_executable_picker_uses_same_root(self):
        self.launcher.select_directory(1, PROJECT, FOLDER)
        self.launch_executor.run()
        self.assertEqual(self.launcher.status(1, PROJECT, FOLDER)['state'], 'selected')
        self.assertIsNone(self.launcher.location(1, PROJECT)['executable'])
        self.assertEqual(self.apply(FIRST)['result']['changed'], 2)
        self.select_executable()
        self.assertEqual(self.exe_picker.initial_directories, [self.installation])
        self.assertEqual(self.launcher.get_directory(1, PROJECT), self.installation)
        self.assertEqual(self.launcher.location(1, PROJECT)['executable'], {'filename': 'Game.exe'})
        self.assertEqual(self.folder_picker.initial_directories, [self.installation])
        self.assertEqual(self.executions, [])

    def test_real_folder_lease_prevents_launch_and_rebinding_during_preparation(self):
        self.select_executable()
        rejected = []
        def assert_exclusive_lease():
            revision = self.launcher.location(1, PROJECT)['revision']
            commands = [
                lambda: self.launcher.select_directory(1, PROJECT, '9' * 32),
                lambda: self.launcher.launch(1, PROJECT, 'a' * 32, expected_revision=revision),
                lambda: self.launcher.clear_directory(1, PROJECT),
                lambda: self.launcher.select_directory(1, OTHER_PROJECT, 'b' * 32),
            ]
            for command in commands:
                with self.assertRaises(GameLaunchError) as raised:
                    command()
                self.assertEqual(raised.exception.code, 'conflict')
                rejected.append(True)
        self.exports.after_prepare = assert_exclusive_lease
        self.assertEqual(self.apply(FIRST)['result']['changed'], 2)
        self.assertEqual(len(rejected), 4)
        self.assertEqual(self.launch_executor.jobs, [])
        self.assertEqual(self.executions, [])

    def test_parent_installation_recovery_blocks_a_nested_projects_export_and_writes(self):
        # Bind both installations before the interruption: changing a selection
        # afterward is already blocked and would not exercise the apply boundary.
        self.launcher._initial_directory = lambda actor, project: (
            self.installation / 'data' if project == OTHER_PROJECT else self.installation)
        first_revision = self.launcher.location(1, PROJECT)['revision']
        nested_revision = self.launcher.location(1, OTHER_PROJECT)['revision']
        replaced = False
        def fault(event, details):
            nonlocal replaced
            if details['path'] == 'scene.int':
                if event == 'after_replace' and not replaced:
                    replaced = True
                    raise OSError('Synthetic storage loss starts rollback')
                if event == 'before_replace' and replaced:
                    raise OSError('Synthetic rollback storage is still unavailable')
        self.applications.engine = NativeGameApplication(fault=fault)
        self.applications.begin(1, PROJECT, FIRST, location_revision=first_revision)
        self.apply_executor.run()
        interrupted = self.applications.status(1, PROJECT, FIRST)
        self.assertEqual(interrupted['state'], 'recovery_required', interrupted)
        self.assertTrue((self.installation / '.scriptneko' / 'application.json').exists())
        self.assertEqual((self.installation / 'data' / 'image.int').read_bytes(), self.original['data/image.int'])
        self.applications.engine = NativeGameApplication()
        parent_plan = self.exports.application_plan
        nested_plan = {'schema_version': 1, 'project_id': OTHER_PROJECT, 'source_import_id': SOURCE,
                       'fingerprint': 'b' * 64,
                       'files': [{'name': 'image.int', 'path': 'image.int', **_digest(self.original['data/image.int'])}]}
        self.exports.application_plan = lambda actor, project: (
            deepcopy(nested_plan) if project == OTHER_PROJECT else parent_plan(actor, project))
        self.exports.target = {'image.int': b'Independent nested project translation'}
        exports_before = list(self.exports.prepared)
        self.applications.begin(1, OTHER_PROJECT, REVISED, location_revision=nested_revision)
        self.apply_executor.run()
        rejected = self.applications.status(1, OTHER_PROJECT, REVISED)
        self.assertEqual(rejected['state'], 'failed', rejected)
        self.assertEqual(rejected['error']['code'], 'busy')
        self.assertEqual(self.exports.prepared, exports_before, 'Overlapping recovery must block export preparation')
        self.assertEqual((self.installation / 'data' / 'image.int').read_bytes(), self.original['data/image.int'])
        self.assertFalse((self.installation / 'data' / '.scriptneko').exists())
        self.assertTrue((self.installation / '.scriptneko' / 'application.json').exists())
        self.assertEqual(self.executions, [])

    def test_apply_and_run_handoff_uses_only_the_committed_game_after_releasing_the_real_lease(self):
        self.select_executable()
        self.launcher._executor = _ImmediateExecutor()
        observed = []
        def fake_process(path):
            # This is the injected process port. These assertions execute at the
            # exact boundary where production would enter CreateProcess.
            self.assertEqual(path, self.executable)
            self.assertEqual(self.launcher._leases, {})
            self.assertEqual(self.read_installed(), self.exports.target)
            durable = self.applications.latest(1, PROJECT)
            self.assertEqual(durable['state'], 'launching')
            self.assertEqual(durable['result']['status'], 'completed')
            self.assertFalse((self.installation / '.scriptneko' / 'application.json').exists())
            observed.append(durable)
            self.executions.append(path)
        self.launcher._launcher = fake_process
        final = self.apply(FIRST, launch_game=True)
        child = sha256(('application-launch:' + FIRST).encode()).hexdigest()[:32]
        self.assertEqual(final['launch_game'], True)
        self.assertEqual(final['launch'], {'operation_id': child, 'state': 'launched', 'error': None})
        self.assertIsNone(final['error'])
        self.assertEqual(len(observed), 1)
        self.assertEqual(self.executions, [self.executable])
        revision = self.launcher.location(1, PROJECT)['revision']
        self.assertEqual(self.applications.begin(1, PROJECT, FIRST, location_revision=revision, launch_game=True), final)
        self.assertEqual(self.apply_executor.jobs, [])
        self.assertEqual(self.executions, [self.executable])
        # An explicit later Apply + Run still runs the selected game when the
        # archive output is unchanged; no redundant backup is created.
        noop = self.apply(NOOP, launch_game=True)
        self.assertEqual(noop['result']['changed'], 0)
        self.assertEqual(noop['launch']['state'], 'launched')
        self.assertFalse(self.operation(NOOP).exists())
        self.assertEqual(self.executions, [self.executable, self.executable])

    def test_changed_executable_prevents_child_launch_but_keeps_successful_translation(self):
        self.select_executable()
        self.launcher._executor = _ImmediateExecutor()
        data = bytearray(self.executable.read_bytes())
        data[-1] = 1
        self.executable.write_bytes(data)
        final = self.apply(FIRST, launch_game=True)
        self.assertEqual(self.read_installed(), self.exports.target)
        self.assertEqual(final['result']['status'], 'completed')
        self.assertEqual(final['result']['changed'], 2)
        self.assertEqual(final['launch']['state'], 'failed')
        self.assertEqual(final['launch']['error']['code'], 'launch_failed')
        child = sha256(('application-launch:' + FIRST).encode()).hexdigest()[:32]
        self.assertEqual(self.launcher.status(1, PROJECT, child)['error']['code'], 'source_changed')
        self.assertIsNone(final['error'])
        self.assertEqual(self.executions, [])


if __name__ == '__main__':
    unittest.main()
