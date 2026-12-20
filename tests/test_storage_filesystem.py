"""Fail early on verified exFAT; do not weaken project recovery."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import ctypes

from scriptneko.adapters.project_creations import ProjectCreations
from scriptneko.adapters.project_retirements import ProjectRetirements
from scriptneko.adapters.storage_filesystem import _linux_filesystem, filesystem_name, is_exfat
from scriptneko.services.projects import ProjectError
from scriptneko.adapters.http.projects import project_error
from flask import Flask


class ProjectFilesystemTests(unittest.TestCase):
    def test_exfat_identification_does_not_guess_generic_fuse(self):
        self.assertTrue(is_exfat('exFAT'))
        self.assertTrue(is_exfat('fuse.exfat'))
        self.assertFalse(is_exfat('fuseblk'))
        self.assertFalse(is_exfat(None))

    def test_unsupported_filesystem_has_controlled_http_status(self):
        with Flask(__name__).app_context():
            response, status = project_error(ProjectError('unsupported_filesystem', 'exFAT'))
        self.assertEqual(status, 409)
        self.assertEqual(response.get_json()['code'], 'unsupported_filesystem')

    def test_windows_volume_mount_and_unc_are_queried_without_drive_assumptions(self):
        for volume in ('C:\\mount\\game\\', '\\\\server\\share\\'):
            with self.subTest(volume=volume):
                kernel = SimpleNamespace(GetVolumePathNameW=Mock(), GetVolumeInformationW=Mock())
                def mount(_path, output, _size):
                    output.value = volume
                    return 1
                def info(root, _label, _label_size, _serial, _maximum, _flags, output, _size):
                    self.assertEqual(root, volume)
                    output.value = 'exFAT'
                    return 1
                kernel.GetVolumePathNameW.side_effect = mount
                kernel.GetVolumeInformationW.side_effect = info
                with patch('scriptneko.adapters.storage_filesystem.sys.platform', 'win32'), \
                     patch('scriptneko.adapters.storage_filesystem._existing_ancestor', return_value='path'), \
                     patch.object(ctypes, 'WinDLL', return_value=kernel, create=True):
                    self.assertEqual(filesystem_name('path'), 'exFAT')

    def test_unknown_windows_volume_is_not_treated_as_proven_safe(self):
        kernel = SimpleNamespace(GetVolumePathNameW=Mock(return_value=0), GetVolumeInformationW=Mock())
        with patch('scriptneko.adapters.storage_filesystem.sys.platform', 'win32'), \
             patch('scriptneko.adapters.storage_filesystem._existing_ancestor', return_value='missing'), \
             patch.object(ctypes, 'WinDLL', return_value=kernel, create=True):
            self.assertIsNone(filesystem_name('missing'))
        kernel.GetVolumeInformationW.assert_not_called()

    def test_linux_longest_mount_and_escaped_path(self):
        mounts = ('10 1 0:1 / / rw - ext4 /dev/root rw\n'
                  '11 10 0:2 / /mnt/game\\040disk rw - exfat /dev/sdb1 rw\n'
                  '12 11 0:3 / /mnt/game\\040disk/nested rw - tmpfs tmpfs rw\n')
        with patch('scriptneko.adapters.storage_filesystem.os.path.realpath', side_effect=lambda path: path):
            self.assertEqual(_linux_filesystem('/mnt/game disk/projects', mounts), 'exfat')
            self.assertEqual(_linux_filesystem('/mnt/game disk/nested/test', mounts), 'tmpfs')
            self.assertEqual(_linux_filesystem('/mnt/game disk-other', mounts), 'ext4')
            self.assertIsNone(_linux_filesystem('/missing', 'invalid'))

    def test_creation_rejects_exfat_before_storage_and_database_access(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / 'projects'
            work = Mock(side_effect=AssertionError('database was accessed'))
            storage = ProjectCreations(root, work, lambda *args: None)
            with patch('scriptneko.adapters.project_creations.filesystem_name', return_value='exFAT'):
                with self.assertRaises(ProjectError) as error, storage.operation():
                    self.fail('operation was entered')
            self.assertEqual(error.exception.code, 'unsupported_filesystem')
            self.assertFalse(root.exists())
            self.assertEqual(list(Path(temporary).iterdir()), [])
            work.assert_not_called()

    def test_creation_checks_staging_volume_as_well_as_target(self):
        with TemporaryDirectory() as temporary:
            storage = ProjectCreations(Path(temporary) / 'projects', Mock(), lambda *args: None)
            with patch('scriptneko.adapters.project_creations.filesystem_name', side_effect=['NTFS', 'exFAT']):
                with self.assertRaises(ProjectError) as error, storage.operation():
                    self.fail('operation was entered')
            self.assertEqual(error.exception.code, 'unsupported_filesystem')
            self.assertEqual(list(Path(temporary).iterdir()), [])

    def test_pending_creation_recovery_precedes_new_operation_gate(self):
        storage = ProjectCreations(Path('not-used'), Mock(), lambda *args: None)
        with patch.object(storage, 'recover') as recovery, \
             patch('scriptneko.adapters.project_creations.filesystem_name', return_value='exFAT'):
            with self.assertRaises(ProjectError), storage.operation():
                self.fail('operation was entered')
        recovery.assert_called_once_with()

    def test_retirement_rejects_exfat_before_moving_or_deleting_files(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / 'projects'
            target = root / 'Game'
            target.mkdir(parents=True)
            (target / 'owned.txt').write_text('keep', encoding='utf-8')
            project = SimpleNamespace(id='a' * 32, folder='Game')
            storage = ProjectRetirements(root, Mock(), lambda *args: None)
            with patch('scriptneko.adapters.project_retirements.filesystem_name', return_value='exFAT'):
                with self.assertRaises(ProjectError) as error:
                    storage.stage(project)
            self.assertEqual(error.exception.code, 'unsupported_filesystem')
            self.assertEqual((target / 'owned.txt').read_text(encoding='utf-8'), 'keep')
            self.assertFalse((Path(temporary) / 'project-retirements').exists())


if __name__ == '__main__':
    unittest.main()
