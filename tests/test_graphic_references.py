"""Scoped name-only graphics references and real notifications for quoted mentions."""
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
from test_project_graphics import png
from scriptneko.services.edits import Actor


class GraphicReferenceTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project = fixture.project_id('Fixture')
        fixture.set_project_features('Fixture', allow_graphics=True)
        self.runtime.projects.assign(1, self.project, 2, roles=['graphics_editor'])
        self.admin, self.member, self.guest = (self.runtime.app.test_client() for _ in range(3))
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.graphics = self.runtime.project_graphics
        self.base = '/api/v1/projects/' + self.project + '/graphics/references'

    def asset(self, name):
        return self.graphics.import_asset(Actor(1), self.project,
            dict(operation_id=uuid4().hex, name=name), BytesIO(png()), 'menu.png')

    def test_name_only_batch_order_search_bounds_archive_purge_and_foreign_ids(self):
        first, second = self.asset('Menu <img src=x>'), self.asset('Menu Settings')
        ids = [second['graphic']['id'], first['graphic']['id']]
        response = self.member.get(self.base, query_string={'ids':','.join(ids)})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual([row['id'] for row in response.json['references']], ids)
        self.assertEqual(set(response.json['references'][0]), {'id','name','archived'})
        schema = json.loads((Path(__file__).parents[1]/'schemas/project-graphics.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema | {'$ref':'#/components/schemas/GraphicReferences'}).validate(response.json)
        search = self.member.get(self.base, query_string={'q':'Menu','limit':'1'}).json
        self.assertEqual(len(search['references']), 1)
        self.assertTrue(search['has_more'])
        self.assertEqual(self.member.get(self.base,query_string={'q':"' OR 1=1 --"}).json['references'], [])
        self.assertEqual(self.member.get(self.base,query_string={'ids':uuid4().hex}).json['references'], [])
        other = self.runtime.projects.create(1, dict(folder='ForeignRefs',name='Foreign'))['id']
        fixture.set_project_features('ForeignRefs', allow_graphics=True)
        self.assertEqual(self.admin.get(self.base.replace(self.project,other),query_string={'ids':ids[0]}).json['references'], [])
        archived = self.graphics.archive(Actor(1),self.project,second['graphic']['id'],
            dict(operation_id=uuid4().hex,expected_revision=second['graphic']['revision'],archived=True))
        self.assertEqual(len(self.member.get(self.base,query_string={'q':'Menu'}).json['references']),1)
        self.assertTrue(self.member.get(self.base,query_string={'ids':ids[0]}).json['references'][0]['archived'])
        self.graphics.purge(Actor(1),self.project,second['graphic']['id'],
            dict(operation_id=uuid4().hex,expected_revision=archived['graphic']['revision'],confirm=True))
        self.assertEqual(self.member.get(self.base,query_string={'ids':ids[0]}).json['references'], [])
        for query in ({'ids':ids[0]+','+ids[0]},{'ids':'123'},{'ids':ids[0],'q':'Menu'},
                      {'ids':','.join(uuid4().hex for _ in range(51))},{'limit':'51'},
                      {'limit':'-1'},{'q':'x'*201},{'q':'Menu','unknown':'1'}):
            self.assertEqual(self.admin.get(self.base,query_string=query).status_code,400,query)

    def test_guest_disabled_revoked_and_inactive_requests_never_return_names(self):
        created=self.asset('Private asset')
        args={'ids':created['graphic']['id']}
        self.assertEqual(self.guest.get(self.base,query_string=args).status_code,401)
        fixture.set_project_features('Fixture',allow_graphics=False)
        disabled=self.member.get(self.base,query_string=args)
        self.assertEqual((disabled.status_code,disabled.json['code']),(409,'disabled'))
        self.assertNotIn('references',disabled.json)
        fixture.set_project_features('Fixture',allow_graphics=True)
        self.runtime.projects.assign(1,self.project,2,remove=True)
        revoked=self.member.get(self.base,query_string=args)
        self.assertEqual(revoked.status_code,403)
        self.assertNotIn('Private asset',revoked.get_data(as_text=True))
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
        self.assertNotEqual(self.admin.get(self.base,query_string=args).status_code,200)

    def test_graphic_mentions_notify_fixture_member_once_and_preserve_canonical_text(self):
        created=self.asset('Menu')
        text='@"fixture-member" Please inspect $'+created['graphic']['id']
        body=dict(operation_id=uuid4().hex,body=text)
        first=self.graphics.add_comment(Actor(1),self.project,created['graphic']['id'],body)
        self.assertEqual(self.graphics.add_comment(Actor(1),self.project,created['graphic']['id'],body),first)
        self.assertEqual(first['comment']['body'],text)
        notifications=self.member.get('/api/v1/notifications').json['notifications']
        self.assertEqual(len(notifications),1)
        self.assertEqual(notifications[0]['target_kind'],'graphic')
        self.assertIn('#tab=graphics',notifications[0]['editor_url'])
