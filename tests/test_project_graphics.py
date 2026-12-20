# SPDX-License-Identifier: GPL-3.0-only
"""Real disposable PNG/JPEG graphics workflow, roles, revisions and rollback."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from jsonschema import Draft202012Validator
from PIL import Image

import test_plugin_app as fixture
from scriptneko.adapters.graphic_images import GraphicImages
from scriptneko.adapters.image_derivatives import ImageDerivatives
from scriptneko.adapters.persistence.project_graphics import GraphicsWork, ProjectGraphicsRepository
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.project_graphics import ProjectGraphics


def png(color='red', size=(12,8)):
    output = BytesIO()
    Image.new('RGBA',size,color).save(output,'PNG')
    return output.getvalue()


class GraphicImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.derivatives = ImageDerivatives(Path(self.temp))
        self.images = GraphicImages(self.derivatives)

    def test_graphic_dimensions_use_the_verification_open_and_cache_hits_do_not_reopen(self):
        data = png((7, 8, 9, 0), size=(9, 17))
        for memo in (None, {}):
            with self.subTest(native=memo is not None), patch.object(Image, 'open', wraps=Image.open) as opened:
                prepared = self.images.prepare(BytesIO(data), 'a.png', warm_thumbnail=False, _validated=memo)
                self.assertEqual(opened.call_count, 2)
                self.assertEqual((prepared['mime'], prepared['width'], prepared['height']), ('image/png', 9, 17))
                self.assertEqual(prepared['content'], data)
                if memo is not None:
                    again = self.images.prepare(BytesIO(data), 'b.png', warm_thumbnail=False, _validated=memo)
                    self.assertEqual(again, dict(prepared, filename='b.png'))
                    self.assertEqual(opened.call_count, 2)

    def test_native_validation_reuses_only_identical_bytes_within_one_publication(self):
        from scriptneko.adapters.image_validation import validate_upload
        cache = {}
        def prepare(raw, name, memo):
            return self.images.prepare(BytesIO(raw), name, warm_thumbnail=False, _validated=memo)
        original = png('red')
        with patch('scriptneko.adapters.graphic_images.validate_upload', wraps=validate_upload) as decode:
            first = prepare(original, 'a.png', cache)
            self.assertEqual(prepare(original, 'b.png', cache), dict(first, filename='b.png'))
            self.assertEqual(decode.call_count, 1)
            with self.assertRaises(EditError):
                prepare(original, 'b.jpg', cache)
            self.assertNotEqual(prepare(png('blue'), 'a.png', cache)['sha256'], first['sha256'])
            self.assertEqual(prepare(original, 'a.png', {}), first)
            self.assertEqual(decode.call_count, 3)
            with self.assertRaises(EditError):
                prepare(original[:12], 'a.png', cache)
        self.assertEqual(len(cache), 2)
        self.assertEqual(set(cache.values()), {(12, 8)})

    def test_preflight_hints_bound_reads_and_reject_size_changes_even_on_cache_hits(self):
        original = png('red')
        cache = {}
        def prepare(stream, size):
            return self.images.prepare(stream, 'test.png', warm_thumbnail=False,
                                       _validated=cache, _expected_size=size)
        stream = BytesIO(original)
        with patch.object(stream, 'read', wraps=stream.read) as read:
            self.assertEqual(prepare(stream, len(original))['content'], original)
            read.assert_called_once_with(len(original) + 1)
        for data in (original + b'x', original[:-1]):
            with self.assertRaises(EditError) as caught:
                prepare(BytesIO(data), len(original))
            self.assertEqual(caught.exception.code, 'conflict')
        for invalid in (-1, 0, True, 32 * 1024**2 + 1):
            with self.assertRaises(EditError):
                prepare(BytesIO(original), invalid)

    def test_large_graphic_profile_does_not_raise_existing_surface_limits(self):
        original = png() + b'\0'*(9*1024*1024)
        prepared = self.images.prepare(BytesIO(original),'large.png')
        self.assertEqual(prepared['content'],original)
        self.assertEqual(self.images.render(original,'preview')[1],'image/webp')
        with self.assertRaises(EditError):
            self.derivatives.thumbnail(original,'attachment')
        with self.assertRaises(EditError):
            self.images.prepare(BytesIO(b'x'*(32*1024*1024+1)),'huge.png')

    def test_jpeg_orientation_metadata_removed_only_from_preview(self):
        output = BytesIO()
        source = Image.new('RGB',(4,2),'blue')
        exif = Image.Exif()
        exif[274] = 6
        exif[315] = 'Private camera owner'
        source.save(output,'JPEG',exif=exif)
        original = output.getvalue()
        prepared = self.images.prepare(BytesIO(original),'photo.jpeg')
        self.assertEqual(prepared['mime'],'image/jpeg')
        self.assertEqual(self.images.render(original,'download')[0],original)
        with Image.open(BytesIO(self.images.render(original,'preview')[0])) as preview:
            self.assertEqual(preview.size,(2,4))
            self.assertEqual(dict(preview.getexif()),{})

    def test_dimension_budget_precedes_decompression(self):
        with self.assertRaises(EditError) as error:
            self.images.prepare(BytesIO(png(size=(8193,1))),'wide.png')
        self.assertEqual(error.exception.code,'too_large')


class GraphicsTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project = fixture.project_id()
        fixture.set_project_features('Fixture',allow_graphics=True)
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_editor'])
        self.events, self.notified = [], []
        self.service = ProjectGraphics(partial(GraphicsWork,self.runtime.paths.database),
            GraphicImages(self.runtime.image_derivatives),self.runtime.tasks,
            changed=lambda *args:self.events.append(args),notifications_changed=self.notified.append)
        self.red, self.blue = png(),png('blue')
        self.admin,self.member = Actor(1),Actor(2)

    def create(self, *, actor=None, data=None, op=None, name='menu.png'):
        return self.service.import_asset(actor or self.admin,self.project,
            dict(operation_id=op or uuid4().hex,name=name,game_path='ui/'+name,source_text='Start game'),
            BytesIO(self.red if data is None else data),name)

    def localized(self, created, *, actor=None):
        graphic = self.service.read(self.admin,self.project,created['graphic']['id'])['graphic']
        return self.service.upload_version(actor or self.admin,self.project,graphic['id'],
            dict(operation_id=uuid4().hex,expected_revision=graphic['revision'],kind='localized',locale='pl',source_version_id=graphic['current_source_version_id']),BytesIO(self.blue),'menu-pl.png')

    def review(self, saved, state, *, actor=None, reason=''):
        return self.service.review(actor or self.admin,self.project,saved['graphic']['id'],saved['version']['id'],
            dict(operation_id=uuid4().hex,expected_revision=saved['version']['review_revision'],expected_source_version_id=saved['graphic']['current_source_version_id'],state=state,reason=reason))

    def assert_code(self, code, call):
        with self.assertRaises(EditError) as error:
            call()
        self.assertEqual(error.exception.code,code)

    def test_byte_exact_import_derivatives_metadata_and_schema(self):
        transparent = png((255,0,0,128))
        saved = self.create(data=transparent)
        graphic,version = saved['graphic'],saved['version']
        self.assertEqual(version['sha256'],sha256(transparent).hexdigest())
        self.assertEqual(self.service.image(self.member,self.project,graphic['id'],version['id'],'download')[0],transparent)
        thumbnail = self.service.image(self.member,self.project,graphic['id'],version['id'],'thumbnail')
        self.assertEqual(thumbnail[1],'image/webp')
        with Image.open(BytesIO(thumbnail[0])) as image:
            self.assertEqual(image.size,(12,8))
            self.assertIn('A',image.getbands())
        self.assertEqual(self.service.read(self.admin,self.project,graphic['id'])['locale'],'pl')
        schemas = json.loads((Path(__file__).parents[1]/'schemas/project-graphics.openapi.json').read_text(encoding='utf-8'))['components']['schemas']
        for name,value in [('Mutation',saved),('Detail',self.service.read(self.member,self.project,graphic['id'])),('Page',self.service.page(self.member,self.project)),('Versions',self.service.versions(self.member,self.project,graphic['id']))]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':{'schemas':schemas}}).validate(value)
        with self.service.work() as work:
            self.assertEqual(list(work.connection.execute('PRAGMA foreign_key_check')),[])

    def test_disabled_guest_revoked_role_and_cross_project_guards(self):
        saved = self.create(actor=self.member)
        graphic,version = saved['graphic'],saved['version']
        self.assert_code('forbidden',lambda:self.service.page(Actor(),self.project))
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_reviewer'])
        self.assert_code('role_forbidden',lambda:self.create(actor=self.member))
        self.runtime.projects.assign(1,self.project,2,remove=True)
        self.assert_code('forbidden',lambda:self.service.image(self.member,self.project,graphic['id'],version['id']))
        fixture.set_project_features('Fixture',allow_graphics=False)
        self.assert_code('disabled',lambda:self.service.page(self.admin,self.project))
        fixture.set_project_features('Fixture',allow_graphics=True)
        self.assertEqual(self.service.page(self.admin,self.project)['total'],1)
        with self.service.work(write=True) as work:
            other = work.projects.create(dict(folder='Other',name='Other',templates=[]))
            work.projects.patch(other.id,{'allow_graphics':True})
            work.commit()
        self.assert_code('not_found',lambda:self.service.read(self.admin,other.id,graphic['id']))
        self.assert_code('not_found',lambda:self.service.image(self.admin,other.id,graphic['id'],version['id']))

    def test_receipt_byte_binding_concurrent_retry_and_metadata_cas(self):
        operation = uuid4().hex
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _:self.create(op=operation),range(3)))
        self.assertEqual(results[0],results[1])
        self.assertEqual(results[1],results[2])
        self.assertEqual(self.service.page(self.admin,self.project)['total'],1)
        self.assert_code('operation_conflict',lambda:self.create(data=self.blue,op=operation))
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(self.project,{'source_locale':'ja'})
            work.commit()
        self.assertEqual(self.create(op=operation),results[0])
        self.assertEqual(results[0]['version']['locale'],'en')
        graphic = results[0]['graphic']
        body = dict(operation_id=uuid4().hex,expected_revision=graphic['revision'],description='Localized main menu')
        first = self.service.update(self.admin,self.project,graphic['id'],body)
        self.assertEqual(self.service.update(self.admin,self.project,graphic['id'],body),first)
        self.assert_code('conflict',lambda:self.service.update(self.admin,self.project,graphic['id'],dict(body,operation_id=uuid4().hex)))
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],1)

    def test_review_roles_preserve_approved_delivery_and_new_source_stales(self):
        created = self.create(actor=self.member)
        localized = self.localized(created,actor=self.member)
        self.assert_code('role_forbidden',lambda:self.review(localized,'approved',actor=self.member))
        submitted = self.review(localized,'in_review',actor=self.member)
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_reviewer'])
        approved = self.review(submitted,'approved',actor=self.member)
        self.assertEqual(approved['graphic']['localization']['approved_version_id'],localized['version']['id'])
        newer = self.localized(created)
        self.assertEqual(newer['graphic']['localization']['approved_version_id'],localized['version']['id'])
        self.assertEqual(newer['graphic']['status'],'in_progress')
        source = self.service.upload_version(self.admin,self.project,created['graphic']['id'],
            dict(operation_id=uuid4().hex,expected_revision=newer['graphic']['revision'],kind='source',locale='en'),BytesIO(png('green')),'menu-v2.png')
        read = self.service.read(self.admin,self.project,created['graphic']['id'])['graphic']
        self.assertEqual(read['status'],'todo')
        self.assertTrue(read['localization']['stale'])
        self.assertNotEqual(source['version']['id'],created['version']['id'])
        self.assertEqual(self.service.image(self.admin,self.project,created['graphic']['id'],created['version']['id'],'download')[0],self.red)
        self.assert_code('conflict',lambda:self.review(submitted,'approved'))

    def test_localization_separate_revision_source_guard_and_atomic_rollback(self):
        created = self.create()
        graphic = created['graphic']
        command = dict(operation_id=uuid4().hex,expected_revision=0,expected_graphic_revision=graphic['revision'],expected_source_version_id=graphic['current_source_version_id'],target_text='Rozpocznij grę',notes='Keep the button width')
        result = self.service.localization(self.member,self.project,graphic['id'],'pl',command)
        self.assertEqual(result['localization']['revision'],1)
        self.assertEqual(result['graphic']['revision'],graphic['revision'])
        self.assertEqual(self.service.localization(self.member,self.project,graphic['id'],'pl',command),result)
        self.assert_code('conflict',lambda:self.service.localization(self.member,self.project,graphic['id'],'pl',dict(command,operation_id=uuid4().hex)))
        self.assert_code('conflict',lambda:self.service.localization(self.member,self.project,graphic['id'],'pl',dict(command,operation_id=uuid4().hex,expected_revision=1,expected_source_version_id=uuid4().hex)))
        self.assert_code('conflict',lambda:self.service.localization(self.member,self.project,graphic['id'],'pl',dict(command,operation_id=uuid4().hex,expected_revision=1,expected_graphic_revision=0)))
        prior_events = len(self.events)
        with self.assertRaises(RuntimeError), self.service.work(write=True) as work:
            self.service.localization_in_work(work,self.member,self.project,graphic['id'],'pl',dict(command,operation_id=uuid4().hex,expected_revision=1,target_text='Rollback'))
            raise RuntimeError('Caller fails before commit')
        self.assertEqual(len(self.events),prior_events)
        self.assertEqual(self.service.read(self.admin,self.project,graphic['id'])['graphic']['localization']['target_text'],'Rozpocznij grę')

    def test_comments_mentions_tags_and_atomic_normal_task_link(self):
        created = self.create()
        graphic = created['graphic']
        comment = self.service.add_comment(self.admin,self.project,graphic['id'],dict(operation_id=uuid4().hex,version_id=created['version']['id'],body='@"fixture-member" Please review @"fixture-admin"'))['comment']
        self.assertEqual(self.notified,[2])
        self.assertFalse(self.service.comments(self.member,self.project,graphic['id'])['comments'][0]['can_edit'])
        edited = self.service.edit_comment(self.admin,self.project,graphic['id'],comment['id'],dict(operation_id=uuid4().hex,expected_revision=0,body='@"fixture-member" Please review again'))
        self.assertEqual(edited['comment']['revision'],1)
        self.assertEqual(self.notified,[2])
        tag = self.service.create_tag(self.member,self.project,dict(operation_id=uuid4().hex,name='Menu',color='purple'))['tag']
        assigned = self.service.assign_tags(self.member,self.project,graphic['id'],dict(operation_id=uuid4().hex,expected_revision=0,tag_ids=[tag['id']]))
        self.assertEqual(assigned['tag_revision'],1)
        self.assertEqual(self.service.page(self.admin,self.project,{'tag_id':tag['id']})['total'],1)
        body = dict(operation_id=uuid4().hex,version_id=created['version']['id'],comment_id=comment['id'],task=dict(title='Localize menu',body='Keep dimensions',category='translation',assign_everyone=True))
        task = self.service.task(self.member,self.project,graphic['id'],body)
        self.assertEqual(self.service.task(self.member,self.project,graphic['id'],body),task)
        self.assertEqual(self.service.task_links(self.admin,self.project,graphic['id'])['tasks'][0]['task_id'],task['link']['task_id'])
        with self.service.work() as work:
            notification = work.connection.execute("SELECT target_kind,context_snapshot FROM translator_editor_notifications WHERE target_kind='graphic'").fetchone()
            self.assertEqual(notification['target_kind'],'graphic')
            self.assertEqual(json.loads(notification['context_snapshot'])['comment_id'],comment['id'])
            self.assertEqual(work.connection.execute('SELECT count(*) FROM translator_tasks').fetchone()[0],1)

    def test_purge_archived_preserves_metadata_links_and_unrelated_shared_blob(self):
        first,second = self.create(),self.create(name='other.png')
        graphic = first['graphic']
        self.assert_code('state',lambda:self.service.purge(self.admin,self.project,graphic['id'],dict(operation_id=uuid4().hex,expected_revision=graphic['revision'],confirm=True)))
        archived = self.service.archive(self.member,self.project,graphic['id'],dict(operation_id=uuid4().hex,expected_revision=graphic['revision'],archived=True))['graphic']
        self.assertEqual(self.service.page(self.member,self.project)['total'],1)
        body = dict(operation_id=uuid4().hex,expected_revision=archived['revision'],confirm=True)
        purged = self.service.purge(self.admin,self.project,graphic['id'],body)
        self.assertEqual(self.service.purge(self.admin,self.project,graphic['id'],body),purged)
        self.assertTrue(purged['graphic']['purged'])
        self.assert_code('gone',lambda:self.service.image(self.admin,self.project,graphic['id'],first['version']['id'],'download'))
        self.assertEqual(self.service.image(self.member,self.project,second['graphic']['id'],second['version']['id'],'download')[0],self.red)
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],1)

    def test_capacity_retained_versions_immutable_evidence_and_author_deletion(self):
        created = self.create(actor=self.member)
        with patch('scriptneko.services.graphic_limits.MAX_PROJECT_BYTES',len(self.red)+1):
            self.assert_code('too_large',lambda:self.create())
        with self.service.work(write=True) as work:
            for statement in ['UPDATE project_graphic_blobs SET content=content','UPDATE project_graphic_versions SET source_version_id=source_version_id']:
                with self.assertRaises(sqlite3.IntegrityError):
                    work.connection.execute(statement)
            work.connection.execute('DELETE FROM translator_users WHERE id=2')
            work.commit()
        self.assertIsNone(self.service.version(self.admin,self.project,created['graphic']['id'],created['version']['id'])['version']['created_by'])

    def test_file_security_damage_animation_signature_paths_and_private_reads(self):
        for data,name in [(self.red,'wrong.jpg'),(self.red,'../menu.png'),(self.red,'bad\r\n.png'),(b'<svg><script/></svg>','menu.png'),(self.red[:40],'menu.png')]:
            with self.subTest(name=name), self.assertRaises(EditError):
                self.create(data=data,name=name)
        animation = BytesIO()
        Image.new('RGB',(2,2),'red').save(animation,'PNG',save_all=True,append_images=[Image.new('RGB',(2,2),'blue')],duration=100)
        with self.assertRaises(EditError):
            self.create(data=animation.getvalue())
        self.assertEqual(self.service.page(self.admin,self.project)['total'],0)
        saved = self.create()
        original = self.service.images.render
        def revoked(data,representation):
            result = original(data,representation)
            self.runtime.projects.assign(1,self.project,2,remove=True)
            return result
        with patch.object(self.service.images,'render',side_effect=revoked):
            self.assert_code('forbidden',lambda:self.service.image(self.member,self.project,saved['graphic']['id'],saved['version']['id']))

    def test_parallel_distinct_imports_cannot_overbook_logical_capacity(self):
        def create(_):
            try:
                return self.create()['graphic']['id']
            except EditError as error:
                return error.code
        with patch('scriptneko.services.graphic_limits.MAX_PROJECT_BYTES',len(self.red)*2-1),ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(create,range(2)))
        self.assertEqual(results.count('too_large'),1)
        self.assertEqual(self.service.page(self.admin,self.project)['total'],1)
        self.create(name='shared.png')
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions').fetchone()[0],2)

    def test_composite_database_constraints_reject_cross_asset_relations(self):
        first,second = self.create(),self.create(data=self.blue,name='other.png')
        target = self.localized(second)
        gid, foreign = first['graphic']['id'],target['version']['id']
        cases = [
            ('UPDATE project_graphics SET current_source_version_id=? WHERE id=?',(second['version']['id'],gid)),
            ('INSERT INTO project_graphic_comments(id,project_id,graphic_id,version_id,body,user_id,created_at,updated_at) VALUES (?,?,?,?,?,1,1,1)',(uuid4().hex,self.project,gid,foreign,'Wrong asset')),
            ('INSERT INTO project_graphic_localizations(id,project_id,graphic_id,locale,current_version_id,updated_at) VALUES (?,?,?,?,?,1)',(uuid4().hex,self.project,gid,'pl',foreign)),
            ('INSERT INTO project_graphic_activity(id,project_id,graphic_id,version_id,user_id,action,changes,created_at) VALUES (?,?,?,?,1,?, ?,1)',(uuid4().hex,self.project,gid,foreign,'imported','{}')),
            ('INSERT INTO project_graphic_reviews(id,project_id,graphic_id,version_id,source_version_id,state,reason,user_id,revision,created_at) VALUES (?,?,?,?,?,?,?,?,1,1)',(uuid4().hex,self.project,gid,foreign,second['version']['id'],'in_review','Wrong asset',1)),
        ]
        for sql,args in cases:
            with self.subTest(sql=sql),self.assertRaises(sqlite3.IntegrityError),self.service.work(write=True) as work:
                work.connection.execute(sql,args)
                work.commit()
        with self.service.work(write=True) as work:
            blob = work.connection.execute('SELECT blob_id FROM project_graphic_versions WHERE id=?',(second['version']['id'],)).fetchone()[0]
            with self.assertRaises(sqlite3.IntegrityError):
                work.connection.execute('UPDATE project_graphic_versions SET blob_id=? WHERE id=?',(blob,first['version']['id']))
        self.assertEqual(self.service.read(self.admin,self.project,gid)['graphic']['current_source_version_id'],first['version']['id'])

    def test_failed_graphic_task_link_rolls_back_task_receipts_notifications_and_effects(self):
        graphic = self.create()['graphic']
        previous = len(self.events)
        original = ProjectGraphicsRepository.activity
        def fail(repo,actor,project,asset,action,changes,version_id=None):
            if action=='task_linked':
                raise RuntimeError('Simulated failure after canonical task insertion')
            return original(repo,actor,project,asset,action,changes,version_id)
        with patch.object(ProjectGraphicsRepository,'activity',fail),self.assertRaises(RuntimeError):
            self.service.task(self.admin,self.project,graphic['id'],dict(operation_id=uuid4().hex,task=dict(title='Should roll back',assigned_to=2)))
        self.assertEqual(len(self.events),previous)
        with self.service.work() as work:
            for table in ('translator_tasks','task_operations','task_graphic_links','translator_editor_notifications'):
                self.assertEqual(work.connection.execute('SELECT count(*) FROM '+table).fetchone()[0],0,table)

    def test_noop_commands_preserve_clocks_history_and_existing_locale_capacity(self):
        graphic = self.create()['graphic']
        previous = len(self.events)
        unchanged = self.service.update(self.member,self.project,graphic['id'],dict(operation_id=uuid4().hex,expected_revision=graphic['revision'],name=graphic['name']))
        self.assertEqual(unchanged['graphic']['revision'],graphic['revision'])
        unchanged = self.service.archive(self.member,self.project,graphic['id'],dict(operation_id=uuid4().hex,expected_revision=graphic['revision'],archived=False))
        self.assertEqual(unchanged['graphic']['revision'],graphic['revision'])
        tags = self.service.assign_tags(self.member,self.project,graphic['id'],dict(operation_id=uuid4().hex,expected_revision=0,tag_ids=[]))
        self.assertEqual(tags['tag_revision'],0)
        localized = self.service.localization(self.member,self.project,graphic['id'],'pl',dict(operation_id=uuid4().hex,expected_revision=0,target_text='',notes=''))
        self.assertEqual(localized['localization']['revision'],0)
        self.assertEqual(len(self.events),previous)
        self.assertEqual(self.service.activity(self.admin,self.project,graphic['id'])['total'],1)
        with patch('scriptneko.adapters.persistence.project_graphics.MAX_LOCALIZATIONS',1):
            self.service.localization(self.member,self.project,graphic['id'],'pl',dict(operation_id=uuid4().hex,expected_revision=0,target_text='Graj'))
            self.assert_code('too_large',lambda:self.service.localization(self.member,self.project,graphic['id'],'de',dict(operation_id=uuid4().hex,expected_revision=0,target_text='Spielen')))
        self.assertEqual(self.service.page(self.member,self.project,{'q':'Start game'})['total'],1)
        self.assertEqual(self.service.page(self.member,self.project,{'q':'GRAJ','locale':'pl'})['total'],1)
        self.assertEqual(self.service.page(self.member,self.project,{'q':'Graj','locale':'de'})['total'],0)


class GraphicsHTTPTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        if 'project_graphics_v1' not in self.runtime.app.blueprints:
            from scriptneko.adapters.http.project_graphics import project_graphics_bp
            self.runtime.app.register_blueprint(project_graphics_bp)
        if not getattr(self.runtime,'project_graphics',None):
            self.runtime.project_graphics = ProjectGraphics(partial(GraphicsWork,self.runtime.paths.database),GraphicImages(self.runtime.image_derivatives),self.runtime.tasks)
        self.project = fixture.project_id()
        self.url = '/api/v1/projects/'+self.project+'/graphics'
        self.admin,self.guest = self.runtime.app.test_client(),self.runtime.app.test_client()
        fixture.authenticate(self.admin)

    def upload(self,filename='menu.png',data=None):
        return self.admin.post(self.url,data=dict(operation_id=uuid4().hex,name='Menu',file=(BytesIO(png() if data is None else data),filename)))

    def test_auth_before_body_feature_denied_csrf_and_binary_headers(self):
        self.assertEqual(self.guest.post(self.url,data=b'bad',content_type='multipart/form-data').status_code,401)
        self.assertEqual(self.upload().status_code,409)
        fixture.set_project_features('Fixture',allow_graphics=True)
        saved = self.upload()
        self.assertEqual(saved.status_code,200,saved.json)
        graphic,version = saved.json['graphic'],saved.json['version']
        url = self.url+'/'+graphic['id']+'/versions/'+version['id']
        download = self.admin.get(url+'/download')
        self.assertEqual(download.data,png())
        self.assertIn('attachment;',download.headers['Content-Disposition'])
        self.assertEqual(download.headers['Cache-Control'],'no-store')
        self.assertEqual(download.headers['X-Content-Type-Options'],'nosniff')
        self.assertEqual(self.admin.get(url+'/preview').content_type,'image/webp')
        self.assertEqual(self.guest.get(url+'/preview').status_code,401)
        csrf = self.admin.patch(self.url+'/'+graphic['id'],json=dict(operation_id=uuid4().hex,expected_revision=1,name='Changed'),headers={'X-CSRF-Token':'bad'})
        self.assertEqual(csrf.status_code,403)

    def test_strict_fields_and_query_injection_are_rejected(self):
        fixture.set_project_features('Fixture',allow_graphics=True)
        for suffix in ['?limit=0','?q=a&q=b','?sort=1;DROP%20TABLE%20projects','?unknown=1']:
            self.assertEqual(self.admin.get(self.url+suffix).status_code,400,suffix)
        saved = self.upload().json
        graphic_id = saved['graphic']['id']
        repeated = self.admin.patch(self.url+'/'+graphic_id,data='{"operation_id":"'+uuid4().hex+'","expected_revision":1,"name":"one","name":"two"}',content_type='application/json')
        self.assertEqual(repeated.status_code,400)
        response = self.admin.post(self.url+'/'+graphic_id+'/comments',json=dict(operation_id=uuid4().hex,body='" OR 1=1 -- <script>alert(1)</script>'))
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.admin.get(self.url+'?q=OR%201%3D1').json['total'],0)

    def test_reader_permission_denied_before_multipart_parser_or_image_decode(self):
        from werkzeug.wrappers import Request
        fixture.set_project_features('Fixture',allow_graphics=True)
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_reviewer'])
        member = self.runtime.app.test_client()
        fixture.authenticate(member,admin=False)
        with patch.object(Request,'_load_form_data',side_effect=AssertionError('Forbidden multipart must not parse')):
            response = member.post(self.url,data=b'malformed multipart',content_type='multipart/form-data',environ_overrides={'CONTENT_LENGTH':str(40*1024*1024)})
            missing = member.post(self.url,data=b'malformed multipart',content_type='multipart/form-data',headers={'X-CSRF-Token':''})
        self.assertEqual(response.status_code,403,response.json)
        self.assertEqual(response.json['code'],'role_forbidden')
        self.assertEqual(missing.status_code,403,missing.json)


class GraphicsDeliveryTests(fixture.AppTestCase):
    setUp = GraphicsTests.setUp
    create = GraphicsTests.create
    localized = GraphicsTests.localized
    review = GraphicsTests.review
    assert_code = GraphicsTests.assert_code

    def command(self, *, mode='approved', fallback=False, identifiers=None):
        return dict(locale='pl',graphic_ids=identifiers or [],mode=mode,include_originals=fallback)

    def test_exact_approved_zip_manifest_and_no_automatic_original_fallback(self):
        first,missing = self.create(),self.create(name='missing.png')
        localized = self.localized(first)
        approved = self.review(self.review(localized,'in_review'),'approved')
        output,filename,manifest = self.service.export(self.member,self.project,self.command())
        self.addCleanup(output.close)
        self.assertTrue(filename.endswith('_graphics_pl.zip'))
        self.assertEqual(len(manifest['files']),1)
        self.assertEqual(manifest['files'][0]['version_id'],approved['version']['id'])
        self.assertEqual(manifest['missing'][0]['graphic_id'],missing['graphic']['id'])
        with ZipFile(output) as archive:
            self.assertEqual(archive.read('ui/menu.png'),self.blue)
            recorded = json.loads(archive.read('scriptneko-graphics-manifest.json'))
            self.assertEqual(recorded,manifest)
            self.assertEqual(set(archive.namelist()),{'ui/menu.png','scriptneko-graphics-manifest.json'})

    def test_stale_approved_is_missing_or_explicit_correctly_labeled_original(self):
        first = self.create()
        approved = self.review(self.review(self.localized(first),'in_review'),'approved')
        new = self.service.upload_version(self.admin,self.project,first['graphic']['id'],dict(operation_id=uuid4().hex,
            expected_revision=approved['graphic']['revision'],kind='source',locale='en'),BytesIO(png('green')),'new.png')
        output,_,manifest = self.service.export(self.member,self.project,self.command())
        self.addCleanup(output.close)
        self.assertEqual(manifest['files'],[])
        self.assertEqual(manifest['missing'][0]['reason'],'stale_approved_localization')
        fallback,_,manifest = self.service.export(self.member,self.project,self.command(fallback=True))
        self.addCleanup(fallback.close)
        self.assertTrue(manifest['files'][0]['original_fallback'])
        self.assertEqual(manifest['files'][0]['locale'],'en')
        self.assertEqual(manifest['files'][0]['version_id'],new['version']['id'])
        with ZipFile(fallback) as archive:
            self.assertEqual(archive.read('ui/menu.png'),png('green'))

    def test_portable_case_collision_wrong_extension_unknown_id_and_bounds(self):
        first = self.create()
        self.create(name='MENU.png')
        self.assert_code('conflict',lambda:self.service.export(self.admin,self.project,self.command(mode='source')))
        self.assert_code('not_found',lambda:self.service.export(self.admin,self.project,self.command(mode='source',identifiers=[uuid4().hex])))
        self.assert_code('invalid',lambda:self.service.export(self.admin,self.project,dict(self.command(mode='source'),graphic_ids=[first['graphic']['id']]*2)))
        with patch('scriptneko.services.graphic_delivery.MAX_ZIP_BYTES',1):
            self.assert_code('too_large',lambda:self.service.export(self.admin,self.project,self.command(mode='source',identifiers=[first['graphic']['id']])))

    def test_revocation_during_archive_preparation_blocks_result(self):
        self.create()
        original = ProjectGraphicsRepository.image_bytes
        def revoke(repo,*args):
            result = original(repo,*args)
            self.runtime.projects.assign(1,self.project,2,remove=True)
            return result
        with patch.object(ProjectGraphicsRepository,'image_bytes',revoke):
            self.assert_code('forbidden',lambda:self.service.export(self.member,self.project,self.command(mode='source')))
