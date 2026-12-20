"""The real TLS workload owns bounded synthetic input and canonical identities."""
from pathlib import Path
import tempfile
import unittest

from scriptneko import create_app
from tools.verify_team_load import Parameters, prepare, summarize


class TeamLoadTests(unittest.TestCase):
    def test_bounds_reject_booleans_and_unbounded_or_impossible_workloads(self):
        for values in ({'clients': True}, {'clients': 1}, {'clients': 17}, {'files': 2},
                       {'files': 5001}, {'duration': True}, {'duration': 0}, {'duration': 3601}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Parameters(**values)

    def test_fixture_members_own_distinct_canonical_entries_and_only_their_project(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = prepare(Path(directory) / 'new', 'synthetic-test-password', Parameters(2, 3, 10))
            app = create_app(fixture['data'], environ={}, testing=True)
            runtime = app.extensions['scriptneko']
            try:
                entries = fixture['members']
                self.assertEqual(len({member['entry']['id'] for member in entries}), 2)
                self.assertEqual(len({member['entry']['document_id'] for member in entries}), 2)
                for member in entries:
                    data = runtime.dashboard.snapshot(member['id'])
                    self.assertEqual(set(data['projects']), {fixture['load_project_id']})
                    files = data['projects'][fixture['load_project_id']]['files']
                    self.assertEqual(len(files), 3)
                    self.assertTrue(all(f['status'] == 'pending' and f['progress'] == 50 for f in files.values()))
                    self.assertIsNone(member['entry']['target_text'])
            finally:
                runtime.close()

    def test_latency_summary_retains_count_and_observed_tail(self):
        self.assertEqual(summarize([.4, .1, .3, .2]), {
            'count': 4, 'p50_seconds': .25, 'p95_seconds': .4, 'max_seconds': .4})
