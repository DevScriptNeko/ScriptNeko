"""Reproducible offline history diagnostics never touch an existing workspace."""
import json
from pathlib import Path
import tempfile
import unittest

from tools.benchmark_job_history import benchmark


class JobHistoryBenchmarkTests(unittest.TestCase):
    def test_real_sdk_completion_archive_reads_and_bounded_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'new'
            result = benchmark(target, files=2, jobs=4, units=51, runs=2, profile='team')
            self.assertEqual(result['counts'], dict(translation_jobs=8, translation_batches=16,
                translation_attempts=4, translator_editor_history=102))
            for name, timing in result['timings'].items():
                for sample in timing['samples']:
                    self.assertLessEqual(sample['connections'], 3, name)
                    self.assertLessEqual(sample['statements']['SELECT'], 16, name)
            receipt = json.loads((target / 'receipt.json').read_text())
            self.assertEqual(receipt['timings'], result['timings'])
            self.assertIn('src/scriptneko/adapters/persistence/job_queries.py', receipt['source_hashes'])
            with self.assertRaises(FileExistsError):
                benchmark(target, files=1, jobs=2, runs=2)
            self.assertEqual(json.loads((target / 'receipt.json').read_text()), receipt)

    def test_invalid_scale_is_rejected_before_creating_data(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'absent'
            for values in ({'files': True}, {'jobs': 1}, {'files': 1000, 'jobs': 500}, {'detached': 1},
                           {'units': 0}, {'runs': 1}, {'profile': 'invalid'}):
                with self.subTest(values=values), self.assertRaises(ValueError):
                    benchmark(target, **values)
                self.assertFalse(target.exists())

    def test_detached_terminal_history_remains_paged_and_replacements_are_completed(self):
        with tempfile.TemporaryDirectory() as directory:
            result = benchmark(Path(directory) / 'detached', files=2, jobs=4, units=2, runs=2, detached=True)
            self.assertTrue(result['detached_history'])
            self.assertEqual(result['counts']['translation_jobs'], 8)
            self.assertEqual(result['counts']['translator_editor_history'], 4)
