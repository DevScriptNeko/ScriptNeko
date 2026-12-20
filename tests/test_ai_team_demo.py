"""Offline fixture seeding cannot touch Island-like source data or provider IO."""
from pathlib import Path
import socket
from unittest.mock import patch

import test_plugin_app as fixture
import test_ai_team as team_fixture
from tools.seed_ai_team_demo import seed_demo


class AiTeamDemoTests(fixture.AppTestCase):
    prepare=team_fixture.AiTeamTests.prepare

    def test_preview_does_not_write_and_apply_is_offline_isolated_and_idempotent(self):
        runtime=fixture.application._get_current_object()
        source=fixture.project_id()
        with runtime.project_work() as work:
            before=[tuple(row) for row in work.connection.execute('SELECT * FROM projects ORDER BY id')]
        preview=seed_demo(runtime.paths.root,source,'fixture-admin')
        self.assertFalse(preview['applied'])
        with runtime.project_work() as work:
            self.assertEqual(before,[tuple(row) for row in work.connection.execute('SELECT * FROM projects ORDER BY id')])
        runtime.close()
        with patch.object(socket,'create_connection',side_effect=AssertionError('No network in an offline demo')):
            result=seed_demo(runtime.paths.root,source,'fixture-admin',apply=True)
            repeated=seed_demo(runtime.paths.root,source,'fixture-admin',apply=True)
        self.assertNotEqual(result['project_id'],source)
        self.assertEqual(result['network_calls'],0)
        self.assertEqual({row['state'] for row in result['runs']},{'completed','failed','uncertain'})
        self.assertEqual(result['runs'],repeated['runs'])
        with runtime.project_work() as work:
            self.assertEqual(tuple(work.connection.execute('SELECT * FROM projects WHERE id=?',(source,)).fetchone()),next(row for row in before if row[0]==source))
            pid=result['project_id']
            counts=dict(work.connection.execute('SELECT d.file_key,COUNT(e.id) FROM documents d JOIN translator_editor_entries e ON e.document_id=d.id WHERE d.project_id=? GROUP BY d.id',(pid,)))
            self.assertEqual(set(counts.values()),{5})
            self.assertEqual(len(counts),4)
            self.assertEqual(work.connection.execute("SELECT COUNT(*) FROM ai_team_runs WHERE project_id=? AND state IN ('queued','running')",(pid,)).fetchone()[0],0)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_tasks WHERE project_id=?',(pid,)).fetchone()[0],1)
        self.assertEqual(len(list((runtime.paths.projects/'ai-team-demo-v2').glob('*.json'))),4)

    def test_an_active_server_lease_prevents_offline_apply(self):
        runtime=fixture.application._get_current_object()
        with self.assertRaises(RuntimeError):
            seed_demo(runtime.paths.root,fixture.project_id(),'fixture-admin',apply=True)

    def test_demo_neither_claims_nor_recovers_a_real_projects_worker(self):
        team_fixture.AiTeamTests.setUp(self)
        team_fixture.AiTeamTests.enable(self)
        original=team_fixture.AiTeamTests.start(self)
        claimed=self.team.claim('real-worker-owner')
        self.runtime.close()
        seed_demo(self.runtime.paths.root,self.project,'fixture-admin',apply=True)
        with self.team.work() as work:
            run=work.ai_team.by_id(original['id'])
            attempt=work.ai_team.attempt(original['id'],claimed['attempt']['id'])
        self.assertEqual(run['state'],'running')
        self.assertEqual(run['lease_owner'],'real-worker-owner')
        self.assertEqual(attempt['state'],'dispatching')
