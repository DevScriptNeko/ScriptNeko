from io import BytesIO
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
import zipfile
from werkzeug.exceptions import BadRequest
import project_storage as storage
from scriptneko.adapters.project_archives import ProjectArchives
from scriptneko.services.projects import ProjectError


class ProjectStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def archive(self, entries):
        stream = BytesIO()
        with zipfile.ZipFile(stream, 'w') as z:
            for name, content in entries:
                z.writestr(name, content)
        stream.seek(0)
        return stream

    def test_absolute_traversal_sibling_prefix_and_windows_paths(self):
        for folder, name in [('../projects-other', 'x'), ('P', '../secret'), ('P', 'C:/secret'),
                             ('P', '\\\\server\\share'), ('P', 'a/../../x'), ('P', 'x:stream'),
                             ('P', 'NUL'), ('P', 'x. '), ('P/Q', 'x')]:
            with self.subTest(folder=folder, name=name), self.assertRaises(BadRequest):
                storage.project_path(self.root / 'projects', folder, name)
        self.assertEqual(Path(storage.project_path(self.root / 'projects', 'P', 'scenes\\日本語.json')), self.root / 'projects/P/scenes/日本語.json')

    def test_unicode_project_paths_are_preserved(self):
        self.assertEqual(Path(storage.project_path(self.root / 'projects', '日本語')), self.root / 'projects/日本語')

    def test_explicit_roots_do_not_share_project_locations(self):
        first = self.root / 'first'
        second = self.root / 'second'
        self.assertEqual(Path(storage.project_path(first, 'Same', 'a.json')), first / 'Same/a.json')
        self.assertEqual(Path(storage.project_path(second, 'Same', 'a.json')), second / 'Same/a.json')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_zip_validates_all_paths_before_any_publish(self):
        archives = ProjectArchives(self.root / 'projects')
        with self.assertRaises(ProjectError):
            with archives.stage(self.archive([('good.txt', 'safe'), ('../outside.txt', 'bad')])):
                self.fail('Unsafe archive accepted')
        self.assertFalse((self.root / 'projects/P/good.txt').exists())
        self.assertEqual(list(self.root.glob('project-import-*')), [])

    def test_zip_limits_and_positive_extraction(self):
        for archives in (ProjectArchives(self.root / 'projects', max_bytes=3),
                         ProjectArchives(self.root / 'projects', max_files=1)):
            with self.assertRaises(ProjectError) as caught:
                with archives.stage(self.archive([('a', 'a'), ('b', 'b')])):
                    self.fail('Oversized archive accepted')
            self.assertEqual(caught.exception.code, 'too_large')
        with ProjectArchives(self.root / 'projects').stage(self.archive([('scenes/a.txt', 'synthetic')])) as staged:
            from scriptneko.adapters.project_import_recovery import inventory
            self.assertEqual(staged.snapshot, inventory(staged.content))
            staged.prepare('P', {'upload_id':'a' * 32, 'sha256':staged.digest, 'name':'P', 'actor_id':1})
            staged.publish('P')
            staged.keep()
        self.assertEqual((self.root / 'projects/P/scenes/a.txt').read_text(), 'synthetic')

    def test_publication_requires_an_intent_for_the_same_folder(self):
        with ProjectArchives(self.root / 'projects').stage(self.archive([('a.txt', 'synthetic')])) as staged:
            with self.assertRaises(RuntimeError):
                staged.publish('P')
            staged.prepare('P', {'upload_id':'a' * 32, 'sha256':staged.digest, 'name':'P', 'actor_id':1})
            with self.assertRaises(RuntimeError):
                staged.publish('Other')
        self.assertFalse((self.root / 'projects/P').exists())
        self.assertFalse((self.root / 'projects/Other').exists())

    def test_archive_snapshot_covers_all_bytes_and_retry_rejects_same_size_change(self):
        from scriptneko.adapters.project_import_recovery import inventory
        archives = ProjectArchives(self.root / 'projects')
        entries = [('empty/', ''), ('sceny/日本語.txt', 'Zażółć'), ('raw.bin', b'1234'),
                   ('settings.json', '{"kept":true}')]
        with archives.stage(self.archive(entries)) as staged:
            self.assertEqual(staged.snapshot, inventory(staged.content))
            receipt = {'upload_id':'a' * 32, 'sha256':staged.digest, 'name':'P', 'actor_id':1}
            staged.prepare('P', receipt)
            staged.publish('P')
        changed = self.root / 'projects/P/raw.bin'
        changed.write_bytes(b'4321')
        with self.assertRaises(ProjectError):
            with archives.stage(self.archive(entries)) as staged:
                staged.prepare('P', receipt)
        self.assertEqual(changed.read_bytes(), b'4321')

    def test_symlink_outside_project_rejected(self):
        project = self.root / 'projects/P'; project.mkdir(parents=True)
        outside = self.root / 'outside'; outside.mkdir()
        try:
            (project / 'linked').symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('OS does not permit creating symlinks')
        with self.assertRaises(BadRequest):
            storage.project_path(self.root / 'projects', 'P', 'linked/file.txt')

    @unittest.skipUnless(os.name == 'nt', 'Windows junction test')
    def test_import_recovery_refuses_junction_inside_owned_directory(self):
        archives = ProjectArchives(self.root / 'projects')
        with archives.stage(self.archive([('scenes/a.txt', 'synthetic')])) as staged:
            receipt = {'upload_id':'a' * 32, 'sha256':staged.digest, 'name':'P', 'actor_id':1}
            staged.prepare('P', receipt)
            staged.publish('P')
        linked = self.root / 'projects/P/scenes'
        outside = self.root / 'outside'
        linked.rename(outside)
        env = dict(os.environ, SCRIPTNEKO_TEST_LINK=str(linked), SCRIPTNEKO_TEST_TARGET=str(outside))
        subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                        'New-Item -ItemType Junction -Path $env:SCRIPTNEKO_TEST_LINK -Target $env:SCRIPTNEKO_TEST_TARGET -ErrorAction Stop | Out-Null'],
                       env=env, check=True, capture_output=True, timeout=15)
        self.addCleanup(linked.rmdir)
        with self.assertRaises(ProjectError):
            with archives.stage(self.archive([('scenes/a.txt', 'synthetic')])) as staged:
                staged.prepare('P', receipt)
        self.assertEqual((outside / 'a.txt').read_text(), 'synthetic')
        self.assertTrue(linked.is_junction())

    @unittest.skipUnless(os.name == 'nt', 'Windows junction test')
    def test_windows_junction_cannot_escape_project(self):
        project = self.root / 'projects/P'; project.mkdir(parents=True)
        outside = self.root / 'outside'; outside.mkdir()
        linked = project / 'linked'
        env = dict(os.environ, SCRIPTNEKO_TEST_LINK=str(linked), SCRIPTNEKO_TEST_TARGET=str(outside))
        subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                        'New-Item -ItemType Junction -Path $env:SCRIPTNEKO_TEST_LINK -Target $env:SCRIPTNEKO_TEST_TARGET -ErrorAction Stop | Out-Null'],
                       env=env, check=True, capture_output=True, timeout=15)
        self.addCleanup(linked.rmdir)
        self.assertTrue(linked.is_junction())
        with self.assertRaises(BadRequest):
            storage.project_path(self.root / 'projects', 'P', 'linked/file.txt')
        self.assertTrue(outside.is_dir())
