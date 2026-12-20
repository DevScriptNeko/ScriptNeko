from fixture_data import fixture_project_id
from scriptneko.services.guest_entry import guest_grant_key
"""File group authority, CAS and receipt semantics against real SQLite (local/team)."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import uuid4
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.file_groups import FileGroupsRepository


def operation(**values):
    return dict(operation_id=uuid4().hex, **values)


class FileGroupScenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        self.guest = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))['id']
        self.base = f'/api/v1/projects/{self.project}/file-groups'
        fixture.data().grant(2, 'Fixture', 1)
        self.other = self.runtime.projects.create(1, {'folder': 'Other', 'name': 'Other'})['id']

    def groups(self):
        return self.admin.get(self.base).json['groups']

    def create(self, name='First', keys=None):
        body = operation(name=name, file_keys=keys or [])
        response = self.admin.post(self.base, json=body)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['group'], body

    def test_identity_collision_and_scoped_delete_without_implicit_upsert(self):
        group, body = self.create('Chapter "one" <literal>', ["Bob's.json", 'a.json'])
        identity = group['id']; url = f'{self.base}/{identity}'
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_editor_file_groups SET sort_order=7 WHERE id=?', (identity,))
        update = operation(name='Renamed', file_keys=['a.json', 'a.json'], revision=0)
        response = self.admin.put(url, json=update)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.groups(), [dict(id=identity, group_name='Renamed', file_keys=['a.json'], sort_order=7, revision=1)])
        self.create('Taken')
        self.assertEqual(self.admin.put(url, json=operation(name='Taken', file_keys=[], revision=1)).status_code, 409)
        self.assertEqual(self.admin.post(self.base, json=operation(name='Renamed', file_keys=[])).status_code, 409)
        self.assertEqual(next(g for g in self.groups() if g['id']==identity)['file_keys'], ['a.json'])
        foreign = f'/api/v1/projects/{self.other}/file-groups/{identity}'
        self.assertEqual(self.admin.put(foreign, json=update).status_code, 409)  # operation ID has another fingerprint
        self.assertEqual(self.admin.put(foreign, json=update | {'operation_id': uuid4().hex}).status_code, 404)
        self.assertEqual(self.admin.delete(foreign, json=operation(revision=1)).status_code, 404)
        delete = operation(revision=1)
        self.assertEqual(self.admin.delete(url, json=delete).status_code, 200)
        self.assertEqual(self.admin.delete(url, json=delete).status_code, 200)
        self.assertEqual(self.admin.delete(url, json=operation(revision=1)).status_code, 404)
        self.assertEqual(self.admin.put(url, json=update | {'operation_id': uuid4().hex}).status_code, 404)
        for method, suffix in [('GET',''),('POST',''),('PUT','/1'),('DELETE','/1')]:
            self.assertEqual(self.admin.open('/editor/Fixture/api/groups'+suffix, method=method, json={}).status_code,404)

    def test_validation_and_unknown_fields(self):
        valid = operation(name='Valid', file_keys=['sub/a.json'])
        for payload in [[], None, {}, valid | {'name': 12}, valid | {'name': ' '},
                        valid | {'name': 'a'*256}, valid | {'name': chr(0)}, valid | {'name': chr(0xD800)},
                        valid | {'file_keys': 'a.json'}, valid | {'file_keys': [42]},
                        valid | {'file_keys': ['../outside.json']}, valid | {'file_keys': ['/abs.json']},
                        valid | {'file_keys': ['C:/a.json']}, valid | {'file_keys': ['a//b']},
                        valid | {'file_keys': [chr(0xD800)]}, valid | {'file_keys': ['a']*10001},
                        valid | {'create_only': True}, valid | {'revision': 0},
                        valid | {'operation_id': 'short'}, valid | {'operation_id': None}]:
            with self.subTest(payload_type=type(payload)):
                self.assertEqual(self.admin.post(self.base, json=payload).status_code, 400)
        self.assertEqual(self.groups(), [])
        group, _ = self.create()
        for revision in [True, -1, 1.2, '0', None, 1<<63]:
            self.assertEqual(self.admin.put(f'{self.base}/{group["id"]}',json=valid | {'revision':revision}).status_code,400)
        self.assertEqual(self.admin.get(self.base+'?user_id=1').status_code,400)
        self.assertEqual(self.admin.post('/api/v1/projects/missing/file-groups',json=valid).status_code,404)
        raw = self.app.test_client(); fixture.authenticate(raw)
        self.assertEqual(raw.post(self.base, data=json.dumps(valid), content_type='application/json',headers={'X-CSRF-Token':'invalid'}).status_code,403)

    def test_permissions_guest_stamp_revocation_and_replay_authority(self):
        group, body = self.create()
        self.assertEqual(self.member.get(self.base).status_code,200)
        fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=True)
        self.assertEqual(self.guest.get(self.base).status_code,200)
        for client in [self.member,self.guest]:
            for method,suffix in [('POST',''),('PUT',f'/{group["id"]}'),('DELETE',f'/{group["id"]}')]:
                self.assertEqual(client.open(self.base+suffix,method=method,json=body).status_code,403)
        fixture.patch_guest_policy(self.admin,'Fixture',password='synthetic-password')
        self.assertEqual(self.guest.get(self.base).status_code,401)
        with self.guest.session_transaction() as session:
            session[guest_grant_key(fixture.project_id('Fixture'))]=fixture.password_guest_stamp('Fixture')
        self.assertEqual(self.guest.get(self.base).status_code,200)
        fixture.patch_guest_policy(self.admin,'Fixture',password='rotated-password')
        self.assertEqual(self.guest.get(self.base).status_code,401)
        fixture.patch_guest_policy(self.admin,'Fixture',allow_guest_edit=False)
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.member.get(self.base).status_code,403)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
        self.assertEqual(self.admin.post(self.base,json=body).status_code,403)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET role='admin',is_active=0 WHERE id=1")
        with self.assertRaises(EditError) as caught:
            self.runtime.file_groups.mutate(Actor(1),self.project,'create',body)
        self.assertEqual(caught.exception.code,'forbidden')

    def test_replay_survives_later_edits_and_delete_but_not_retired_project(self):
        group, create = self.create(); url=f'{self.base}/{group["id"]}'
        update=operation(name='Changed',file_keys=['missing.json'],revision=0)
        edited=self.admin.put(url,json=update)
        self.assertEqual(edited.status_code,200)
        self.assertEqual(self.admin.put(url,json=update).json,edited.json)
        self.assertEqual(self.admin.post(self.base,json=create).json['group'],group)
        self.assertEqual(self.groups()[0]['revision'],1)
        self.assertEqual(self.admin.put(url,json=update | {'name':'Overwrite'}).json['code'],'operation_conflict')
        self.assertEqual(self.admin.put(url,json=operation(name='Stale',file_keys=[],revision=0)).status_code,409)
        self.assertEqual(self.admin.delete(url,json=operation(revision=0)).status_code,409)
        self.admin.delete(url,json=operation(revision=1))
        self.assertEqual(self.admin.post(self.base,json=create).json['group'],group)
        self.assertEqual(self.groups(),[])
        with fixture.data().connection() as conn:
            conn.execute('UPDATE projects SET metadata=NULL WHERE id=?',(self.project,))
        self.assertEqual(self.admin.post(self.base,json=create).status_code,404)

    def test_atomic_rollback_and_sanitized_storage_errors(self):
        for method in ['POST','PUT','DELETE']:
            group, _ = self.create('Fixture '+method)
            target=self.base if method=='POST' else f'{self.base}/{group["id"]}'
            body=operation(name='Changed '+method,file_keys=['new-missing-'+method+'.json'])
            if method=='PUT':body['revision']=0
            if method=='DELETE':body=operation(revision=0)
            before=self.groups()
            with fixture.data().connection() as conn:
                documents_before = [tuple(row) for row in conn.execute('SELECT id,project_id,file_key FROM documents ORDER BY id')]
            with patch.object(FileGroupsRepository,'record',side_effect=sqlite3.OperationalError('private database detail')):
                result=self.admin.open(target,method=method,json=body)
            self.assertEqual(result.status_code,503)
            self.assertNotIn('private',result.get_data(as_text=True))
            self.assertEqual(self.groups(),before)
            with fixture.data().connection() as conn:
                self.assertEqual([tuple(row) for row in conn.execute('SELECT id,project_id,file_key FROM documents ORDER BY id')], documents_before)
            self.assertEqual(self.admin.open(target,method=method,json=body).status_code,200)

    def test_openapi_matches_success_error_and_expired_session(self):
        from jsonschema import Draft202012Validator
        document=json.loads((Path(__file__).resolve().parents[1]/'schemas/file-groups.openapi.json').read_text(encoding='utf-8'))
        def validate(name,value):
            Draft202012Validator(document | {'$ref':'#/components/schemas/'+name}).validate(value)
        group,body=self.create();validate('Create',body)
        validate('List',self.admin.get(self.base).json)
        validate('Saved',self.admin.post(self.base,json=body).json)
        url=f'{self.base}/{group["id"]}'
        update=operation(name='New name',file_keys=[],revision=0)
        validate('Update',update);validate('Saved',self.admin.put(url,json=update).json)
        validate('Error',self.admin.put(url,json=operation(name='Stale',file_keys=[],revision=0)).json)
        delete=operation(revision=1);validate('Delete',delete)
        validate('Deleted',self.admin.delete(url,json=delete).json)
        validate('Error',self.member.post(self.base,json=body).json)
        validate('Error',self.admin.post(self.base,json={}).json)
        with self.admin.session_transaction() as session:session['user_id']=999999
        validate('Error',self.admin.get(self.base).json)

    def test_concurrent_create_retry_and_conditional_updates(self):
        service=self.runtime.file_groups; actor=Actor(1)
        create=operation(name='Concurrent',file_keys=['a.json'])
        def call(action,body,identity=None):
            try:return service.mutate(actor,self.project,action,body,identity)
            except EditError as error:return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:call('create',create),range(2)))
        self.assertEqual(results[0],results[1]);self.assertEqual(len(self.groups()),1)
        identity=results[0]['group_id']
        writes=[operation(name=name,file_keys=[],revision=0) for name in ['Winner A','Winner B']]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda body:call('update',body,identity),writes))
        self.assertEqual(sum(isinstance(r,dict) for r in results),1)
        self.assertIn('conflict',results); self.assertEqual(self.groups()[0]['revision'],1)


class LocalFileGroupTests(FileGroupScenarios,fixture.AppTestCase):
    profile='local'


class TeamFileGroupTests(FileGroupScenarios,fixture.AppTestCase):
    profile='team'
