"""Load diagnostics own new synthetic workspaces and leave existing data alone."""
import json
from pathlib import Path
import tempfile
import unittest
from tools.benchmark_dashboard import benchmark


class BenchmarkTests(unittest.TestCase):
    def test_real_small_benchmark_retains_verifiable_receipt_and_query_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'new'
            result = benchmark(target, projects=2, files=3, runs=3, profile='team')
            self.assertTrue(result['synthetic'])
            self.assertEqual(len(result['samples']), 3)
            for sample in result['samples']:
                self.assertLessEqual(sample['connections'], 4)
                self.assertLessEqual(sample['statements']['SELECT'], 12)
            receipt = json.loads((target / 'receipt.json').read_text())
            self.assertIn('src/scriptneko/services/dashboard.py', receipt['source_hashes'])
            self.assertEqual(receipt['samples'], result['samples'])
            self.assertTrue((target / 'dashboard.pstats').is_file())
            with self.assertRaises(FileExistsError):
                benchmark(target, projects=2, files=3, runs=3)
            self.assertEqual(json.loads((target / 'receipt.json').read_text()), receipt)

    def test_invalid_load_never_creates_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'not-created'
            for values in ({'projects':True}, {'projects':0}, {'projects':5000,'files':10000}, {'historical':1},
                           {'runs':1}, {'profile':'invalid'}):
                with self.subTest(values=values), self.assertRaises(ValueError):
                    benchmark(target, **values)
                self.assertFalse(target.exists())

    def test_historical_benchmark_validates_imported_empty_targets_and_fixed_query_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            result = benchmark(Path(directory) / 'history', projects=2, files=3, runs=2,
                               profile='team', historical=True)
            self.assertTrue(result['historical_baselines'])
            for sample in result['samples']:
                self.assertLessEqual(sample['connections'], 3)
                self.assertLessEqual(sample['statements']['SELECT'], 12)
