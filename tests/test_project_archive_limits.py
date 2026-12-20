"""Actual default ZIP boundaries with streamed synthetic data and temporary disk."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import zipfile
from scriptneko.adapters.project_archives import ProjectArchives
from scriptneko.services.projects import ProjectError


class ArchiveLimitTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.archives = ProjectArchives(self.root / 'projects')

    def rejected(self, path):
        with path.open('rb') as incoming, self.assertRaises(ProjectError) as caught:
            with self.archives.stage(incoming):
                self.fail('Over-limit archive accepted')
        self.assertEqual(caught.exception.code, 'too_large')
        self.assertEqual(list(self.root.glob('project-import-*')), [])
        self.assertEqual(list(self.archives.root.iterdir()), [])

    def test_5000_entries_include_directories_and_5001_is_rejected(self):
        path = self.root / 'entries.zip'
        with zipfile.ZipFile(path, 'x') as output:
            for i in range(4999):
                output.writestr(f'{i}.txt', '')
            output.writestr('empty/', '')
        with path.open('rb') as incoming, self.archives.stage(incoming) as staged:
            self.assertEqual(len(staged.files), 4999)
            self.assertTrue((staged.content / 'empty').is_dir())
        with zipfile.ZipFile(path, 'a') as output:
            output.writestr('extra.txt', '')
        self.rejected(path)

    def test_512_mib_expanded_and_one_extra_byte(self):
        chunk = b'x' * (64 * 1024)
        for extra in (0, 1):
            path = self.root / f'expanded-{extra}.zip'
            with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as output:
                with output.open('large.bin', 'w') as stream:
                    for _ in range(self.archives.max_bytes // len(chunk)):
                        stream.write(chunk)
                    stream.write(b'x' * extra)
            self.assertLess(path.stat().st_size, 1024 * 1024)
            if extra:
                self.rejected(path)
            else:
                with path.open('rb') as incoming, self.archives.stage(incoming) as staged:
                    self.assertEqual((staged.content / 'large.bin').stat().st_size, 512 * 1024 * 1024)
                    self.assertEqual(staged.files, [])

    def test_512_mib_zip_stream_and_one_extra_byte(self):
        payload = BytesIO()
        with zipfile.ZipFile(payload, 'w') as output:
            output.writestr('small.txt', 'Synthetic')
        content = payload.getvalue()
        path = self.root / 'padded.zip'
        # ZIP supports a prepended executable/prefix. Padding isolates input
        # bytes from expansion size without building a 512 MiB Python bytes.
        with path.open('wb') as output:
            output.seek(self.archives.max_bytes - len(content))
            output.write(content)
        with path.open('rb') as incoming, self.archives.stage(incoming) as staged:
            self.assertEqual((staged.content / 'small.txt').read_text(), 'Synthetic')
        with path.open('ab') as output:
            output.write(b'0')
        self.rejected(path)
