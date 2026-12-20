"""Four-role ZIP history and explicit V56 archive upgrade stay execution inert."""
from copy import deepcopy
import json
import unittest

import test_ai_team_transfer as fixtures
import test_ai_team_graphics_transfer as graphics_fixtures
import test_project_packages as package_fixtures
from scriptneko.adapters.persistence.migrations import MIGRATIONS
from scriptneko.domain.ai_team import ROLES, digest
from scriptneko.project_packages import PackageError
from scriptneko.project_packages.archive import FORMAT_VERSION, json_bytes


class CoordinatorTransferTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.AiTeamTransferTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def seed_coordinator(self):
        source = self.f
        settings = deepcopy(source.settings)
        for row in settings['roles'].values():
            row.update(enabled=True, provider='fixture', model='fixture-model')
        settings['roles']['coordinator']['prompts']['dialogues'] = 'Resolve disagreement; preserve meaning.'
        source.f.metadata['_ai_team'] = settings
        snapshot = deepcopy(source.snapshot)
        plan = snapshot['provider_plan']
        plan['roles'] = {role:deepcopy(plan['roles']['proofreader']) for role in ROLES}
        plan['role_prompts'] = {role:settings['roles'][role]['prompts']['dialogues'] for role in ROLES}
        snapshot.update(role_order=list(ROLES), settings_revision=digest(settings))
        conn = source.f.conn
        conn.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(source.f.metadata), source.f.project))
        conn.execute("UPDATE ai_team_runs SET settings=?,snapshot=?,next_role=4,state='completed',calls_used=2 WHERE id=?", (json.dumps(settings), json.dumps(snapshot), source.run_id))
        conn.execute("UPDATE ai_team_proposals SET role='coordinator'")
        for row in conn.execute('SELECT id,execution FROM ai_team_proposals WHERE execution IS NOT NULL').fetchall():
            execution=json.loads(row['execution']);execution['role']='coordinator'
            conn.execute('UPDATE ai_team_proposals SET execution=? WHERE id=?',(json.dumps(execution),row['id']))
        conn.execute("UPDATE ai_team_task_origins SET role='coordinator'")
        conn.execute('''INSERT INTO ai_team_attempts(id,run_id,role,round,number,state,request,response,results,usage_tokens,started_at,finished_at)
            SELECT ?,run_id,'coordinator',1,2,'completed',request,'Exact coordinator result',results,25,102,103 FROM ai_team_attempts WHERE id=?''', ('e' * 32,source.attempt_id))
        conn.commit()

    def test_four_role_configuration_attempts_proposal_and_task_origin_round_trip(self):
        self.seed_coordinator()
        package = self.f.package()
        self.assertEqual(package.manifest['version'], FORMAT_VERSION)
        self.assertEqual(package.manifest['source']['schema_version'], MIGRATIONS[-1].version)
        target, _ = self.f.target(package)
        run = target.execute('SELECT * FROM ai_team_runs').fetchone()
        self.assertEqual(run['state'], 'imported')
        self.assertEqual(run['next_role'], 4)
        self.assertEqual(json.loads(run['snapshot'])['role_order'], list(ROLES))
        saved = json.loads(run['settings'])
        self.assertEqual(set(saved['roles']), set(ROLES))
        self.assertFalse(saved['enabled'])
        self.assertEqual(saved['roles']['coordinator']['prompts']['dialogues'], 'Resolve disagreement; preserve meaning.')
        self.assertEqual(target.execute('SELECT role FROM ai_team_proposals').fetchone()[0], 'coordinator')
        self.assertEqual(target.execute('SELECT role FROM ai_team_task_origins').fetchone()[0], 'coordinator')
        attempt = target.execute("SELECT response FROM ai_team_attempts WHERE role='coordinator'").fetchone()
        self.assertEqual(attempt[0], 'Exact coordinator result')
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])

    def archive_shape(self, source_version):
        package = self.f.package()
        def old(values):
            package_fixtures.historical_sections(values, source_version)
            metadata = json.loads(values['data/project.json'])
            metadata['_ai_team']['roles'].pop('coordinator')
            self.f.f.change_data(values, 'data/project.json', json_bytes(metadata))
            rows = [json.loads(line) for line in values['data/ai_team_runs.jsonl'].splitlines()]
            for row in rows:
                row['settings']['roles'].pop('coordinator')
                row['snapshot']['settings_revision'] = digest(row['settings'])
            self.f.f.change_data(values, 'data/ai_team_runs.jsonl', b''.join(json_bytes(row) for row in rows))
            if source_version < 58:
                for table in ('ai_team_proposals','ai_team_graphic_proposals'):
                    path = 'data/' + table + '.jsonl'
                    records = [json.loads(line) for line in values[path].splitlines()]
                    for record in records:
                        record.pop('execution')
                    self.f.f.change_data(values,path,b''.join(json_bytes(record) for record in records))
        return package, self.f.f.rewrite(package, old)

    def test_v56_archive_is_explicitly_upgraded_without_paid_stage_or_exchange_changes(self):
        current, old_path = self.archive_shape(56)
        upgraded = self.f.f.engine.preview(old_path)
        run = upgraded.sections['ai_team_runs'][0]
        self.assertFalse(upgraded.metadata['_ai_team']['roles']['coordinator']['enabled'])
        self.assertFalse(run['settings']['roles']['coordinator']['enabled'])
        self.assertEqual(run['snapshot']['role_order'], ['proofreader'])
        self.assertEqual(run['snapshot']['provider_plan'], current.sections['ai_team_runs'][0]['snapshot']['provider_plan'])
        self.assertEqual(upgraded.sections['ai_team_attempts'], current.sections['ai_team_attempts'])
        target, _ = self.f.target(upgraded)
        self.assertEqual(target.execute('SELECT state FROM ai_team_runs').fetchone()[0], 'imported')
        self.assertEqual(target.execute('SELECT COUNT(*) FROM ai_team_attempts').fetchone()[0], 1)

    def test_current_schema_rejects_old_shape_and_coordinator_before_other_roles(self):
        _, path = self.archive_shape(58)
        with self.assertRaises(PackageError):
            self.f.f.engine.preview(path)
        self.seed_coordinator()
        package = self.f.package()
        reordered = self.f.rewrite_section(package, 'ai_team_runs', lambda rows:rows[0]['snapshot'].update(role_order=['coordinator','translator','proofreader','lore']))
        with self.assertRaises(PackageError):
            self.f.f.engine.preview(reordered)

    def test_graphics_coordinator_action_and_task_origin_round_trip(self):
        fixture = graphics_fixtures.GraphicsTeamTransferTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        run, _ = fixture.submit()
        with fixture.service.work(write=True) as work:
            work.connection.execute("UPDATE ai_team_graphic_proposals SET role='coordinator'")
            for row in work.connection.execute('SELECT id,execution FROM ai_team_graphic_proposals WHERE execution IS NOT NULL').fetchall():
                execution=json.loads(row['execution']);execution['role']='coordinator'
                work.connection.execute('UPDATE ai_team_graphic_proposals SET execution=? WHERE id=?',(json.dumps(execution),row['id']))
            work.connection.execute("UPDATE ai_team_graphic_task_origins SET role='coordinator'")
            work.commit()
        package = fixture.export()
        target = fixture.destination()
        maps = fixture.engine.apply(target,package,project_id='9' * 32,folder='CoordinatorGraphics').id_maps
        imported = target.execute('SELECT * FROM ai_team_runs').fetchone()
        self.assertEqual(imported['id'], maps['ai_team_runs'][run['id']])
        self.assertEqual(imported['state'], 'imported')
        self.assertEqual(set(json.loads(imported['settings'])['roles']), set(ROLES))
        self.assertEqual(target.execute('SELECT role FROM ai_team_graphic_proposals').fetchone()[0], 'coordinator')
        self.assertEqual(target.execute('SELECT role FROM ai_team_graphic_task_origins').fetchone()[0], 'coordinator')
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])


if __name__ == '__main__':
    unittest.main()
