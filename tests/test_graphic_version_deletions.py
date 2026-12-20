"""Deletion is a scoped withdrawal, never destruction of referenced image bytes."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import sqlite3
from uuid import uuid4

import test_plugin_app as fixture
import test_project_graphics as graphics_fixture

png = graphics_fixture.png


class GraphicVersionDeletionTests(fixture.AppTestCase):
    setUp = graphics_fixture.GraphicsTests.setUp
    create = graphics_fixture.GraphicsTests.create
    localized = graphics_fixture.GraphicsTests.localized
    review = graphics_fixture.GraphicsTests.review
    assert_code = graphics_fixture.GraphicsTests.assert_code

    def deletion(self, saved):
        gid, vid = saved['graphic']['id'], saved['version']['id']
        detail = self.service.read(self.admin,self.project,gid)
        version = self.service.version(self.admin,self.project,gid,vid)['version']
        local = next((row for row in detail['localizations'] if row['locale']==version['locale']), None)
        return dict(operation_id=uuid4().hex,expected_revision=detail['graphic']['revision'],
            expected_review_revision=version['review_revision'],expected_localization_revision=local['revision'] if local else 0)

    def remove(self, saved, command=None, actor=None):
        return self.service.delete_version(actor or self.admin,self.project,saved['graphic']['id'],
            saved['version']['id'],command or self.deletion(saved))

    def test_current_deletion_is_idempotent_preserves_bytes_tasks_and_source(self):
        original=self.create();saved=self.localized(original);gid=saved['graphic']['id'];vid=saved['version']['id']
        linked=self.service.task(self.admin,self.project,gid,dict(operation_id=uuid4().hex,version_id=vid,
            task=dict(title='Synthetic linked image',category='other',assign_everyone=True)))
        command=self.deletion(saved)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(lambda _:self.remove(saved,command),range(3)))
        self.assertEqual(results[0],results[1]);self.assertEqual(results[1],results[2])
        local=results[0]['graphic']['localization']
        self.assertIsNone(local['current_version_id']);self.assertEqual(local['status'],'todo')
        self.assertEqual(self.service.versions(self.admin,self.project,gid)['total'],1)
        self.assertEqual(results[0]['graphic']['version_count'],1)
        self.assert_code('gone',lambda:self.service.version(self.admin,self.project,gid,vid))
        self.assert_code('gone',lambda:self.service.image_chunk(self.admin,self.project,gid,vid,0))
        self.assertEqual(self.service.image(self.admin,self.project,gid,vid,'download',historical=True)[0],self.blue)
        self.assertEqual(self.service.image(self.admin,self.project,gid,original['version']['id'],'download')[0],self.red)
        with self.service.work() as work:
            links=work.tasks.graphic_links(self.project,linked['link']['task_id'],self.admin.user_id)
            self.assertEqual(links[0]['media']['version_id'],vid)
            with work.tasks.graphic_attachment_stream(self.project,linked['link']['task_id'],gid,vid) as stream:
                self.assertEqual(stream.read(),self.blue)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_version_deletions').fetchone()[0],1)
            self.assertEqual(list(work.connection.execute('PRAGMA foreign_key_check')),[])
        self.assert_code('gone',lambda:self.service.task(self.admin,self.project,gid,dict(operation_id=uuid4().hex,
            version_id=vid,task=dict(title='New task',category='other',assign_everyone=True))))

    def test_all_originals_rejected_even_after_source_replacement(self):
        original=self.create();gid=original['graphic']['id']
        newer=self.service.upload_version(self.admin,self.project,gid,dict(operation_id=uuid4().hex,
            expected_revision=original['graphic']['revision'],kind='source'),BytesIO(png('green')),'new-source.png')
        for saved in (original,newer):
            self.assert_code('state',lambda:self.remove(saved))
        with self.service.work(write=True) as work:
            with self.assertRaises(sqlite3.IntegrityError):
                work.connection.execute('INSERT INTO project_graphic_version_deletions VALUES (?,?,?,?,?)',
                    (uuid4().hex,self.project,gid,original['version']['id'],1))

    def test_approved_requires_both_roles_and_clear_delivery_without_resetting_new_draft(self):
        approved=self.review(self.review(self.localized(self.create()),'in_review'),'approved')
        newer=self.localized(approved)
        command=self.deletion(approved)
        self.assert_code('role_forbidden',lambda:self.remove(approved,command,self.member))
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_reviewer'])
        self.assert_code('role_forbidden',lambda:self.remove(approved,command,self.member))
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_editor','graphics_reviewer'])
        result=self.remove(approved,command,self.member)
        local=result['graphic']['localization']
        self.assertIsNone(local['approved_version_id'])
        self.assertEqual(local['current_version_id'],newer['version']['id'])
        self.assertEqual(local['status'],'in_progress')
        archive,_,manifest=self.service.export(self.admin,self.project,dict(locale='pl',graphic_ids=[],mode='approved',include_originals=False))
        archive.close();self.assertEqual(manifest['files'],[])

    def test_cas_and_role_revocation_rollback_everything(self):
        saved=self.localized(self.create());body=self.deletion(saved);gid=saved['graphic']['id']
        for field in ('expected_revision','expected_review_revision','expected_localization_revision'):
            self.assert_code('conflict',lambda:self.remove(saved,body|{field:body[field]+1}))
        self.runtime.projects.assign(1,self.project,2,remove=True)
        self.assert_code('forbidden',lambda:self.remove(saved,body,self.member))
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_version_deletions').fetchone()[0],0)
        self.remove(saved,body)
        self.assert_code('gone',lambda:self.service.review(self.admin,self.project,gid,saved['version']['id'],dict(
            operation_id=uuid4().hex,expected_revision=0,expected_source_version_id=saved['graphic']['current_source_version_id'],state='in_review')))
        with self.service.work(write=True) as work:
            with self.assertRaises(sqlite3.IntegrityError):
                work.connection.execute('UPDATE project_graphic_localizations SET current_version_id=? WHERE graphic_id=?',
                    (saved['version']['id'],gid))

    def test_approved_current_clears_delivery_and_fences_prepared_local_editor_and_upload(self):
        original=self.create();approved=self.review(self.review(self.localized(original),'in_review'),'approved')
        gid=approved['graphic']['id'];vid=approved['version']['id'];before=self.service.read(self.admin,self.project,gid)['graphic']
        result=self.remove(approved)
        self.assertEqual(result['graphic']['status'],'todo')
        self.assertIsNone(result['graphic']['localization']['current_version_id'])
        self.assertIsNone(result['graphic']['localization']['approved_version_id'])
        self.assert_code('conflict',lambda:self.service.local_edit_snapshot(self.admin,self.project,graphic_id=gid,
            version_id=vid,expected_graphic_revision=before['revision'],expected_source_version_id=before['current_source_version_id']))
        self.assert_code('conflict',lambda:self.service.upload_version(self.admin,self.project,gid,dict(operation_id=uuid4().hex,
            expected_revision=before['revision'],kind='localized',locale='pl',source_version_id=before['current_source_version_id']),
            BytesIO(png('green')),'pending.png'))
        with self.service.work() as work:
            self.assertEqual(work.graphics.version(self.project,gid,vid,include_deleted=True)['review_state'],'approved')
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_reviews WHERE version_id=?',(vid,)).fetchone()[0],2)

    def test_http_deletion_requires_csrf_edit_permission_and_strict_cas(self):
        saved=self.localized(self.create());url='/api/v1/projects/'+self.project+'/graphics/'+saved['graphic']['id']+'/versions/'+saved['version']['id']+'/delete'
        client=self.runtime.app.test_client();fixture.authenticate(client)
        body=self.deletion(saved)
        self.assertEqual(client.post(url,json=body,headers={'X-CSRF-Token':'invalid'}).status_code,403)
        self.assertEqual(client.post(url,json=body|{'extra':'not allowed'}).status_code,400)
        self.assertEqual(client.post(url,json=body).status_code,200)
        self.assertEqual(client.post(url,json=body).status_code,200)
        self.assertEqual(client.get(url.removesuffix('/delete')).status_code,410)
        image=client.get(url.removesuffix('/delete')+'/download')
        self.assertEqual(image.status_code,200);self.assertEqual(image.data,self.blue)
