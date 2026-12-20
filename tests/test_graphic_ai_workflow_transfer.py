"""Whole-project graphics automation transfer; every imported run is inert."""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import uuid4
import unittest

import test_graphics_packages as graphics_fixture
import test_project_packages as package_fixture
from scriptneko.adapters.graphic_analysis_images import prepare_analysis_images
from scriptneko.adapters.persistence.ai_team import AiTeamRepository
from scriptneko.adapters.persistence.migrations import MIGRATIONS
from scriptneko.adapters.persistence.graphic_ai_workflow import GraphicAiWorkflowRepository
from scriptneko.adapters.persistence.graphic_analysis_cache import GraphicAnalysisCacheRepository
from scriptneko.adapters.persistence.graphic_image_edits import GraphicImageEditsRepository
from scriptneko.domain.ai_team import digest
from scriptneko.domain.graphic_text_analysis import QUALITY_CHECKS, analysis_cache_key, parse_analysis_response
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import Actor
from scriptneko.services.graphic_ai_workflow import defaults
from scriptneko.sdk import ImageInputCapability,ImageEditCapability
from scriptneko.project_packages import PackageError
from scriptneko.project_packages import graphic_ai_workflow as portability
from scriptneko.project_packages.archive import json_bytes


class GraphicAiWorkflowTransferTests(unittest.TestCase):
    setUp=graphics_fixture.GraphicsPackageTests.setUp
    seed_graphic=graphics_fixture.GraphicsPackageTests.seed_graphic
    export=graphics_fixture.GraphicsPackageTests.export
    destination=graphics_fixture.GraphicsPackageTests.destination
    rewrite=package_fixture.ProjectPackagesTests.rewrite
    change_data=package_fixture.ProjectPackagesTests.change_data

    def seed_workflow(self,*,count=1,attempt_count=2,active=False,external_output=False):
        cfg=defaults()|dict(enabled=True,mode='localize')
        for field in ('detector','quality','editor'):
            cfg[field].update(provider='synthetic',model='image-test' if field=='editor' else 'vision-test')
        cap=ImageInputCapability(max_images=10,input_token_bound=16)
        role=dict(provider='synthetic',model='vision-test',version='1.0.0',implementation_hash='f'*64,
                  settings=dict(temperature=0,unexpected_private_setting='do-not-transfer-this-setting'),image_input=cap.public())
        editor={key:role[key] for key in ('provider','version','implementation_hash','settings')}|dict(
            model='image-test',capability='image_edit',image_edit=ImageEditCapability(input_token_bound=16,output_token_bound=16).public(),timeout=60)
        plan=dict(roles={key:deepcopy(role) for key in portability.ROLES},editor=editor,timeout=60)
        context=dict(id=self.project,source_locale='ja',target_locale='pl',engine='synthetic',prompt_mode='custom',
            prompt='Localize this game.',characters=[],story_context='',glossary=[],context_version=0,glossary_revision='0'*64)
        graphics=[];items=[];self.task_ids=[];self.job_ids=[];last_request=None;last_result=None
        for position in range(count):
            graphic,task_id=self.seed_graphic();gid=graphic['id'];self.task_ids.append(task_id)
            self.conn.execute("UPDATE project_graphic_tags SET name=?,name_key=? WHERE name='UI'",('UI-'+str(position),'ui-'+str(position)))
            source=dict(self.conn.execute("SELECT * FROM project_graphic_versions WHERE graphic_id=? AND kind='source'",(gid,)).fetchone())
            localized=dict(self.conn.execute("SELECT * FROM project_graphic_versions WHERE graphic_id=? AND kind='localized'",(gid,)).fetchone())
            frozen=dict(graphic_id=gid,graphic_revision=0,tag_revision=0,current_source_version_id=source['id'],source_sha256=source['sha256'],locale='pl',
                metadata={key:graphic[key] for key in ('name','game_path','description','category','source_text','archived','purged')},
                source={key:source[key] for key in ('width','height','locale')},localization=None)
            graphics.append(frozen)
            data=self.conn.execute('SELECT content FROM project_graphic_blobs WHERE id=?',(source['blob_id'],)).fetchone()[0]
            output=self.conn.execute('SELECT content FROM project_graphic_blobs WHERE id=?',(localized['blob_id'],)).fetchone()[0]
            if external_output:
                import test_project_packages as package_fixture
                output=package_fixture.tiny_png('purple')
            prepared=prepare_analysis_images(bytes(data),cap);quality_prepared=prepare_analysis_images(bytes(output),cap)
            detection=dict(has_text=True,languages=[dict(code='ja',confidence=.98)],fragments=[dict(text='開始',language='ja',tile_index=0,pixel_box=[0,0,1,1],confidence=.98)],confidence=.98,uncertainties=[],quality=None)
            detected=parse_analysis_response(json.dumps(detection),prepared.evidence)
            quality_value=dict(has_text=True,languages=[dict(code='pl',confidence=.98)],fragments=[dict(text='Graj',language='pl',tile_index=0,pixel_box=[0,0,1,1],confidence=.98)],confidence=.98,uncertainties=[],quality={key:True for key in QUALITY_CHECKS}|dict(source_remaining=False))
            checked=parse_analysis_response(json.dumps(quality_value),quality_prepared.evidence,mode='qa',comparison_evidence=prepared.evidence)
            detect_key=analysis_cache_key(source['sha256'],role,preprocessing_evidence=prepared.evidence)
            quality_key=analysis_cache_key(sha256(output).hexdigest(),role,mode='qa',target_locale='pl',source_analysis=detected,
                preprocessing_evidence=quality_prepared.evidence,comparison_evidence=prepared.evidence)
            cache=GraphicAnalysisCacheRepository(self.conn)
            cache.put(self.project,detect_key,source['sha256'],detected,prepared.evidence,1000.)
            cache.put(self.project,quality_key,sha256(output).hexdigest(),checked,quality_prepared.evidence,1000.)
            job_id=uuid4().hex;self.job_ids.append(job_id)
            raw=dict(id=job_id,project_id=self.project,graphic_id=gid,version_id=source['id'],actor_id=1,operation_id=uuid4().hex,
                fingerprint='1'*64,state='ready' if active else 'applied',revision=1,body={},plan=editor,context={},request='private transport excluded',
                input_image=bytes(data),input_sha256=source['sha256'],input_width=source['width'],input_height=source['height'],
                source_version_id=source['id'],graphic_revision=0,raw_output=bytes(output),output_image=bytes(output),
                output_metadata=dict(sha256=sha256(output).hexdigest(),mime='image/png',width=2,height=2,size=len(output)),warnings=[],
                reserved_tokens=100,tokens_used=17,usage_known=1,error_code=None,lease_owner=None,lease_until=None,
                cancel_requested=0,dispatch_started=1,applied_version_id=None if active else localized['id'],created_at=1000.,updated_at=1000.)
            GraphicImageEditsRepository(self.conn).record(raw)
            summary=lambda result:{key:deepcopy(result[key]) for key in portability.SUMMARY_FIELDS}
            result=dict(detect=summary(detected),quality=summary(checked),cache_hit=False,detected_text='開始',image_tokens=17,reason='localized_and_verified')
            if not external_output:result['localized_version_id']=localized['id']
            items.append(dict(project_id=self.project,graphic_id=gid,position=position,source_version_id=source['id'],source_sha256=source['sha256'],
                graphic_revision=0,tag_revision=0,localization_revision=0,stage='quality' if active else 'done',state='pending' if active else 'completed',
                attempt_id=None,analysis_cache_key=detect_key,quality_cache_key=quality_key,image_job_id=job_id,result=result,error_code=None,revision=3,created_at=1000.,updated_at=1000.))
            last_request=dict(system='Strict host analysis contract',user='Exact historical text '+gid,graphic_id=gid,stage='quality',cache_key=quality_key,
                evidence=quality_prepared.evidence,source_analysis=detected,comparison_evidence=prepared.evidence,version_id=job_id)
            last_result=checked
            self.conn.commit()  # fixture writes do not hold a writer across the next service call
        snapshot=dict(context=context,provider_plan=plan,settings_revision=digest(cfg),graphics=graphics,role_order=list(portability.ROLES),prepared_uploads=[])
        run=AiTeam.new_run(self.project,None,Actor(1),snapshot,cfg,dict(channel='internal',workflow='graphics_localization',scope=dict(kind='selected',graphic_ids=[g['graphic_id'] for g in graphics]),cost_approved=True),'paused' if active else 'completed',1000.,kind='graphics')
        run.update(calls_used=attempt_count,tokens_used=attempt_count*23)
        repo=AiTeamRepository(self.conn);repo.insert('ai_team_runs',run);repo.select_graphics(run['id'],[g['graphic_id'] for g in graphics])
        for item in items:GraphicAiWorkflowRepository(self.conn).insert(item|dict(run_id=run['id']))
        for number in range(1,attempt_count+1):
            repo.insert('ai_team_attempts',dict(id=uuid4().hex,run_id=run['id'],role='graphic_quality',round=1,number=number,state='completed',
                request=last_request,response='Exact model reply evidence',results=last_result,usage_tokens=23,token_reservation=100,
                error_code=None,started_at=1000.+number,finished_at=1001.+number))
        self.metadata['_graphics_ai']=cfg
        self.conn.execute('UPDATE projects SET metadata=? WHERE id=?',(json.dumps(self.metadata),self.project));self.conn.commit()
        return run,items

    def test_complete_workflow_roundtrip_preserves_versions_tasks_ocr_and_safe_evidence(self):
        run,items=self.seed_workflow(count=6,attempt_count=22)
        package=self.export();self.assertEqual(package.manifest['source']['schema_version'],MIGRATIONS[-1].version)
        self.assertEqual(len(package.sections[portability.TABLE]),6)
        self.assertNotIn('graphic_analysis_cache',package.sections);self.assertNotIn('graphic_image_edits',package.sections)
        self.assertNotIn('do-not-transfer-this-setting',json.dumps(package.sections))
        target=self.destination();result=self.engine.apply(target,package,project_id='9'*32,folder='WorkflowCopy');maps=result.id_maps
        imported=dict(target.execute('SELECT * FROM ai_team_runs').fetchone())
        self.assertEqual(imported['state'],'imported');self.assertIsNone(imported['lease_owner']);self.assertIsNone(imported['control_request'])
        self.assertFalse(json.loads(imported['settings'])['enabled'])
        self.assertFalse(json.loads(target.execute('SELECT metadata FROM projects').fetchone()[0])['_graphics_ai']['enabled'])
        self.assertEqual(target.execute('SELECT count(*) FROM translator_tasks').fetchone()[0],6)
        self.assertEqual(target.execute('SELECT count(*) FROM task_graphic_links').fetchone()[0],6)
        self.assertEqual(target.execute('SELECT count(*) FROM project_graphic_versions').fetchone()[0],12)
        self.assertEqual(target.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],2)
        self.assertEqual(target.execute('SELECT count(*) FROM ai_team_attempts').fetchone()[0],22)
        self.assertEqual(set(json.loads(imported['source'])['scope']['graphic_ids']),{maps['project_graphics'][item['graphic_id']] for item in items})
        for item in items:
            row=dict(target.execute('SELECT * FROM '+portability.TABLE+' WHERE graphic_id=?',(maps['project_graphics'][item['graphic_id']],)).fetchone())
            saved=json.loads(row['result']);self.assertEqual(row['state'],'completed')
            self.assertIsNone(row['analysis_cache_key']);self.assertIsNone(row['image_job_id'])
            self.assertEqual(saved['localized_version_id'],maps['project_graphic_versions'][item['result']['localized_version_id']])
            self.assertEqual(saved['analysis_history']['detect']['result']['fragments'][0]['text'],'開始')
            self.assertEqual(saved['analysis_history']['quality']['image_reference']['kind'],'project_version')
        request=json.loads(target.execute('SELECT request FROM ai_team_attempts LIMIT 1').fetchone()[0])
        self.assertIn(items[-1]['graphic_id'],request['user'])  # raw exchange is exact; structured refs remap
        self.assertEqual(request['graphic_id'],maps['project_graphics'][items[-1]['graphic_id']])
        self.assertEqual(request['image_reference']['kind'],'project_version')
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_image_edits').fetchone()[0],0)
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_analysis_cache').fetchone()[0],0)
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')),[])

    def test_imported_history_can_be_exported_again_without_restoring_private_jobs(self):
        run,items=self.seed_workflow(active=True,external_output=True);package=self.export();target=self.destination()
        self.engine.apply(target,package,project_id='9'*32,folder='FirstCopy')
        result=self.engine.export(target,'9'*32,self.root/'second-generation.zip',project_root=self.folder,
            recipes={'fixture':__import__('test_project_packages').RECIPE},effective_prompt='Inherited instructions')
        validated=self.engine.preview(result.path)
        historical=validated.sections[portability.TABLE][0]['result']['analysis_history']
        self.assertEqual(historical['detect']['result']['fragments'][0]['text'],'開始')
        self.assertEqual(historical['quality']['image_reference']['kind'],'external_missing')
        self.assertEqual(validated.sections['ai_team_runs'][0]['state'],'imported')
        self.assertIsNone(validated.sections[portability.TABLE][0]['image_job_id'])

    def test_historical_rejection_snapshot_and_filter_round_trip_without_current_status_aliases(self):
        run,_=self.seed_workflow()
        snapshot=deepcopy(run['snapshot'])
        snapshot['graphics'][0]['localization']=dict(revision=0,target_text='',notes='',status='changes_requested',
            current_version_id=None,approved_version_id=None)
        source=deepcopy(run['source']);source['scope']=dict(kind='filtered',filters=dict(status='stale'))
        self.conn.execute('UPDATE ai_team_runs SET snapshot=?,source=? WHERE id=?',
            (json.dumps(snapshot),json.dumps(source),run['id']));self.conn.commit()
        package=self.export();saved=package.sections['ai_team_runs'][0]
        self.assertEqual(saved['snapshot']['graphics'][0]['localization']['status'],'changes_requested')
        self.assertEqual(saved['source']['scope']['filters']['status'],'stale')
        target=self.destination();self.engine.apply(target,package,project_id='9'*32,folder='HistoricalCopy')
        exported=self.engine.export(target,'9'*32,self.root/'historical-status-copy.zip',project_root=self.folder,
            recipes={'fixture':__import__('test_project_packages').RECIPE},effective_prompt='Inherited instructions')
        copied=self.engine.preview(exported.path).sections['ai_team_runs'][0]
        self.assertEqual(copied['snapshot']['graphics'][0]['localization']['status'],'changes_requested')
        self.assertEqual(copied['source']['scope'],source['scope'])

    def test_cleared_derived_cache_does_not_erase_completed_exchange_observations(self):
        self.seed_workflow()
        self.conn.execute('DELETE FROM graphic_analysis_cache');self.conn.commit()
        package=self.export()
        quality=package.sections[portability.TABLE][0]['result']['analysis_history']['quality']
        self.assertEqual(quality['result']['fragments'][0]['text'],'Graj')
        self.assertEqual(quality['image_reference']['kind'],'project_version')

    def test_explicit_retry_rounds_remain_typed_historical_evidence(self):
        self.seed_workflow()
        self.conn.execute('UPDATE ai_team_attempts SET round=2 WHERE number=2');self.conn.commit()
        package=self.export();self.assertEqual(next(row for row in package.sections['ai_team_attempts'] if row['number']==2)['round'],2)

    def test_active_private_output_is_explicit_missing_history_and_import_cannot_resume(self):
        run,items=self.seed_workflow(active=True,external_output=True)
        package=self.export();portable=package.sections[portability.TABLE][0]
        reference=portable['result']['analysis_history']['quality']['image_reference']
        self.assertEqual(reference['kind'],'external_missing');self.assertEqual(reference['source_job_id'],self.job_ids[0])
        target=self.destination();self.engine.apply(target,package,project_id='9'*32,folder='PausedHistory')
        row=dict(target.execute('SELECT * FROM '+portability.TABLE).fetchone())
        self.assertEqual(row['state'],'failed');self.assertEqual(row['error_code'],'imported');self.assertIsNone(row['image_job_id'])
        self.assertEqual(target.execute("SELECT count(*) FROM ai_team_runs WHERE state IN ('queued','running')").fetchone()[0],0)
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_image_edits').fetchone()[0],0)

    def test_changed_source_keeps_historical_analysis_on_the_original_version(self):
        run,items=self.seed_workflow()
        from io import BytesIO
        import test_project_packages as package_fixture
        item=items[0];current=self.service.read(self.actor,self.project,item['graphic_id'])['graphic']
        uploaded=self.service.upload_version(self.actor,self.project,item['graphic_id'],dict(operation_id=uuid4().hex,expected_revision=current['revision'],kind='source',locale='ja'),BytesIO(package_fixture.tiny_png('cyan')),'new-original.png')
        package=self.export();target=self.destination();maps=self.engine.apply(target,package,project_id='9'*32,folder='ChangedSourceHistory').id_maps
        row=dict(target.execute('SELECT * FROM '+portability.TABLE).fetchone())
        self.assertEqual(row['source_version_id'],maps['project_graphic_versions'][item['source_version_id']])
        self.assertNotEqual(row['source_version_id'],maps['project_graphic_versions'][uploaded['version']['id']])
        activity = next(row for row in package.sections['project_graphic_activity']
                        if row['action'] == 'localization_status_updated')
        self.assertEqual(activity['changes'], dict(locale='pl', reason='source_changed',
            changes={'status': {'before': 'approved', 'after': 'todo'}}))
        copied = target.execute("SELECT version_id,changes FROM project_graphic_activity WHERE action='localization_status_updated'").fetchone()
        self.assertEqual(copied['version_id'], maps['project_graphic_versions'][activity['version_id']])
        self.assertEqual(json.loads(copied['changes']), activity['changes'])

    def test_malformed_foreign_reference_executable_cache_and_excessive_scope_are_rejected(self):
        run,items=self.seed_workflow();package=self.export()
        mutations=[lambda sections:sections[portability.TABLE][0].update(image_job_id='e'*32),
                   lambda sections:sections[portability.TABLE][0].update(source_version_id='e'*32),
                   lambda sections:sections[portability.TABLE][0].update(project_id='e'*32),
                   lambda sections:sections[portability.TABLE][0]['result'].update(analysis_history={'detect':{'result':{},'evidence':{},'image_reference':{}}}),
                   lambda sections:sections['ai_team_runs'][0]['snapshot']['provider_plan']['roles']['graphic_detector'].update(settings={'api_key':'not-allowed'}),
                   lambda sections:sections['ai_team_runs'][0]['settings'].update(max_assets=101),
                   lambda sections:sections['ai_team_attempts'][0].update(number=301),
                   lambda sections:sections['ai_team_attempts'][0]['request'].update(graphic_id=[]),
                   lambda sections:sections[portability.TABLE][0]['result']['analysis_history']['detect']['image_reference'].update(kind='image_job'),
                   lambda sections:sections[portability.TABLE][0]['result'].update(detected_text='x'*20001)]
        from scriptneko.project_packages import ai_team
        for mutate in mutations:
            sections=deepcopy(package.sections);mutate(sections)
            with self.subTest(mutation=mutate),self.assertRaises(PackageError):
                ai_team.validate_sections(sections,package.manifest['source'])

    def historical_archive(self, package, *, source_schema=59, old_source='en'):
        """Produce a real checksummed archive at the explicit schema boundary."""
        def change(values):
            manifest = json.loads(values['manifest.json'])
            metadata = json.loads(values['data/project.json'])
            metadata['_graphics_ai']['source_locale'] = old_source
            self.change_data(values, 'data/project.json', json_bytes(metadata))
            path = manifest['sections']['ai_team_runs']['path']
            rows = [json.loads(line) for line in values[path].splitlines()]
            for run in rows:
                run['settings']['source_locale'] = old_source
                run['snapshot']['context']['source_locale'] = 'ja'
                run['snapshot']['settings_revision'] = digest(run['settings'])
            self.change_data(values, path, b''.join(json_bytes(row) for row in rows))
            package_fixture.historical_sections(values, source_schema)
        return self.rewrite(package, change)

    def test_v59_archive_adopts_actual_historical_source_and_current_project_pair(self):
        run, _ = self.seed_workflow(active=True)
        raw_user = json.dumps(dict(context=dict(source_locale='ja'), expected_language='en'))
        self.conn.execute("UPDATE ai_team_attempts SET request=json_set(request,'$.user',?)", (raw_user,))
        self.conn.commit()
        current = self.export()
        upgraded = self.engine.preview(self.historical_archive(current))
        imported_run = upgraded.sections['ai_team_runs'][0]
        self.assertEqual(upgraded.metadata['source_locale'], 'ja')
        self.assertNotIn('source_locale', upgraded.metadata['_graphics_ai'])
        self.assertNotIn('source_locale', imported_run['settings'])
        self.assertEqual(imported_run['snapshot']['context']['source_locale'], 'en')
        self.assertEqual(imported_run['snapshot']['context']['target_locale'], 'pl')
        self.assertEqual(imported_run['snapshot']['settings_revision'], digest(imported_run['settings']))
        self.assertEqual(imported_run['state'], 'imported')
        self.assertEqual(upgraded.sections[portability.TABLE][0]['state'], 'failed')
        self.assertEqual(upgraded.sections[portability.TABLE][0]['error_code'], 'imported')
        self.assertEqual([row['request']['user'] for row in upgraded.sections['ai_team_attempts']], [raw_user]*2)
        self.assertEqual([row['response'] for row in upgraded.sections['ai_team_attempts']], ['Exact model reply evidence']*2)
        target = self.destination()
        self.engine.apply(target, upgraded, project_id='9'*32, folder='Adopted59')
        adopted = dict(target.execute('SELECT * FROM ai_team_runs').fetchone())
        self.assertEqual(adopted['state'], 'imported')
        self.assertEqual(json.loads(adopted['snapshot'])['context']['source_locale'], 'en')
        self.assertEqual(target.execute('SELECT count(*) FROM graphic_image_edits').fetchone()[0], 0)
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])
        second = self.engine.export(target, '9'*32, self.root/'adopted60.zip', project_root=self.folder,
            recipes={'fixture':package_fixture.RECIPE}, effective_prompt='Inherited instructions')
        reexported = self.engine.preview(second.path)
        self.assertEqual(reexported.manifest['source']['schema_version'], MIGRATIONS[-1].version)
        self.assertNotIn('source_locale', reexported.sections['ai_team_runs'][0]['settings'])
        self.assertEqual(reexported.sections['ai_team_runs'][0]['snapshot']['context']['source_locale'], 'en')

    def test_old_source_setting_is_accepted_only_at_explicit_v59_archive_boundary(self):
        self.seed_workflow();current = self.export()
        for schema, source in ((60,'en'), (59,'../invalid'), (59,[])):
            with self.subTest(schema=schema, source=source), self.assertRaises(PackageError):
                self.engine.preview(self.historical_archive(current, source_schema=schema, old_source=source))

    def test_v59_archive_upgrade_rejects_malformed_rows_and_boolean_revisions(self):
        self.seed_workflow(active=True);current = self.export()
        old = deepcopy(current.sections)
        old['ai_team_runs'][0]['settings']['source_locale'] = 'en'
        mutations = [lambda value:value['ai_team_runs'].__setitem__(0, []),
            lambda value:value['ai_team_runs'][0].update(revision=True),
            lambda value:value[portability.TABLE].__setitem__(0, []),
            lambda value:value[portability.TABLE][0].update(revision=True)]
        for mutate in mutations:
            data = deepcopy(old);mutate(data)
            with self.subTest(mutation=mutate), self.assertRaises(PackageError):
                portability.upgrade_archived_sections(data, 59)

    def test_prior_v56_and_v57_archive_upgrades_chain_without_graphics_authority(self):
        import test_ai_team_coordinator_transfer as coordinator_fixtures
        import test_ai_team_autonomous_transfer as autonomous_fixtures
        from types import SimpleNamespace
        for schema in (56, 57):
            with self.subTest(schema=schema):
                if schema == 56:
                    owner = coordinator_fixtures.CoordinatorTransferTests();owner.setUp()
                    self.addCleanup(owner.doCleanups)
                    source = owner.f
                    _, old_path = owner.archive_shape(schema)
                else:
                    owner = autonomous_fixtures.AutonomousTransferTests()
                    self.addCleanup(owner.doCleanups)
                    source = owner.dialogue_source()
                    old_path = owner.v57_archive(source, source.package())
                # Historical archives did not include not-yet-introduced empty
                # sections. Produce the actual versioned inventory explicitly.
                def boundary(values):
                    package_fixture.historical_sections(values, schema)
                path = source.f.rewrite(SimpleNamespace(path=old_path), boundary)
                upgraded = source.f.engine.preview(path)
                self.assertEqual(upgraded.sections[portability.TABLE], [])
                self.assertIsNone(upgraded.sections['ai_team_proposals'][0]['execution'])
                self.assertEqual(upgraded.sections['ai_team_attempts'][0]['response'], '10::Proposed text')
                target, _ = source.target(upgraded)
                self.assertEqual(target.execute('SELECT state FROM ai_team_runs').fetchone()[0], 'imported')
                self.assertEqual(target.execute('SELECT count(*) FROM graphic_image_edits').fetchone()[0], 0)
                self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])


if __name__=='__main__':unittest.main()
