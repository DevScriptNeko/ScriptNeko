"""Autonomous outcomes are portable audit evidence, never import write authority."""
from copy import deepcopy
from functools import partial
import json
import unittest

import test_ai_team_transfer as dialogue_fixtures
import test_ai_team_graphics_transfer as graphics_fixtures
import test_project_packages as package_fixtures
from scriptneko.adapters.persistence.migrations import MIGRATIONS
from scriptneko.adapters.persistence.ai_team import AiTeamWork
from scriptneko.project_packages import PackageError
from scriptneko.project_packages.archive import json_bytes
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import EditError


class AutonomousTransferTests(unittest.TestCase):
    def dialogue_source(self):
        fixture=dialogue_fixtures.AiTeamTransferTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    def graphics_source(self):
        fixture=graphics_fixtures.GraphicsTeamTransferTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    @staticmethod
    def finish_dialogue(fixture):
        execution=dict(decision='revise',outcome='applied',reason=None,role='proofreader',
            operation_id='7'*32,result_revision=8,results=[])
        conn=fixture.f.conn
        conn.execute("UPDATE ai_team_runs SET state='completed',next_role=1 WHERE id=?",(fixture.run_id,))
        conn.execute("UPDATE ai_team_proposals SET state='accepted',accepted_by=NULL,execution=? WHERE id=?",
                     (json.dumps(execution),fixture.proposal_id))
        # An edit made after the AI run is authoritative current content. Import
        # must preserve it instead of executing the historical AI output again.
        conn.execute("UPDATE translator_editor_entries SET target_text='Later human edit',revision=9 WHERE id=10")
        conn.commit()
        return execution

    def test_dialogue_outcome_operation_identity_is_inert_historical_evidence(self):
        fixture=self.dialogue_source()
        execution=self.finish_dialogue(fixture)
        package=fixture.package()
        self.assertEqual(package.sections['ai_team_proposals'][0]['execution'],execution)
        conn,imported=fixture.target(package)
        row=conn.execute('SELECT * FROM ai_team_proposals').fetchone()
        self.assertEqual(json.loads(row['execution']),execution)
        self.assertEqual(row['state'],'accepted')
        self.assertIsNone(row['accepted_operation_id'])
        self.assertEqual(conn.execute('SELECT target_text,revision FROM translator_editor_entries WHERE id=?',
            (imported.id_maps['translator_editor_entries'][10],)).fetchone()[:],('Later human edit',9))
        for table in ('ai_team_operations','graphic_ai_action_receipts','edit_operations'):
            self.assertEqual(conn.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
        conn.commit()
        database=conn.execute('PRAGMA database_list').fetchone()['file']
        team=AiTeam(partial(AiTeamWork,database),None,None,None,None)
        run_id=imported.id_maps['ai_team_runs'][fixture.run_id]
        detail=team.read(99,'9'*32,run_id)
        self.assertEqual(detail['run']['state'],'imported')
        self.assertEqual(detail['proposals'][0]['execution']['operation_id'],execution['operation_id'])
        self.assertIsNone(team.claim('import-never-executes-history'))
        with self.assertRaises(EditError) as rejected:
            team.control(99,'9'*32,run_id,dict(action='resume',expected_revision=3,
                operation_id='6'*32,confirm_retry=True))
        self.assertEqual(rejected.exception.code,'conflict')
        self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries WHERE id=?',
            (row['entry_id'],)).fetchone()[0],'Later human edit')

    def test_all_typed_graphics_execution_references_remap_without_replay_authority(self):
        fixture=self.graphics_source()
        run,proposal=fixture.submit(prepared=True,all_resources=True)
        original=proposal['execution']
        self.assertEqual(original['outcome'],'applied')
        self.assertEqual({ref['resource'] for ref in original['results']},
                         {'graphic','comment','tag','task','version'})
        package=fixture.export()
        target=fixture.destination()
        result=fixture.engine.apply(target,package,project_id='9'*32,folder='AutonomousGraphics')
        execution=json.loads(target.execute('SELECT execution FROM ai_team_graphic_proposals').fetchone()[0])
        tables=dict(graphic='project_graphics',comment='project_graphic_comments',
                    tag='project_graphic_tags',task='translator_tasks',version='project_graphic_versions')
        expected=deepcopy(original)
        for ref in expected['results']:
            ref['id']=result.id_maps[tables[ref['resource']]][ref['id']]
        self.assertEqual(execution,expected)
        self.assertEqual(execution['operation_id'],original['operation_id'])
        self.assertEqual(target.execute('SELECT state FROM ai_team_runs WHERE id=?',
            (result.id_maps['ai_team_runs'][run['id']],)).fetchone()[0],'imported')
        for table in ('ai_team_operations','graphic_ai_action_receipts','graphic_upload_sessions','ai_team_graphic_uploads'):
            self.assertEqual(target.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')),[])

    def test_deleted_execution_resource_exports_and_imports_explicit_null_identity(self):
        fixture=self.graphics_source()
        _,proposal=fixture.submit(all_resources=True)
        comment=next(ref for ref in proposal['execution']['results'] if ref['resource']=='comment')
        fixture.conn.execute('DELETE FROM project_graphic_comments WHERE id=?',(comment['id'],))
        fixture.conn.commit()
        package=fixture.export()
        exported=package.sections['ai_team_graphic_proposals'][0]['execution']
        detached=next(ref for ref in exported['results'] if ref['resource']=='comment')
        self.assertIsNone(detached['id'])
        self.assertEqual(detached['revision'],comment['revision'])
        # Export does not rewrite the installation's original audit evidence.
        original=json.loads(fixture.conn.execute('SELECT execution FROM ai_team_graphic_proposals').fetchone()[0])
        self.assertEqual(next(ref for ref in original['results'] if ref['resource']=='comment')['id'],comment['id'])
        target=fixture.destination()
        fixture.engine.apply(target,package,project_id='9'*32,folder='DetachedResult')
        saved=json.loads(target.execute('SELECT execution FROM ai_team_graphic_proposals').fetchone()[0])
        self.assertIsNone(next(ref for ref in saved['results'] if ref['resource']=='comment')['id'])
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')),[])

    def test_malformed_execution_and_unknown_authority_are_rejected(self):
        fixture=self.dialogue_source()
        self.finish_dialogue(fixture)
        package=fixture.package()
        mutations=[
            lambda value:value.update(decision='write_anything'),
            lambda value:value.update(outcome='approved'),
            lambda value:value.update(role='coordinator'),
            lambda value:value.update(operation_id='../forged-operation'),
            lambda value:value.update(operation_id=None),
            lambda value:value.update(result_revision=-1),
            lambda value:value.update(confirm_cost=True),
            lambda value:value.update(outcome='skipped'),
            lambda value:value.update(results={}),
            lambda value:value.update(results=[dict(action='create_graphic_task',resource='filesystem',id=None,revision=None)]),
            lambda value:value.update(results=[dict(action='create_graphic_task',resource='task',id=True,revision=None)]),
            lambda value:value.update(results=[dict(action='update_graphic_text',resource='graphic',id='0'*32,revision=1)]),
        ]
        for index,mutation in enumerate(mutations):
            with self.subTest(case=index),self.assertRaises(PackageError):
                path=fixture.rewrite_section(package,'ai_team_proposals',lambda rows:mutation(rows[0]['execution']))
                fixture.f.engine.preview(path)

    def test_v58_cannot_omit_execution_even_when_its_value_is_null(self):
        fixture=self.dialogue_source()
        package=fixture.package()
        self.assertEqual(package.manifest['source']['schema_version'],MIGRATIONS[-1].version)
        with self.assertRaises(PackageError):
            path=fixture.rewrite_section(package,'ai_team_proposals',lambda rows:rows[0].pop('execution'))
            fixture.f.engine.preview(path)

    def v57_archive(self,fixture,package,*,forged=False):
        def older(values):
            package_fixtures.historical_sections(values, 57)
            runs=[json.loads(line) for line in values['data/ai_team_runs.jsonl'].splitlines()]
            runs[0]['state']='awaiting_review'
            fixture.f.change_data(values,'data/ai_team_runs.jsonl',b''.join(json_bytes(row) for row in runs))
            for table in ('ai_team_proposals','ai_team_graphic_proposals'):
                path='data/'+table+'.jsonl'
                rows=[json.loads(line) for line in values[path].splitlines()]
                for row in rows:
                    if not forged:row.pop('execution')
                fixture.f.change_data(values,path,b''.join(json_bytes(row) for row in rows))
        return fixture.f.rewrite(package,older)

    def test_v57_upgrade_adds_null_outcomes_and_seals_old_pending_history(self):
        fixture=self.dialogue_source()
        package=fixture.f.engine.preview(self.v57_archive(fixture,fixture.package()))
        self.assertIsNone(package.sections['ai_team_proposals'][0]['execution'])
        self.assertEqual(package.sections['ai_team_proposals'][0]['state'],'superseded')
        self.assertEqual(package.sections['ai_team_runs'][0]['state'],'imported')
        conn,_=fixture.target(package)
        self.assertIsNone(conn.execute('SELECT execution FROM ai_team_proposals').fetchone()[0])
        self.assertEqual(conn.execute('SELECT state FROM ai_team_runs').fetchone()[0],'imported')
        self.assertIsNone(conn.execute('SELECT target_text FROM translator_editor_entries WHERE unit_id=?',('u10',)).fetchone()[0])
        self.assertEqual(conn.execute('SELECT count(*) FROM ai_team_operations').fetchone()[0],0)

    def test_v57_rejects_injected_autonomous_execution_field(self):
        fixture=self.dialogue_source()
        with self.assertRaises(PackageError):
            fixture.f.engine.preview(self.v57_archive(fixture,fixture.package(),forged=True))


if __name__=='__main__':
    unittest.main()
