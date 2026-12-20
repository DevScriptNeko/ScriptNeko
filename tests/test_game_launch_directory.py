"""Private picker hints from synthetic import metadata; never game bytes or EXEs."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as host
from scriptneko.game_library.paths import GameLibraryPathError
from scriptneko.services.projects import ProjectError


class GameLaunchDirectoryTests(host.AppTestCase):
    def setUp(self):
        self.runtime = host.application._get_current_object()
        self.service = self.runtime.game_asset_projects
        self.project_id = host.project_id()
        self.operation = uuid4().hex
        self.game = self.runtime.paths.root / 'synthetic-installed-game'
        self.game.mkdir()
        with self.runtime.project_work(write=True) as work:
            self.project = work.projects.patch(self.project_id, {'_game_assets_import': self.operation})
            work.commit()
        digest = sha256(b'synthetic source descriptor, not an installed file').hexdigest()
        self.job = {
            'import_id': self.operation, 'actor_id': 1, 'kind': 'import', 'state': 'ready',
            'project': self.project.public(),
            'intent': {'folder': self.project.folder,
                       'source_locale': self.project.metadata['source_locale'],
                       'target_locale': self.project.metadata['target_locale'],
                       'import_kinds': ['dialogue', 'image'],
                       'files': [{'name': 'scene.int', 'size': 7}]},
            'input_fingerprints': {'scene.int': {'size': 7, 'sha256': digest}},
            'source_transport': 'library',
            'local_source': {
                'api_version': 1, 'selection_id': uuid4().hex,
                'root': str(self.game), 'store': 'steam', 'store_id': '1234',
                'files': [{'name': 'scene.int', 'relative_path': 'gameData/scene.int',
                           'size': 7, 'sha256': digest,
                           'identity': {'volume_id': '1', 'file_id': 'synthetic-file-id',
                                        'size': 7, 'mtime_ns': 1}}]},
        }
        self.service._directory(self.operation).mkdir()
        self.service._save(deepcopy(self.job))

    def save(self, job):
        self.service._save(deepcopy(job))

    def test_original_installation_root_is_private_read_only_hint_not_nested_source_parent(self):
        job_path = self.service._directory(self.operation) / 'job.json'
        before = job_path.read_bytes()
        with patch('scriptneko.game_library.paths.open_readonly',
                   side_effect=AssertionError('An installed game file was opened')):
            self.assertEqual(self.service.launch_directory(1, self.project_id), self.game)
        self.assertEqual(job_path.read_bytes(), before)
        self.assertEqual(list(self.game.iterdir()), [])
        self.assertNotIn(str(self.game), json.dumps(self.service.project_status(1, self.project_id)))

    def test_browser_and_portable_package_imports_have_no_machine_directory(self):
        # Both browser uploads and restored portable baselines omit local_source.
        for transport in (None, 'browser', 'unknown'):
            with self.subTest(transport=transport):
                job = deepcopy(self.job)
                job.pop('local_source')
                job.pop('source_transport')
                if transport is not None:
                    job['source_transport'] = transport
                self.save(job)
                self.assertIsNone(self.service.launch_directory(1, self.project_id))

    def test_project_without_native_import_does_not_infer_a_path_from_storage_folder(self):
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(self.project_id, {}, remove=('_game_assets_import',))
            work.commit()
        with patch.object(self.service, '_load', side_effect=AssertionError('Native job read')):
            self.assertIsNone(self.service.launch_directory(1, self.project_id))

    def test_incomplete_or_differently_bound_jobs_do_not_supply_a_directory(self):
        mutations = (
            lambda job: job.update(state='preparing'),
            lambda job: job.update(state='failed'),
            lambda job: job.update(kind='export'),
            lambda job: job['project'].update(id=uuid4().hex),
            lambda job: job['project'].update(folder='Another-project-folder'),
            lambda job: job['intent'].update(folder='Another-project-folder'),
            lambda job: job['intent'].update(source_locale='ja'),
            lambda job: job['intent'].pop('target_locale'),
            lambda job: job.update(project=None),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(case=index):
                job = deepcopy(self.job)
                mutate(job)
                self.save(job)
                self.assertIsNone(self.service.launch_directory(1, self.project_id))

    def test_invalid_or_mismatched_local_source_evidence_is_ignored(self):
        mutations = (
            lambda job: job.pop('local_source'),
            lambda job: job['local_source'].update(unexpected='field'),
            lambda job: job['local_source'].update(selection_id='not-an-id'),
            lambda job: job['local_source'].update(store='unknown'),
            lambda job: job['local_source']['files'][0].update(sha256='a' * 64),
            lambda job: job['local_source']['files'][0].update(relative_path='../scene.int'),
            lambda job: job['local_source']['files'][0].update(size=8),
            lambda job: job.update(input_fingerprints={'scene.int': {'size': 8, 'sha256': 'a' * 64}}),
        )
        for index, mutate in enumerate(mutations):
            with self.subTest(case=index):
                job = deepcopy(self.job)
                mutate(job)
                self.save(job)
                self.assertIsNone(self.service.launch_directory(1, self.project_id))

    def test_missing_or_unreadable_provenance_is_an_optional_hint_failure(self):
        job_path = self.service._directory(self.operation) / 'job.json'
        job_path.write_text('{invalid-json', encoding='utf-8')
        self.assertIsNone(self.service.launch_directory(1, self.project_id))
        for identity in (uuid4().hex, '../outside-native-storage', ['invalid']):
            with self.subTest(identity=identity):
                with self.runtime.project_work(write=True) as work:
                    work.projects.patch(self.project_id, {'_game_assets_import': identity})
                    work.commit()
                self.assertIsNone(self.service.launch_directory(1, self.project_id))

    def test_missing_file_and_relative_roots_do_not_replace_the_native_default(self):
        source_file = self.runtime.paths.root / 'not-a-directory.txt'
        source_file.write_text('Synthetic non-game file', encoding='utf-8')
        for root in (self.game / 'missing', source_file, Path('relative-game-folder')):
            with self.subTest(root=root):
                job = deepcopy(self.job)
                job['local_source']['root'] = str(root)
                self.save(job)
                self.assertIsNone(self.service.launch_directory(1, self.project_id))

    def test_directory_uses_the_existing_local_no_follow_boundary(self):
        for code in ('linked_path', 'remote_path', 'path_unavailable'):
            with self.subTest(code=code):
                with patch('scriptneko.game_library.paths.validated_local_root',
                           side_effect=GameLibraryPathError(code)) as validate:
                    self.assertIsNone(self.service.launch_directory(1, self.project_id))
                validate.assert_called_once_with(str(self.game))

    def test_non_admin_and_inactive_admin_fail_before_private_provenance_access(self):
        with patch.object(self.service, '_load', side_effect=AssertionError('Unauthorized provenance read')):
            for actor, code in ((None, 'unauthenticated'), (2, 'forbidden')):
                with self.subTest(actor=actor), self.assertRaises(ProjectError) as error:
                    self.service.launch_directory(actor, self.project_id)
                self.assertEqual(error.exception.code, code)
            with self.runtime.project_work(write=True) as work:
                work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
                work.commit()
            with self.assertRaises(ProjectError) as error:
                self.service.launch_directory(1, self.project_id)
            self.assertEqual(error.exception.code, 'unauthenticated')

    def test_missing_project_authorization_error_is_not_hidden_as_an_optional_hint(self):
        with patch.object(self.service, '_load', side_effect=AssertionError('Unauthorized provenance read')):
            with self.assertRaises(ProjectError) as error:
                self.service.launch_directory(1, uuid4().hex)
        self.assertEqual(error.exception.code, 'not_found')
