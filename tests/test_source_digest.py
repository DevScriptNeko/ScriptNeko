"""Real source fingerprints keep the exact byte limit without a huge read."""
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from scriptneko.adapters.translation_jobs import source_digest
from scriptneko.services.jobs import JobError


class SourceDigestTests(unittest.TestCase):
    def test_empty_multichunk_and_exact_limit_hashes_and_limit_plus_one_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.json'
            path.write_bytes(b'')
            self.assertEqual(source_digest(path), sha256(b'').hexdigest())
            raw = ('Zażółć 🐈\n' * 10000).encode()
            path.write_bytes(raw)
            self.assertEqual(source_digest(path), sha256(raw).hexdigest())
            chunk = b'x' * (64 * 1024)
            expected = sha256()
            with path.open('wb') as stream:
                for _ in range(1024):
                    stream.write(chunk)
                    expected.update(chunk)
            self.assertEqual(source_digest(path), expected.hexdigest())
            with path.open('ab') as stream:
                stream.write(b'x')
            with self.assertRaisesRegex(JobError, '64 MiB'):
                source_digest(path)
