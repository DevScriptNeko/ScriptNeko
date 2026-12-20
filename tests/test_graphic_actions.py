"""Offline canonical action, staging, MCP authority and atomic bundle checks."""
from base64 import b64encode,b64decode
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
import test_project_graphics as graphics_fixture
from scriptneko.adapters.persistence.graphics_ai_operations_schema import graphics_ai_operations
from scriptneko.adapters.persistence.mcp_mutation_work import guarded_work
from scriptneko.adapters.provider_images import prepare_provider_image
from scriptneko.domain.graphic_actions import ACTION_SCHEMAS,validate
from scriptneko.services.edits import EditError
from scriptneko.services.graphic_actions import GraphicsActions
from scriptneko.services.graphic_uploads import GraphicsUploads,CHUNK_BYTES,SESSION_SECONDS,COMPLETED_SECONDS
from scriptneko.services.mcp_graphics import McpGraphics
from scriptneko.services.mcp_workspace import MCPWorkspaceError
from scriptneko.services.project_graphics import ProjectGraphics


class ImageEditorFixture:
    """Capability preparation only; no provider dispatch/network method."""
    def prepare(self,provider,model):
        return dict(provider=provider,model=model,timeout=120.,image_edit=dict(
            max_bytes=33554432,max_edge=8192,max_pixels=16000000,input_token_bound=256,output_token_bound=1024))

    def check(self,plan):
        return {}

    def describe(self):
        return [dict(id='fixture',model_default='image-fake')]


class GraphicActionsTests(fixture.AppTestCase):
    def setUp(self):
        graphics_fixture.GraphicsTests.setUp(self)
        with self.service.work(write=True) as work:
            if not work.connection.execute("SELECT 1 FROM sqlite_master WHERE name='graphic_upload_sessions'").fetchone():
                graphics_ai_operations(work.connection,None)
            work.commit()
        self.clock=1000.
        self.uploads=GraphicsUploads(self.service,clock=lambda:self.clock)
        self.actions=GraphicsActions(self.service,self.uploads)
        self.created=graphics_fixture.GraphicsTests.create(self)
        self.gid=self.created['graphic']['id'];self.vid=self.created['version']['id']
        self.principal=SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read','scriptneko:write'))
        self.mcp=McpGraphics(self.service,lambda *_:self.service,lambda value:value,prepare_image=prepare_provider_image,uploads=self.uploads,actions=self.actions)

    def current(self):
        return self.service.read(self.admin,self.project,self.gid)['graphic']

    def stage(self,data=None,actor=None):
        data=self.blue if data is None else data;actor=actor or self.admin
        body=dict(operation_id=uuid4().hex,filename='translated.png',total_bytes=len(data),sha256=sha256(data).hexdigest())
        result=self.uploads.begin(actor,self.project,body);uid=result['upload_id']
        for offset in range(0,len(data),CHUNK_BYTES):
            self.uploads.chunk(actor,self.project,uid,dict(offset=offset,data=b64encode(data[offset:offset+CHUNK_BYTES]).decode('ascii')))
        self.uploads.prepare(actor,self.project,uid)
        return uid

    def upload_action(self,uid):
        asset=self.current()
        return dict(name='upload_graphic_version',arguments=dict(graphic_id=self.gid,upload_id=uid,
            expected_revision=asset['revision'],kind='localized',locale='pl',source_version_id=asset['current_source_version_id']))

    def test_batch_metadata_localization_tags_comment_and_task_are_atomic_and_replayable(self):
        asset=self.current();snapshot=self.actions.snapshot(self.admin,self.project,self.gid)
        tag=self.actions.apply(self.admin,self.project,dict(name='create_graphic_tag',arguments=dict(name='Menu',color='purple')),uuid4().hex)['tag']
        snapshot=self.actions.snapshot(self.admin,self.project,self.gid)
        actions=[
            dict(name='update_graphic_metadata',arguments=dict(graphic_id=self.gid,expected_revision=asset['revision'],changes=dict(description='Button localization'))),
            dict(name='update_graphic_text',arguments=dict(graphic_id=self.gid,locale='pl',expected_revision=0,expected_graphic_revision=asset['revision'],expected_source_version_id=self.vid,target_text='Rozpocznij grę',notes='Keep dimensions')),
            dict(name='assign_graphic_tags',arguments=dict(graphic_id=self.gid,expected_revision=0,tag_ids=[tag['id']])),
            dict(name='add_graphic_comment',arguments=dict(graphic_id=self.gid,version_id=self.vid,body='Review @fixture-member')),
            dict(name='create_graphic_task',arguments=dict(graphic_id=self.gid,version_id=self.vid,task=dict(title='Check the menu',category='proofreading'))),
        ]
        op=uuid4().hex
        with self.service.work(write=True) as work:
            result=self.actions.apply_batch_in_work(work,self.admin,self.project,actions,op,snapshots=[snapshot]);work.commit()
        with self.service.work(write=True) as work:
            self.assertEqual(self.actions.apply_batch_in_work(work,self.admin,self.project,actions,op,snapshots=[snapshot]),result);work.commit()
        current=self.current();self.assertEqual(current['localization']['target_text'],'Rozpocznij grę');self.assertEqual(current['tags'][0]['id'],tag['id'])
        self.assertEqual(self.service.comments(self.admin,self.project,self.gid)['total'],1)
        self.assertEqual(len(self.service.task_links(self.admin,self.project,self.gid)['tasks']),1)
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],1)
        fixture.set_project_features('Fixture',allow_graphics=False)
        with self.assertRaises(EditError):
            with self.service.work(write=True) as work:self.actions.apply_batch_in_work(work,self.admin,self.project,actions,op,snapshots=[snapshot])

    def test_bundle_rejects_stale_original_expected_values_and_rolls_back_late_failure(self):
        snapshot=self.actions.snapshot(self.admin,self.project,self.gid)
        initial=self.current()['revision'];op=uuid4().hex
        actions=[dict(name='add_graphic_comment',arguments=dict(graphic_id=self.gid,body='Must roll back')),
            dict(name='update_graphic_metadata',arguments=dict(graphic_id=self.gid,expected_revision=initial,changes=dict(game_path='../unsafe.png')))]
        with self.assertRaises(EditError):
            with self.service.work(write=True) as work:self.actions.apply_batch_in_work(work,self.admin,self.project,actions,op,snapshots=[snapshot])
        self.assertEqual(self.service.comments(self.admin,self.project,self.gid)['total'],0)
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_ai_action_receipts WHERE operation_id=?',(op,)).fetchone()[0],0)
        actions[1]['arguments']['expected_revision']=initial+1
        with self.assertRaises(EditError) as error:
            with self.service.work(write=True) as work:self.actions.apply_batch_in_work(work,self.admin,self.project,actions,op,snapshots=[snapshot])
        self.assertEqual(error.exception.code,'conflict')

    def test_snapshot_detects_comment_edits_and_new_comments_outside_latest_ten(self):
        comments=[]
        for index in range(12):
            comments.append(self.service.add_comment(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,body=str(index)))['comment'])
        snapshot=self.actions.snapshot(self.admin,self.project,self.gid)
        self.assertEqual(len(snapshot['comments']),10);self.assertEqual(snapshot['comments_total'],12)
        self.service.edit_comment(self.admin,self.project,self.gid,comments[0]['id'],dict(operation_id=uuid4().hex,expected_revision=0,body='Changed old comment'))
        with self.assertRaises(EditError) as error:
            with self.service.work() as work:self.actions.check_snapshot_in_work(work,self.admin,self.project,snapshot)
        self.assertEqual(error.exception.code,'conflict')

    def test_upload_chunks_private_hash_verified_replayable_and_bound(self):
        data=self.blue+b'\0'*(CHUNK_BYTES+20)
        body=dict(operation_id=uuid4().hex,filename='menu.png',total_bytes=len(data),sha256=sha256(data).hexdigest())
        started=self.uploads.begin(self.admin,self.project,body);uid=started['upload_id']
        self.assertEqual(self.uploads.begin(self.admin,self.project,body),started)
        first=dict(offset=0,data=b64encode(data[:CHUNK_BYTES]).decode('ascii'))
        saved=self.uploads.chunk(self.admin,self.project,uid,first)
        self.assertEqual(self.uploads.chunk(self.admin,self.project,uid,first),saved)
        for actor,command,code in ((self.member,first,'not_found'),(self.admin,dict(offset=1,data=first['data']),'conflict'),(self.admin,dict(offset=0,data=b64encode(b'x'*CHUNK_BYTES).decode('ascii')),'operation_conflict')):
            with self.assertRaises(EditError) as error:self.uploads.chunk(actor,self.project,uid,command)
            self.assertEqual(error.exception.code,code)
        self.uploads.chunk(self.admin,self.project,uid,dict(offset=CHUNK_BYTES,data=b64encode(data[CHUNK_BYTES:]).decode('ascii')))
        prepared=self.uploads.prepare(self.admin,self.project,uid);self.assertEqual(prepared.content,data)
        with self.assertRaises(EditError):self.uploads.begin(self.admin,self.project,dict(body,operation_id=uuid4().hex,filename='../bad.png'))
        with self.assertRaises(EditError):self.uploads.begin(self.admin,self.project,dict(body,operation_id=uuid4().hex,total_bytes=33554433))
        for data,name in ((b'<svg onload="evil">','fake.png'),(self.red,'fake.jpg')):
            result=self.uploads.begin(self.admin,self.project,dict(operation_id=uuid4().hex,filename=name,total_bytes=len(data),sha256=sha256(data).hexdigest()))
            self.uploads.chunk(self.admin,self.project,result['upload_id'],dict(offset=0,data=b64encode(data).decode('ascii')))
            with self.assertRaises(EditError):self.uploads.prepare(self.admin,self.project,result['upload_id'])

    def test_upload_apply_consumes_chunks_without_duplicate_blobs_and_durable_replay_after_expiry(self):
        uid=self.stage(self.red);action=self.upload_action(uid);op=uuid4().hex
        result=self.actions.apply(self.admin,self.project,action,op)
        self.assertEqual(result['version']['sha256'],sha256(self.red).hexdigest())
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_upload_chunks').fetchone()[0],0)
        self.clock+=COMPLETED_SECONDS+1
        self.stage()  # runs expiry cleanup
        self.assertEqual(self.actions.apply(self.admin,self.project,action,op),result)
        with self.assertRaises(EditError) as error:self.actions.apply(self.admin,self.project,dict(action,arguments=dict(action['arguments'],locale='de')),op)
        self.assertEqual(error.exception.code,'operation_conflict')

    def test_mcp_complete_catalog_schema_upload_mutations_and_original_download(self):
        for item in self.mcp.tools:
            Draft202012Validator.check_schema(item['inputSchema'])
            if 'outputSchema' in item:Draft202012Validator.check_schema(item['outputSchema'])
        uid=self.stage();action=self.upload_action(uid);args=action['arguments']|dict(project_id=self.project,operation_id=uuid4().hex)
        result=self.mcp.invoke(action['name'],args,self.principal)
        spec=next(item for item in self.mcp.tools if item['name']==action['name'])
        Draft202012Validator(spec['outputSchema']).validate(result)
        self.assertEqual(self.mcp.invoke(action['name'],args,self.principal),result)
        image=self.mcp.invoke('get_graphic_image_chunk',dict(project_id=self.project,graphic_id=self.gid,version_id=result['version_id'],offset=0),self.principal)
        self.assertEqual(b64decode(image['data']),self.blue);self.assertIsNone(image['next_offset'])
        self.assertNotIn('_snapshot',json.dumps(self.mcp.invoke('get_graphic',dict(project_id=self.project,graphic_id=self.gid),self.principal)))
        for name in ('list_graphic_versions','list_graphic_comments','list_graphic_activity','list_graphic_tasks'):
            self.assertEqual(self.mcp.invoke(name,dict(project_id=self.project,graphic_id=self.gid),self.principal)['graphic_id'],self.gid)
        comment=self.mcp.invoke('add_graphic_comment',dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,body='Test review'),self.principal)
        self.mcp.invoke('edit_graphic_comment',dict(project_id=self.project,graphic_id=self.gid,comment_id=comment['comment_id'],expected_revision=0,operation_id=uuid4().hex,body='Edited review'),self.principal)
        self.assertEqual(self.mcp.invoke('list_graphic_comments',dict(project_id=self.project,graphic_id=self.gid),self.principal)['comments'][0]['revision'],1)
        self.assertEqual(self.mcp.invoke('get_graphic_comment',dict(project_id=self.project,graphic_id=self.gid,comment_id=comment['comment_id']),self.principal)['comment']['body'],'Edited review')
        version=self.mcp.invoke('get_graphic_version',dict(project_id=self.project,graphic_id=self.gid,version_id=result['version_id']),self.principal)['version']
        self.assertEqual(version['review_state'],'draft')
        event=self.mcp.invoke('list_graphic_activity',dict(project_id=self.project,graphic_id=self.gid,limit=1),self.principal)['activity'][0]
        self.assertIsInstance(self.mcp.invoke('get_graphic_activity_event',dict(project_id=self.project,graphic_id=self.gid,event_id=event['id']),self.principal)['event']['changes'],dict)
        self.assertEqual(self.mcp.invoke('get_graphic_localization',dict(project_id=self.project,graphic_id=self.gid),self.principal)['metadata']['source_text'],'Start game')

    def test_mcp_rechecks_oauth_commit_and_expired_deadline_on_receipt_replay(self):
        denied=False;checks=[]
        def auth(work,principal,pid,**kwargs):
            checks.append(1)
            if denied:raise MCPWorkspaceError('forbidden')
        oauth=SimpleNamespace(authorize_in_work=auth)
        def factory(principal,pid,deadline):
            return ProjectGraphics(guarded_work(self.service.work,oauth,principal,pid,deadline=deadline),self.service.images,self.service.tasks_service)
        mcp=McpGraphics(self.service,factory,lambda value:value,prepare_image=prepare_provider_image,uploads=self.uploads,actions=self.actions)
        body=dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,body='Exactly once')
        saved=mcp.invoke('add_graphic_comment',body,self.principal)
        self.assertEqual(mcp.invoke('add_graphic_comment',body,self.principal),saved)
        self.assertEqual(len(checks),4)
        denied=True
        with self.assertRaises(MCPWorkspaceError):mcp.invoke('add_graphic_comment',body,self.principal)
        denied=False
        with patch('scriptneko.services.mcp_graphics.monotonic',return_value=100.),self.assertRaises(MCPWorkspaceError) as error:
            mcp.invoke('add_graphic_comment',body,self.principal,deadline=50.)
        self.assertEqual(error.exception.code,'timeout')
        self.assertEqual(self.service.comments(self.admin,self.project,self.gid)['total'],1)

    def test_mcp_review_roles_archive_restore_and_confirmed_purge_use_canonical_history(self):
        uid=self.stage();action=self.upload_action(uid)
        result=self.actions.apply(self.admin,self.project,action,uuid4().hex)
        version=result['version']
        member=SimpleNamespace(user_id=2,project_ids=(self.project,),scopes=self.principal.scopes)
        args=dict(project_id=self.project,graphic_id=self.gid,version_id=version['id'],operation_id=uuid4().hex,
            expected_revision=0,expected_source_version_id=self.vid,state='in_review')
        submitted=self.mcp.invoke('review_graphic_version',args,member)
        args.update(operation_id=uuid4().hex,expected_revision=submitted['review_revision'],state='approved')
        with self.assertRaises(MCPWorkspaceError) as error:self.mcp.invoke('review_graphic_version',args,member)
        self.assertEqual(error.exception.code,'forbidden')
        self.mcp.invoke('review_graphic_version',args,self.principal)
        self.assertEqual(self.current()['localization']['approved_version_id'],version['id'])
        original=self.service.image(self.admin,self.project,self.gid,self.vid,'download')[0]
        self.assertEqual(original,self.red)
        for archived in (True,False,True):
            current=self.current()
            self.mcp.invoke('archive_graphic',dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,expected_revision=current['revision'],archived=archived),self.principal)
            self.assertEqual(self.current()['archived'],archived)
        current=self.current();body=dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,expected_revision=current['revision'],confirm=True)
        with self.assertRaises(MCPWorkspaceError):self.mcp.invoke('purge_graphic',body,member)
        self.mcp.invoke('purge_graphic',body,self.principal)
        self.assertTrue(self.current()['purged'])
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],0)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_reviews').fetchone()[0],2)

    def test_mcp_status_uses_full_current_review_cas_and_cannot_approve_missing_image(self):
        current=self.current()
        args=dict(project_id=self.project,operation_id=uuid4().hex,graphic_id=self.gid,locale='pl',
            expected_revision=0,expected_graphic_revision=current['revision'],expected_source_version_id=self.vid,
            expected_version_id=None,expected_review_revision=None,status='todo')
        first=self.mcp.invoke('update_graphic_text',args,self.principal)
        self.assertEqual(self.current()['localization']['status'],'todo')
        self.assertEqual(self.mcp.invoke('update_graphic_text',args,self.principal),first)
        changed=args|dict(operation_id=uuid4().hex,status='approved',expected_revision=first['revision'])
        with self.assertRaises(MCPWorkspaceError):self.mcp.invoke('update_graphic_text',changed,self.principal)
        self.assertEqual(self.current()['localization']['status'],'todo')
        stale=args|dict(operation_id=uuid4().hex,status='in_progress')
        with self.assertRaises(MCPWorkspaceError):self.mcp.invoke('update_graphic_text',stale,self.principal)
        read=self.mcp.invoke('get_graphic_localization',dict(project_id=self.project,graphic_id=self.gid,locale='pl'),self.principal)
        self.assertIsNone(read['localization']['current_review_revision'])

    def test_staging_expiry_cancellation_and_reserved_capacity_are_bounded(self):
        body=dict(operation_id=uuid4().hex,filename='reserved.png',total_bytes=33554432,sha256='0'*64)
        sessions=[self.uploads.begin(self.admin,self.project,dict(body,operation_id=uuid4().hex)) for _ in range(4)]
        with self.assertRaises(EditError) as error:self.uploads.begin(self.admin,self.project,dict(body,operation_id=uuid4().hex))
        self.assertEqual(error.exception.code,'too_large')
        self.uploads.cancel(self.admin,self.project,sessions[0]['upload_id'])
        self.uploads.begin(self.admin,self.project,dict(body,operation_id=uuid4().hex))
        self.clock+=SESSION_SECONDS+1
        with self.assertRaises(EditError) as error:self.uploads.status(self.admin,self.project,sessions[1]['upload_id'])
        self.assertEqual(error.exception.code,'not_found')
        self.uploads.begin(self.admin,self.project,dict(body,operation_id=uuid4().hex))
        with self.service.work() as work:
            self.assertEqual(dict(work.connection.execute('SELECT state,count(*) FROM graphic_upload_sessions GROUP BY state')),
                dict(receiving=1,cancelled=1))
            self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_upload_chunks').fetchone()[0],0)
        self.assertEqual(self.uploads.status(self.admin,self.project,sessions[0]['upload_id'])['state'],'cancelled')
        self.clock+=COMPLETED_SECONDS+1
        self.uploads.begin(self.admin,self.project,dict(body,operation_id=uuid4().hex))
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_upload_sessions').fetchone()[0],1)

    def test_same_owner_active_team_pin_survives_expiry_then_retains_one_day_after_terminal(self):
        upload_id=self.stage();run_id=uuid4().hex
        with self.service.work(write=True) as work:
            # A paused disposable run exercises retention only, never dispatch.
            work.connection.execute('''INSERT INTO ai_team_runs(id,project_id,kind,document_id,actor_id,state,snapshot,settings,source,created_at,updated_at)
                VALUES (?,?,'graphics',NULL,1,'paused','{}','{}','{}',?,?)''',(run_id,self.project,self.clock,self.clock))
            work.connection.execute('INSERT INTO ai_team_graphic_uploads(run_id,graphic_id,upload_id) VALUES (?,?,?)',(run_id,self.gid,upload_id));work.commit()
        self.clock+=COMPLETED_SECONDS*3
        status=self.uploads.status(self.admin,self.project,upload_id)
        self.assertTrue(status['pinned']);self.assertEqual(status['state'],'ready')
        self.stage()  # cleanup must retain the pinned bytes
        self.assertEqual(self.uploads.prepare(self.admin,self.project,upload_id).content,self.blue)
        with self.service.work(write=True) as work:
            work.connection.execute("UPDATE ai_team_runs SET state='failed' WHERE id=?",(run_id,))
            self.uploads.release_run_in_work(work,self.project,run_id);work.commit()
        self.assertFalse(self.uploads.status(self.admin,self.project,upload_id)['pinned'])
        self.clock+=COMPLETED_SECONDS-1
        self.assertEqual(self.uploads.status(self.admin,self.project,upload_id)['state'],'ready')
        self.clock+=2
        with self.assertRaises(EditError):self.uploads.status(self.admin,self.project,upload_id)
        self.stage()
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM ai_team_graphic_uploads WHERE run_id=?',(run_id,)).fetchone()[0],0)

    def test_foreign_owner_team_binding_does_not_pin_private_upload_and_cancel_invalidates_pin(self):
        upload_id=self.stage();run_id=uuid4().hex
        with self.service.work(write=True) as work:
            work.connection.execute('''INSERT INTO ai_team_runs(id,project_id,kind,document_id,actor_id,state,snapshot,settings,source,created_at,updated_at)
                VALUES (?,?,'graphics',NULL,2,'paused','{}','{}','{}',?,?)''',(run_id,self.project,self.clock,self.clock))
            work.connection.execute('INSERT INTO ai_team_graphic_uploads(run_id,graphic_id,upload_id) VALUES (?,?,?)',(run_id,self.gid,upload_id));work.commit()
        self.assertFalse(self.uploads.status(self.admin,self.project,upload_id)['pinned'])
        with self.service.work(write=True) as work:
            work.connection.execute('UPDATE ai_team_runs SET actor_id=1 WHERE id=?',(run_id,));work.commit()
        self.clock+=COMPLETED_SECONDS*3
        self.assertTrue(self.uploads.status(self.admin,self.project,upload_id)['pinned'])
        cancelled=self.uploads.cancel(self.admin,self.project,upload_id)
        self.assertFalse(cancelled['pinned']);self.assertEqual(cancelled['state'],'cancelled')
        with self.assertRaises(EditError):self.uploads.prepare(self.admin,self.project,upload_id)

    def preview_binding(self):
        uid=self.stage();image=self.uploads.prepare(self.admin,self.project,uid)
        action=self.upload_action(uid);snapshot=self.actions.snapshot(self.admin,self.project,self.gid)
        run_id=uuid4().hex
        evidence=dict(graphic_id=self.gid,**{key:getattr(image,key) for key in ('upload_id','filename','sha256','mime','width','height','size')})
        with self.service.work(write=True) as work:
            work.connection.execute('''INSERT INTO ai_team_runs(id,project_id,kind,document_id,actor_id,state,snapshot,settings,source,created_at,updated_at)
                VALUES (?,?,'graphics',NULL,1,'paused',?,'{}','{}',?,?)''',
                (run_id,self.project,json.dumps(dict(prepared_uploads=[evidence])),self.clock,self.clock))
            work.connection.execute('INSERT INTO ai_team_graphic_uploads(run_id,graphic_id,upload_id) VALUES (?,?,?)',(run_id,self.gid,uid))
            work.commit()
        return run_id,action,snapshot

    def test_team_member_can_preview_bound_input_but_cannot_consume_its_owners_private_upload(self):
        run_id,action,snapshot=self.preview_binding();operation=uuid4().hex
        with self.assertRaises(EditError):self.uploads.prepare(self.member,self.project,action['arguments']['upload_id'])
        self.assertEqual(self.uploads.preview_for_team_run(self.member,self.project,run_id,self.gid)[1],'image/webp')
        with self.assertRaises(EditError):self.actions.prepare_batch(self.member,self.project,[action],operation)
        prepared=self.actions.prepare_batch(self.admin,self.project,[action],operation)
        self.assertEqual(prepared[0].actor_id,1)
        with self.assertRaises(EditError):
            with self.service.work(write=True) as work:self.actions.apply_batch_in_work(work,self.member,self.project,[action],operation,snapshots=[snapshot],prepared_by_index=prepared)
        with self.service.work(write=True) as work:
            result=self.actions.apply_batch_in_work(work,self.admin,self.project,[action],operation,snapshots=[snapshot],prepared_by_index=prepared);work.commit()
        version=result['results'][0]['version']
        self.assertEqual(version['created_by'],1);self.assertEqual(version['review_state'],'draft')
        self.assertEqual(self.service.image(self.admin,self.project,self.gid,version['id'],'download')[0],self.blue)
        with self.service.work() as work:self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_upload_chunks').fetchone()[0],0)

    def test_team_preview_rechecks_owner_access_after_render_and_rejects_cancelled_input(self):
        run_id,action,_snapshot=self.preview_binding()
        render=self.service.images.render
        def revoke_owner(data,variant):
            result=render(data,variant)
            with self.service.work(write=True) as work:
                work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1');work.commit()
            return result
        with patch.object(self.service.images,'render',side_effect=revoke_owner),self.assertRaises(EditError):
            self.uploads.preview_for_team_run(self.member,self.project,run_id,self.gid)
        with self.service.work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=1 WHERE id=1');work.commit()
        self.assertEqual(self.uploads.preview_for_team_run(self.member,self.project,run_id,self.gid)[1],'image/webp')
        self.uploads.cancel(self.admin,self.project,action['arguments']['upload_id'])
        with self.assertRaises(EditError):
            self.uploads.preview_for_team_run(self.member,self.project,run_id,self.gid)
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions').fetchone()[0],1)
            self.assertEqual(work.connection.execute("SELECT state FROM graphic_upload_sessions WHERE id=?",(action['arguments']['upload_id'],)).fetchone()[0],'cancelled')
            self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_ai_action_receipts WHERE actor_id=2').fetchone()[0],0)

    def test_completed_run_preview_expires_with_private_input_retention(self):
        run_id,_action,_snapshot=self.preview_binding()
        self.clock+=10
        with self.service.work(write=True) as work:
            work.connection.execute("UPDATE ai_team_runs SET state='completed' WHERE id=?",(run_id,))
            self.uploads.release_run_in_work(work,self.project,run_id);work.commit()
        self.assertEqual(self.uploads.preview_for_team_run(self.member,self.project,run_id,self.gid)[1],'image/webp')
        self.clock+=COMPLETED_SECONDS+1
        with self.assertRaises(EditError) as error:
            self.uploads.preview_for_team_run(self.member,self.project,run_id,self.gid)
        self.assertEqual(error.exception.code,'not_found')

    def test_atomic_paid_enqueue_seals_approved_metadata_and_localization_without_dispatch(self):
        from scriptneko.services.graphic_image_edits import GraphicImageEdits
        from scriptneko.domain.ai_assistant_limits import DEFAULT_INSTALLATION_LIMITS
        image_edits=GraphicImageEdits(self.service.work,self.service,ImageEditorFixture(),lambda:DEFAULT_INSTALLATION_LIMITS)
        actions_service=GraphicsActions(self.service,self.uploads,image_edits)
        asset=self.current();snapshot=actions_service.snapshot(self.admin,self.project,self.gid)
        metadata=dict(name='update_graphic_metadata',arguments=dict(graphic_id=self.gid,expected_revision=asset['revision'],changes=dict(description='Approved final scene context')))
        edit=dict(name='request_graphic_image_edit',arguments=dict(graphic_id=self.gid,version_id=self.vid,
            expected_graphic_revision=asset['revision'],expected_source_version_id=self.vid,provider='fixture',model='image-fake',instruction='Replace Start game with the approved localized text'))
        text=dict(name='update_graphic_text',arguments=dict(graphic_id=self.gid,locale='pl',expected_revision=0,expected_graphic_revision=asset['revision'],expected_source_version_id=self.vid,target_text='Rozpocznij grę'))
        actions=[metadata,edit,text];operation=uuid4().hex
        with self.assertRaises(EditError) as error:actions_service.prepare_batch(self.admin,self.project,actions,operation)
        self.assertEqual(error.exception.code,'confirmation')
        prepared=actions_service.prepare_batch(self.admin,self.project,actions,operation,confirm_cost=True)
        with self.service.work(write=True) as work:
            result=actions_service.apply_batch_in_work(work,self.admin,self.project,actions,operation,snapshots=[snapshot],prepared_by_index=prepared);work.commit()
        job=result['results'][1]['job'];self.assertEqual(job['state'],'queued')
        self.assertEqual(job['graphic_revision'],self.current()['revision'])
        with self.service.work() as work:
            saved=work.connection.execute('SELECT context,request FROM graphic_image_edits WHERE id=?',(job['id'],)).fetchone()
            context=json.loads(saved['context'])
            self.assertEqual(context['description'],'Approved final scene context');self.assertEqual(context['target_text'],'Rozpocznij grę')
            self.assertIn('Rozpocznij grę',saved['request'])
            self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_image_edits').fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM ai_assistant_token_reservations WHERE exchange_id=?',(job['id'],)).fetchone()[0],1)
        with self.service.work(write=True) as work:
            self.assertEqual(actions_service.apply_batch_in_work(work,self.admin,self.project,actions,operation,snapshots=[snapshot]),result);work.commit()
        self.assertIsNone(image_edits.read(1,self.project,job['id'])['job']['output'])

    def test_mcp_image_edit_request_read_preview_apply_and_retire_reuses_canonical_versions(self):
        from scriptneko.services.graphic_image_edits import GraphicImageEdits
        from scriptneko.domain.ai_assistant_limits import DEFAULT_INSTALLATION_LIMITS
        from scriptneko.adapters.editable_images import prepare_editable_image
        from scriptneko.sdk import ImageEditResponse
        image_edits=GraphicImageEdits(self.service.work,self.service,ImageEditorFixture(),lambda:DEFAULT_INSTALLATION_LIMITS)
        actions=GraphicsActions(self.service,self.uploads,image_edits)
        mcp=McpGraphics(self.service,lambda *_:self.service,lambda value:value,prepare_image=prepare_provider_image,
            uploads=self.uploads,actions=actions,image_edits=image_edits,image_edits_factory=lambda *_:image_edits)
        body=dict(project_id=self.project,graphic_id=self.gid,version_id=self.vid,operation_id=uuid4().hex,
            expected_graphic_revision=self.current()['revision'],expected_source_version_id=self.vid,provider='fixture',model='image-fake',instruction='Localize button text',confirm_cost=True)
        receipt=mcp.invoke('request_graphic_image_edit',body,self.principal)
        self.assertEqual(mcp.invoke('request_graphic_image_edit',body,self.principal),receipt)
        Draft202012Validator(next(item for item in mcp.tools if item['name']=='request_graphic_image_edit')['outputSchema']).validate(receipt)
        job_id=receipt['job_id'];self.assertEqual(mcp.invoke('get_graphic_image_edit',dict(project_id=self.project,job_id=job_id),self.principal)['job']['state'],'queued')
        self.assertEqual(len(mcp.invoke('list_graphic_image_edits',dict(project_id=self.project),self.principal)['jobs']),1)
        self.assertEqual(mcp.invoke('get_graphic_image_edit_configuration',dict(project_id=self.project),self.principal)['providers'][0]['id'],'fixture')
        owner=uuid4().hex;claimed=image_edits.claim(owner);self.assertEqual(claimed['id'],job_id)
        image_edits.begin_dispatch(job_id,owner)
        # Synthetic immutable result follows the real capture/verify pipeline;
        # no execute/network function exists on the fixture provider.
        image_edits.capture(job_id,owner,ImageEditResponse(prepare_editable_image(self.blue),tokens=40));image_edits.complete(job_id)
        preview=mcp.invoke('get_graphic_image_edit_preview',dict(project_id=self.project,job_id=job_id),self.principal)
        self.assertTrue(preview.metadata['resized_preview'])
        apply_body=dict(project_id=self.project,graphic_id=self.gid,job_id=job_id,operation_id=uuid4().hex,confirm=True)
        applied=mcp.invoke('apply_graphic_image_edit',apply_body,self.principal)
        Draft202012Validator(next(item for item in mcp.tools if item['name']=='apply_graphic_image_edit')['outputSchema']).validate(applied)
        self.assertEqual(mcp.invoke('apply_graphic_image_edit',apply_body,self.principal),applied)
        self.assertEqual(self.current()['localization']['status'],'in_progress')
        self.assertEqual(self.service.version(self.admin,self.project,self.gid,applied['version_id'])['version']['review_state'],'draft')
        mcp.invoke('retire_graphic_image_edit',dict(project_id=self.project,job_id=job_id,operation_id=uuid4().hex,confirm=True),self.principal)
        self.assertEqual(self.service.version(self.admin,self.project,self.gid,applied['version_id'])['version']['id'],applied['version_id'])
        with self.service.work() as work:self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions').fetchone()[0],2)

    def test_exact_action_schemas_reject_forged_actor_paths_urls_and_paid_cost_from_model(self):
        action=dict(name='add_graphic_comment',arguments=dict(graphic_id=self.gid,body='Hello'))
        for key,value in (('actor_id',2),('project_id',self.project),('url','https://example.com'),('operation_id',uuid4().hex)):
            with self.assertRaises(EditError):validate(dict(action,arguments=dict(action['arguments'],**{key:value})))
        image=dict(name='request_graphic_image_edit',arguments=dict(graphic_id=self.gid,version_id=self.vid,expected_graphic_revision=self.current()['revision'],expected_source_version_id=self.vid,provider='fixture',model='fake',instruction='Translate the text'))
        Draft202012Validator(ACTION_SCHEMAS[image['name']]).validate(image['arguments'])
        with self.assertRaises(EditError):validate(dict(image,arguments=dict(image['arguments'],confirm_cost=True)))
        for pid,principal,code in ((uuid4().hex,self.principal,'forbidden'),(self.project,SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read',)),'insufficient_scope')):
            with self.assertRaises(MCPWorkspaceError) as error:self.mcp.invoke('add_graphic_comment',dict(project_id=pid,operation_id=uuid4().hex,**action['arguments']),principal)
            self.assertEqual(error.exception.code,code)

    def test_multipart_staging_adapter_is_authenticated_private_and_never_writes_asset(self):
        from scriptneko.adapters.http.graphic_uploads import graphic_uploads_bp
        self.runtime.graphic_uploads=self.uploads
        if graphic_uploads_bp.name not in self.runtime.app.blueprints:self.runtime.app.register_blueprint(graphic_uploads_bp)
        client=self.runtime.app.test_client();fixture.authenticate(client)
        base='/api/v1/projects/'+self.project+'/graphics/uploads'
        response=client.post(base,data=dict(operation_id=uuid4().hex,file=(BytesIO(self.blue),'menu.png')))
        self.assertEqual(response.status_code,200,response.json);self.assertEqual(response.json['state'],'ready')
        member=self.runtime.app.test_client();fixture.authenticate(member,admin=False)
        self.assertEqual(member.get(base+'/'+response.json['upload_id']).status_code,404)
        self.assertEqual(member.get(base+'/'+response.json['upload_id']+'/preview').status_code,404)
        preview=client.get(base+'/'+response.json['upload_id']+'/preview')
        self.assertEqual(preview.status_code,200);self.assertEqual(preview.mimetype,'image/webp')
        self.assertTrue(preview.cache_control.no_store);self.assertEqual(preview.headers['X-Content-Type-Options'],'nosniff')
        self.assertTrue(any("default-src 'none'; sandbox" in value for value in preview.headers.getlist('Content-Security-Policy')))
        anonymous=self.runtime.app.test_client();self.assertEqual(anonymous.get(base+'/'+response.json['upload_id']).status_code,401)
        self.assertEqual(client.delete(base+'/'+response.json['upload_id']).status_code,200)
        self.assertEqual(client.get(base+'/'+response.json['upload_id']+'/preview').status_code,409)
        with self.service.work() as work:self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions').fetchone()[0],1)


if __name__=='__main__':
    import unittest
    unittest.main()
