"""Typed graphics AI histories round-trip; grants and private staging never do."""
from functools import partial
from io import BytesIO
import json
import unittest
from uuid import uuid4

import test_graphics_packages as graphic_fixture
import test_project_packages as package_fixture
from scriptneko.adapters.persistence.ai_team import AiTeamWork
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import Actor,EditError
from scriptneko.services.graphic_actions import GraphicsActions
from scriptneko.services.graphic_uploads import GraphicsUploads


class GraphicsTeamTransferTests(unittest.TestCase):
    setUp=graphic_fixture.GraphicsPackageTests.setUp
    seed_graphic=graphic_fixture.GraphicsPackageTests.seed_graphic
    export=graphic_fixture.GraphicsPackageTests.export
    destination=graphic_fixture.GraphicsPackageTests.destination

    def submit(self,*,prepared=False,all_resources=False):
        graphic,_=self.seed_graphic();self.gid=graphic['id']
        self.uploads=GraphicsUploads(self.service);actions=GraphicsActions(self.service,self.uploads)
        self.team=AiTeam(partial(AiTeamWork,self.database),None,None,None,self.service.tasks_service,graphics_actions=actions)
        evidence=actions.snapshot(Actor(1),self.project,self.gid)
        args=dict(graphic_id=self.gid,locale=evidence['locale'],expected_revision=evidence['localization']['revision'],
            expected_graphic_revision=evidence['graphic_revision'],expected_source_version_id=evidence['current_source_version_id'],target_text='Rozpocznij grę')
        intended=[dict(name='update_graphic_text',arguments=args)]
        if all_resources:
            intended.extend([
                dict(name='add_graphic_comment',arguments=dict(graphic_id=self.gid,body='Autonomous image review')),
                dict(name='create_graphic_tag',arguments=dict(name='AI checked',color='purple')),
                dict(name='create_graphic_task',arguments=dict(graphic_id=self.gid,
                    task=dict(title='Confirm localized image',category='other',assign_everyone=True)))])
        uploads=[]
        if prepared:
            staged=self.uploads.stage(Actor(1),self.project,dict(operation_id=uuid4().hex),BytesIO(package_fixture.tiny_png('purple')),'prepared.png')
            uploads=[dict(graphic_id=self.gid,upload_id=staged['upload_id'])]
            intended.append(dict(name='upload_graphic_version',arguments=dict(graphic_id=self.gid,upload_id=staged['upload_id'],
                expected_revision=evidence['graphic_revision'],kind='localized',locale=evidence['locale'],source_version_id=evidence['current_source_version_id'])))
        run=self.team.external_submit(Actor(1),self.project,dict(kind='graphics',role='proofreader',operation_id=uuid4().hex,
            graphic_uploads=uploads,proposals=[dict(graphic_id=self.gid,expected_snapshot_digest=evidence['digest'],actions=intended,
                rationale='Use consistent localized menu wording.',issues=[],verdict='revise')]))['run']
        proposal=self.team.read(1,self.project,run['id'])['proposals'][0]
        self.team.task(1,self.project,proposal['id'],dict(operation_id=uuid4().hex))
        return run,proposal

    def test_graphic_references_task_origins_and_proposals_remap_and_never_resume(self):
        run,proposal=self.submit();package=self.export();target=self.destination();maps=self.engine.apply(target,package,project_id='9'*32,folder='TeamGraphics').id_maps
        imported=dict(target.execute('SELECT * FROM ai_team_runs').fetchone());saved=json.loads(imported['snapshot']);row=dict(target.execute('SELECT * FROM ai_team_graphic_proposals').fetchone())
        self.assertEqual(imported['kind'],'graphics');self.assertIsNone(imported['document_id']);self.assertEqual(imported['state'],'imported');self.assertEqual(row['state'],'accepted')
        self.assertEqual(json.loads(row['execution'])['outcome'],'applied')
        self.assertEqual(saved['graphics'][0]['graphic_id'],maps['project_graphics'][self.gid]);self.assertEqual(row['graphic_id'],maps['project_graphics'][self.gid])
        self.assertEqual(json.loads(row['actions'])[0]['arguments']['expected_source_version_id'],maps['project_graphic_versions'][proposal['evidence']['current_source_version_id']])
        origin=target.execute('SELECT proposal_id FROM ai_team_graphic_task_origins').fetchone();self.assertEqual(origin['proposal_id'],row['id'])
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')),[])
        self.assertEqual(target.execute('SELECT count(*) FROM ai_team_operations').fetchone()[0],0)
        self.assertEqual(target.execute('SELECT count(*) FROM ai_team_graphic_uploads').fetchone()[0],0)
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_ai_action_receipts').fetchone()[0],0)
        self.assertEqual(len(package.sections['ai_team_run_graphics']),1)
        self.assertEqual(run['kind'],'graphics')

    def test_published_prepared_version_transfers_without_private_upload_grants(self):
        _,proposal=self.submit(prepared=True);package=self.export()
        self.assertNotIn('graphic_upload_sessions',package.sections);self.assertNotIn('ai_team_graphic_uploads',package.sections)
        exported=package.sections['ai_team_runs'][0]['snapshot']['prepared_uploads'][0]
        self.assertIn(exported['sha256'],{row['sha256'] for row in package.sections['project_graphic_blobs']})
        self.assertEqual(proposal['execution']['outcome'],'applied')
        published=next(row for row in package.sections['project_graphic_versions'] if row['filename']=='prepared.png')
        self.assertEqual(published['kind'],'localized')
        target=self.destination();self.engine.apply(target,package,project_id='9'*32,folder='PreparedHistory')
        self.assertEqual(target.execute('SELECT state FROM ai_team_graphic_proposals').fetchone()[0],'accepted')
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_upload_sessions').fetchone()[0],0)
        self.assertEqual(target.execute('SELECT count(*) FROM ai_team_graphic_uploads').fetchone()[0],0)
        self.assertEqual(len(json.loads(target.execute('SELECT snapshot FROM ai_team_runs').fetchone()[0])['prepared_uploads']),1)
        self.assertEqual(proposal['prepared_upload']['filename'],'prepared.png')
