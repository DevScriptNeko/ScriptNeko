"""Synthetic native game → Madman → real rebuild/delta ZIP, with no paid calls."""
from copy import deepcopy
from hashlib import sha256
import json
import os
import time
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import test_plugin_app as fixture
import test_game_asset_exports as export_fixture
import test_game_asset_imports as import_fixture
from test_game_patches import FIXTURE_LICENSE, synthetic_runtime
from project_automation_preview import synthetic_generate
from scriptneko.domain.project_automation import DEFAULTS
from scriptneko.game_patches.reader import load_release


class NativeAutomationTests(fixture.AppTestCase):
    setUp = import_fixture.NativeImportTests.setUp
    post = import_fixture.NativeImportTests.post
    ready = import_fixture.NativeImportTests.ready
    imported = export_fixture.NativeExportTests.imported

    def finish_parent(self, run_id):
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            self.runtime.project_automation.run_once('native-parent')
            self.runtime.ai_team_runner.run_once()
            result = self.runtime.project_automation.read(1, self.project_id, run_id)
            if result['run']['state'] in {'completed', 'completed_with_issues', 'needs_input', 'budget_exhausted', 'uncertain'}:
                return result
            time.sleep(.02)
        self.fail('Synthetic native Madman did not settle')

    def prepare_parent(self):
        self.imported()
        project = self.runtime.projects.get(1, self.project_id)
        response = self.client.post('/api/v1/projects/' + self.project_id + '/finalize', json={'templates': project['templates']})
        self.assertEqual(response.status_code, 200, response.json)
        desired = deepcopy(DEFAULTS) | dict(strict_cost=False, create_patch=True, enrich=False, include_graphics=False)
        self.assertEqual(self.runtime.project_automation.preflight(1, self.project_id, desired)['blockers'], [])
        body = dict(operation_id=uuid4().hex, confirm_cost=True, plan=desired)
        return self.runtime.project_automation.start(1, self.project_id, body)['run']

    def test_real_native_rebuild_two_file_patch_and_original_integrity(self):
        resource = self.runtime.paths.root / 'synthetic-patcher.exe'
        resource.write_bytes(synthetic_runtime())
        evidence = {'size': resource.stat().st_size, 'sha256': sha256(resource.read_bytes()).hexdigest()}
        calls = []
        def generate(*args):
            calls.append(args[1].batch_id)
            return synthetic_generate(*args)
        with patch.object(self.runtime.plugins, 'generate', side_effect=generate), patch(
                'scriptneko.game_patches.package_build.runtime_resource', return_value=(resource, evidence)), patch(
                'scriptneko.game_patches.package_build._runtime_notice', return_value=FIXTURE_LICENSE):
            run = self.prepare_parent()
            result = self.finish_parent(run['id'])
        self.assertEqual(result['run']['state'], 'completed', result)
        self.assertEqual(len(calls), 3)
        self.assertEqual(result['run']['turns_used'], 3)
        self.assertEqual([row['stage'] for row in result['steps']],
                         ['metadata', 'synchronize', 'inventory', 'context', 'dialogues', 'quality', 'export', 'patch'])
        release = result['run']['result']['patch']
        self.assertTrue(release['download_url'].startswith('/api/v1/projects/' + self.project_id + '/game-patches/'))
        response = self.client.get(release['download_url'])
        self.assertEqual(response.status_code, 200)
        package, _ = self.runtime.game_patch_releases.download(1, self.project_id, release['operation_id'])
        unpacked = self.runtime.paths.root / 'synthetic-delivery'
        unpacked.mkdir()
        with ZipFile(package) as archive:
            self.assertEqual(set(archive.namelist()), {'ScriptNekoPatcher.exe', 'README.txt'})
            self.assertTrue(archive.read('README.txt').endswith(FIXTURE_LICENSE))
            archive.extractall(unpacked)
        manifest = load_release(unpacked / 'ScriptNekoPatcher.exe')
        self.assertEqual(manifest['locale'], 'pl')
        export = next(row for row in result['steps'] if row['stage'] == 'export')['result']['export_id']
        source, _ = self.runtime.game_asset_exports.file(1, self.project_id, export, 'scene.int')
        members = {key: bytes.fromhex(value) for key, value in json.loads(source.read_bytes()).items()}
        self.assertEqual(json.loads(members['script.cst'])[0]['text'], 'Cześć!')
        # All source archive bytes remain in the import workspace unchanged.
        _, _, workspace, _ = self.runtime.game_asset_exports._source(1, self.project_id)
        for row in workspace.manifest['sources']:
            self.assertEqual((workspace.root / row['original_path']).read_bytes(), self.inputs[row['name']])
        if os.name == 'nt':
            from scriptneko.game_patches.install import install_release, restore_originals
            game = self.runtime.paths.root / 'synthetic-game'
            game.mkdir()
            for name, raw in self.inputs.items():
                (game / name).write_bytes(raw)
            install_release(unpacked / 'ScriptNekoPatcher.exe', game, backup=True)
            self.assertEqual((game / 'scene.int').read_bytes(), source.read_bytes())
            restore_originals(unpacked / 'ScriptNekoPatcher.exe', game)
            for name, raw in self.inputs.items():
                self.assertEqual((game / name).read_bytes(), raw)
        response.close()

    def test_failed_patch_never_completes_or_promises_a_download(self):
        with patch.object(self.runtime.plugins, 'generate', side_effect=synthetic_generate), patch(
                'scriptneko.game_patches.builder.create_package', side_effect=RuntimeError('Synthetic builder failure')):
            run = self.prepare_parent()
            result = self.finish_parent(run['id'])
        self.assertEqual(result['run']['state'], 'needs_input', result)
        self.assertEqual(result['run']['stage'], 'patch')
        self.assertNotIn('patch', result['run']['result'])
        self.assertEqual(next(row for row in result['steps'] if row['stage'] == 'export')['state'], 'completed')