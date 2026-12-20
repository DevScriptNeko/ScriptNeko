"""Graphics roles cannot edit dialogue data; notifications follow live scope."""
from io import BytesIO
import json
import sqlite3
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import test_plugin_app as fixture
from test_project_graphics import png
from scriptneko.services.edits import Actor, Edit, EditError
from scriptneko.adapters.persistence.migrations import migrate, MIGRATIONS
from scriptneko.adapters.persistence.sqlite import connect


class GraphicsPermissionsMigrationTests(unittest.TestCase):
    def test_existing_implicit_translator_grants_become_explicit_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'data.sqlite'
            migrate(path,migrations=MIGRATIONS[:54])
            pid=uuid4().hex
            with connect(path) as conn:
                conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',(pid,'Roles','roles','{}'))
                for uid,role in ((1,'admin'),(2,'translator'),(3,'translator'),(4,'translator')):
                    conn.execute('INSERT INTO translator_users(id,username,password_hash,role) VALUES (?,?,?,?)',(uid,'u'+str(uid),'fixture',role))
                    conn.execute('INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (?,?,1)',(uid,pid))
                conn.execute("INSERT INTO translator_user_roles(user_id,role) VALUES (3,'proofreader')")
                conn.execute("INSERT INTO translator_user_project_roles(user_id,project_id,role) VALUES (4,?,'editor')",(pid,))
                conn.commit()
            self.assertEqual(migrate(path),len(MIGRATIONS)-54)
            self.assertEqual(migrate(path),0)
            with connect(path) as conn:
                self.assertEqual([tuple(row) for row in conn.execute('SELECT user_id,role FROM translator_user_project_roles ORDER BY user_id')],[(2,'translator'),(4,'editor')])
                self.assertEqual([tuple(row) for row in conn.execute('SELECT user_id,role FROM translator_user_roles')],[(3,'proofreader')])
                self.assertEqual(conn.execute('SELECT metadata FROM projects').fetchone()[0],'{}')
                self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')),[])


class GraphicsCollaborationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.project=fixture.project_id('Fixture')
        fixture.set_project_features('Fixture',allow_graphics=True)
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_editor'])
        self.admin,self.member=self.runtime.app.test_client(),self.runtime.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member,admin=False)
        self.service=self.runtime.project_graphics

    def asset(self):
        return self.service.import_asset(Actor(1),self.project,dict(operation_id=uuid4().hex,name='Menu'),BytesIO(png()),'menu.png')

    def test_graphics_only_permissions_do_not_allow_text_on_any_surface_or_retry(self):
        pid,did=fixture.document('Fixture','roles.json')
        self.runtime.editing.import_units(Actor(1),pid,did,[dict(unit_id='one',source_text='Hello',order=0)])
        entry=next(row for row in self.runtime.editing.entries(pid) if row['document_id']==did)
        command=dict(operation_id=uuid4().hex,expected_revision=0,changes={'target_text':'Should not save'})
        for roles in (['graphics_editor'],['graphics_reviewer'],['graphics_editor','graphics_reviewer']):
            self.runtime.projects.assign(1,self.project,2,roles=roles)
            for surface in ('editor','native','review','mcp'):
                with self.assertRaises(EditError,msg=surface) as caught:
                    self.runtime.edits.apply(Actor(2),[Edit(pid,did,entry['id'],0,command['changes'])],command['operation_id'],surface=surface)
                self.assertEqual(caught.exception.code,'role_forbidden')
            with self.assertRaises(EditError):
                self.runtime.editing.import_units(Actor(2),pid,did,[dict(unit_id='injected',source_text='No',order=1)])
            with self.assertRaises(EditError) as caught:
                self.runtime.file_workflow.update(Actor(2),pid,did,dict(operation_id=uuid4().hex,revision=0,status='untranslated'))
            self.assertEqual(caught.exception.code,'role_forbidden')
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        saved=self.runtime.edits.update_entry(Actor(2),pid,did,entry['id'],command)
        self.assertEqual(saved['entries'][0]['target_text'],'Should not save')
        self.runtime.projects.assign(1,self.project,2,roles=['graphics_editor'])
        with self.assertRaises(EditError) as caught:
            self.runtime.edits.update_entry(Actor(2),pid,did,entry['id'],command)
        self.assertEqual(caught.exception.code,'role_forbidden')

    def test_mentions_link_to_graphic_and_do_not_expose_disabled_or_revoked_target(self):
        created=self.asset()
        comment=self.service.add_comment(Actor(1),self.project,created['graphic']['id'],dict(operation_id=uuid4().hex,body='@"fixture-member" Review this',version_id=created['version']['id']))
        response=self.member.get('/api/v1/notifications')
        self.assertEqual(response.status_code,200,response.json)
        row=response.json['notifications'][0]
        self.assertEqual(row['target_kind'],'graphic')
        self.assertTrue(row['target_available'])
        self.assertIn('#tab=graphics',row['editor_url'])
        self.assertIn(comment['comment']['id'],row['editor_url'])
        notification_id=row['id']
        with fixture.data().connection() as conn:
            original=dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE id=?',(notification_id,)).fetchone())
        fixture.set_project_features('Fixture',allow_graphics=False)
        hidden=self.member.get('/api/v1/notifications')
        self.assertEqual(hidden.status_code,200,hidden.json)
        self.assertEqual(hidden.json['notifications'],[])
        self.assertEqual(hidden.json['unread'],0)
        self.assertEqual(self.member.put(f'/api/v1/notifications/{notification_id}/read-state',json={'read':True}).status_code,404)
        with fixture.data().connection() as conn:
            self.assertEqual(dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE id=?',(notification_id,)).fetchone()),original)
        fixture.set_project_features('Fixture',allow_graphics=True)
        restored=self.member.get('/api/v1/notifications')
        self.assertEqual(restored.status_code,200,restored.json)
        self.assertEqual(restored.json['unread'],1)
        self.assertEqual([item['id'] for item in restored.json['notifications']],[notification_id])
        self.assertTrue(restored.json['notifications'][0]['target_available'])
        self.runtime.projects.assign(1,self.project,2,remove=True)
        revoked=self.member.get('/api/v1/notifications')
        self.assertEqual(revoked.status_code,200,revoked.json)
        self.assertEqual(revoked.json['notifications'],[])
        self.assertEqual(revoked.json['unread'],0)

    def test_notification_storage_rejects_cross_project_graphics_and_preserves_read_state(self):
        created=self.asset()
        gid=created['graphic']['id']
        comment=self.service.add_comment(Actor(1),self.project,gid,dict(operation_id=uuid4().hex,body='@"fixture-member" Test'))
        nid=self.member.get('/api/v1/notifications').json['notifications'][0]['id']
        self.assertEqual(self.member.put('/api/v1/notifications/'+str(nid)+'/read-state',json={'read':True}).status_code,200)
        other=self.runtime.projects.create(1,{'folder':'CrossGraphic','name':'Other'})['id']
        with fixture.data().connection() as conn:
            snapshot=dict(version=1,project_id=other,project_folder='CrossGraphic',graphic_id=gid,version_id=None,comment_id=comment['comment']['id'])
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('INSERT INTO translator_editor_notifications(user_id,project_id,target_kind,context_snapshot,message) VALUES (2,?,?,?,?)',(other,'graphic',json.dumps(snapshot),'Wrong'))

    def test_task_projections_never_disclose_graphic_links_to_guests_or_nonmembers(self):
        created=self.asset()
        task=self.service.task(Actor(1),self.project,created['graphic']['id'],dict(operation_id=uuid4().hex,task=dict(title='Localize graphic',assign_everyone=True)))['link']['task_id']
        with self.runtime.tasks.work() as work:
            self.assertEqual(len(work.tasks.graphic_links(self.project,task,2)),1)
            self.assertEqual(work.tasks.graphic_links(self.project,task,None),[])
        self.runtime.projects.assign(1,self.project,2,remove=True)
        with self.runtime.tasks.work() as work:
            self.assertEqual(work.tasks.graphic_links(self.project,task,2),[])
