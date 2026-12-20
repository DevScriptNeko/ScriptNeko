"""Document review commands against real isolated local/team applications."""
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import uuid4
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.edits import EditsRepository


class ReviewEditScenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.admin.put(fixture.project_member_url(self.admin, 'Fixture', 2))
        self.runtime.projects.assign(1,fixture.project_id('Fixture'),2,roles=['translator'])
        self.runtime.editing.import_units(Actor(1), *fixture.document('Fixture', 'a.json'), [
            {'unit_id':'one', 'source_text':'Hello', 'order':0},
            {'unit_id':'two', 'source_text':'Bye', 'order':1}])
        self.runtime.editing.import_units(Actor(1), *fixture.document('Fixture', 'b.json'), [{'unit_id':'other', 'source_text':'Other', 'order':0}])
        self.rows = self.runtime.editing.entries(*fixture.document('Fixture', 'a.json'))
        self.other = self.runtime.editing.entries(*fixture.document('Fixture', 'b.json'))[0]
        self.url = fixture.review_edit_url('Fixture', self.rows[0]['id'])

    def body(self):
        return {'operation_id':uuid4().hex, 'edits':[
            {'id':row['id'], 'expected_revision':row['revision'], 'target_text':'<literal> 日本語 '+str(index)}
            for index, row in enumerate(self.rows)]}

    def current(self):
        return self.runtime.editing.entries(*fixture.document('Fixture', 'a.json'))

    def test_atomic_receipt_replay_and_current_acl(self):
        body = self.body()
        saved = self.member.post(self.url, json=body, headers={'X-Forwarded-For':'203.0.113.10'}, environ_overrides={'wsgi.url_scheme':'https'})
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertTrue(all(row['revision']==1 and row['last_edited_by']==2 and row['last_edited_ip']=='127.0.0.1' for row in saved.json['entries']))
        next_body = self.body()
        for row in next_body['edits']:
            row.update(expected_revision=1, target_text='Newer')
        self.assertEqual(self.admin.post(self.url, json=next_body).status_code, 200)
        self.assertEqual(self.member.post(self.url, json=body).json, saved.json)
        self.assertTrue(all(row['target_text']=='Newer' for row in self.current()))
        changed = self.body() | {'operation_id':body['operation_id']}
        changed['edits'][0]['target_text'] = 'different intent'
        self.assertEqual(self.member.post(self.url, json=changed).json['code'], 'operation_conflict')
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.member.post(self.url, json=body).status_code, 403)
        fixture.patch_guest_policy(self.admin, 'Fixture', allow_guest_edit=True)
        self.assertEqual(self.guest.post(self.url, json=self.body()).status_code, 401)

    def test_one_stale_or_locked_row_rejects_entire_batch(self):
        body = self.body()
        row = self.rows[1]
        fixture.patch_entry(self.admin, 'Fixture', {'id':row['id'], 'content':'Concurrent', 'expected_revision':0, 'operation_id':uuid4().hex})
        conflict = self.member.post(self.url, json=body)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json['current']['id'], row['id'])
        self.assertEqual(self.current()[0]['revision'], 0)
        self.admin.patch(fixture.entry_edit_url('Fixture', row['id']), json={'changes':{'is_locked':True},'expected_revision':1,'operation_id':uuid4().hex})
        body['edits'][1]['expected_revision'] = 2
        self.assertEqual(self.member.post(self.url, json=body).status_code, 423)
        self.assertEqual(self.current()[0]['revision'], 0)

    def test_foreign_document_project_duplicate_and_invalid_body(self):
        body = self.body()
        foreign = self.body(); foreign['edits'][1]['id'] = self.other['id']
        self.assertEqual(self.admin.post(self.url, json=foreign).status_code, 404)
        self.runtime.projects.create(1, {'folder':'Other', 'name':'Other'})
        self.runtime.editing.import_units(Actor(1),*fixture.document('Other', 'a.json'),[{'unit_id':'x','source_text':'Other','order':0}])
        foreign['edits'][1]['id'] = self.runtime.editing.entries(fixture.project_id('Other'))[0]['id']
        self.assertEqual(self.admin.post(self.url, json=foreign).status_code, 404)
        invalid = [None, [], {}, body|{'surface':'import'}, body|{'actor':1}, body|{'edits':[]}, body|{'edits':[body['edits'][0]]*2}]
        for field,value in [('id',True),('id',2**64),('expected_revision',True),('expected_revision',-1),('target_text',None),('target_text','\ud800'),('target_text','x'*1000001),('source_text','no')]:
            bad = self.body(); bad['edits'][0][field] = value; invalid.append(bad)
        for bad in invalid:
            self.assertIn(self.admin.post(self.url,json=bad).status_code, (400,428))
        missing = self.body(); del missing['edits'][0]['expected_revision']
        self.assertEqual(self.admin.post(self.url,json=missing).status_code,428)
        self.assertEqual(self.admin.post(self.url+'?surface=editor',json=body).status_code,400)
        self.assertEqual(self.admin.post(self.url,json=body,headers={'X-CSRF-Token':''}).status_code,403)
        self.assertEqual(self.admin.post(self.url,data='{',content_type='application/json').status_code,400)
        self.assertEqual(self.admin.post('/review/save',json={}).status_code,404)
        self.assertTrue(all(row['revision']==0 for row in self.current()))

    def test_validator_and_receipt_failure_roll_back_all_writes(self):
        def validate(event):
            self.assertEqual(event['surface'], 'review')
            if event['entry_id']==self.rows[1]['id']:
                raise EditError('invalid','fixture veto')
        with patch.object(self.runtime.edits,'validate',side_effect=validate):
            self.assertEqual(self.admin.post(self.url,json=self.body()).status_code,400)
        with patch.object(EditsRepository,'record_operation',side_effect=sqlite3.OperationalError('private fixture detail')):
            result = self.admin.post(self.url,json=self.body())
        self.assertEqual(result.status_code,503)
        self.assertNotIn('private fixture detail',str(result.json))
        self.assertTrue(all(row['revision']==0 for row in self.current()))
        with self.runtime.edit_work() as work:
            for table in ('translator_editor_history','edit_operations','edit_outbox'):
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)

    def test_schema_empty_translation_and_read_only_account(self):
        schema = json.loads((Path(__file__).resolve().parents[1]/'schemas/review-edits.openapi.json').read_text(encoding='utf-8'))
        def validate(name,data):
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(data)
        body = self.body(); body['edits'][0]['target_text'] = ''
        validate('Request',body)
        result = self.member.post(self.url,json=body)
        validate('Receipt',result.json)
        stale = self.member.post(self.url,json=self.body())
        self.assertEqual(stale.status_code,409); validate('Error',stale.json)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=2'); work.commit()
        self.assertIn(self.member.post(self.url,json=body).status_code,(401,403))


class LocalReviewEditsTests(ReviewEditScenarios,fixture.AppTestCase):
    profile='local'


class TeamReviewEditsTests(ReviewEditScenarios,fixture.AppTestCase):
    profile='team'
