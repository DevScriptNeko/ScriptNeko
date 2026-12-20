"""Activity/info contract on isolated local and team installations."""
from fixture_data import FixtureData
import test_plugin_app as fixture
from uuid import uuid4
from scriptneko.services.edits import Actor

class Scenarios:
    def setUp(self):
        self.app=fixture.application.app; self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.admin=self.app.test_client();self.member=self.app.test_client()
        fixture.authenticate(self.admin);fixture.authenticate(self.member,admin=False)
        self.runtime=fixture.application._get_current_object()
        fixture.data().grant(2,'Fixture',1)

    def test_info_rejects_invalid_payloads_and_retains_saved_text(self):
        url=fixture.project_info_url('Fixture')
        revision=self.admin.get(url).json['revision']
        saved=self.admin.patch(url,json={'info_text':'  Literal <text>  ','revision':revision})
        self.assertEqual(saved.status_code,200)
        revision=saved.json['revision']
        for value in [[],{}, {'info_text':None},{'info_text':1},{'info_text':False},{'info_text':[]}]:
            self.assertEqual(self.admin.patch(url,json=value).status_code,400)
            self.assertEqual(self.member.get(url).json['info_text'],'Literal <text>')
        self.assertEqual(self.member.patch(url,json={'info_text':'No','revision':revision}).status_code,403)
        self.assertEqual(self.admin.patch('/api/v1/projects/missing/info',json={'info_text':'No','revision':revision}).status_code,404)
        self.assertEqual(self.admin.patch(url,json={'info_text':'','revision':revision}).status_code,200)
        self.assertEqual(self.member.get(url).json['info_text'],'')

    def test_history_bounds_acl_and_stable_pages(self):
        self.runtime.editing.import_units(Actor(1),*FixtureData(self.runtime.paths.database).document('Fixture', "Bob's.json"),[{'unit_id':'one','source_text':'Hi','order':0}])
        entry=self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', "Bob's.json"))[0]['id']
        for i in range(5):
            self.admin.post(fixture.discussion_url('Fixture', entry),json={'text':str(i), 'operation_id':uuid4().hex})
        url=fixture.discussion_url('Fixture')
        for query in ['limit=-1','limit=0','limit=oops','offset=-1','offset=no']:
            self.assertEqual(self.admin.get(url+'?'+query).status_code,400)
        self.assertEqual(self.member.get(url).status_code,403)
        self.assertEqual(self.admin.get('/api/v1/projects/missing/activity').status_code,404)
        rows=[self.admin.get(url+f'?limit=1&offset={i}').json['edits'][0] for i in range(5)]
        self.assertEqual([r['comment_text'] for r in rows],['4','3','2','1','0'])
        self.assertEqual(self.admin.get(url+'?offset=100').json['edits'],[])

class LocalTests(Scenarios,fixture.AppTestCase):
    profile='local'
class TeamTests(Scenarios,fixture.AppTestCase):
    profile='team'
