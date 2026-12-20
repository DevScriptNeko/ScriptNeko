"""Statistics must count canonical entries, not orphan file metadata."""
from fixture_data import FixtureData
import test_plugin_app as fixture
from workflow_fixture import seed_pipeline
from scriptneko.services.edits import Actor


class Scenarios:
    def setUp(self):
        self.app=fixture.application.app;self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.runtime=fixture.application._get_current_object()
        self.admin=self.app.test_client();self.member=self.app.test_client();self.guest=self.app.test_client()
        fixture.authenticate(self.admin);fixture.authenticate(self.member,admin=False)
        fixture.data().grant(2,'Fixture',1)
        self.base=fixture.statistics_url('Fixture', '')

    def test_canonical_counts_independent_stages_unicode_and_history_scope(self):
        sources=['  One  two\nthree\t😀\u00a0four  ','same','', '日本語']
        for key,units in [('a.json',sources[:3]),("Bob's.json",sources[3:])]:
            self.runtime.editing.import_units(Actor(1),*FixtureData(self.runtime.paths.database).document('Fixture', key),[{'unit_id':str(i),'source_text':text,'order':i} for i,text in enumerate(units)])
        entries=self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))+self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', "Bob's.json"))
        with fixture.data().connection() as conn:
            for e,status,target in zip(entries,['translated','edited','untranslated','approved'],['tłumaczenie','same','','翻訳']):
                conn.execute('UPDATE translator_editor_entries SET entry_status=?,target_text=?,speaker=? WHERE id=?',(status,target,"Bob's <literal>",e['id']))
            for uid,date in [(1,'now'),(2,'now'),(None,'now'),(1,'-40 days'),(2,'+2 days')]:
                conn.execute("INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text,edited_at) VALUES (?,?,?, ?,datetime('now',?))",(entries[0]['id'],uid,'','text','0 days' if date=='now' else date))
        self.runtime.discussion.add(Actor(2),entries[0]['project_id'],entries[0]['id'],{'text':'Comment','operation_id':'statistics-comment'})
        self.runtime.projects.create(1,{'folder':'Other','name':'Other'})
        self.runtime.editing.import_units(Actor(1),*FixtureData(self.runtime.paths.database).document('Other', 'a.json'),[{'unit_id':'foreign','source_text':'Foreign words','order':0}])
        foreign=self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Other', 'a.json'))[0]
        with fixture.data().connection() as conn:
            conn.execute('INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text) VALUES (?,?,?,?)',(foreign['id'],2,'','foreign'))
        with fixture.data().connection() as conn:
            conn.execute("INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,2,'Foreign comment')",(foreign['id'],))
        seed_pipeline('Other','a.json','approved',1)
        seed_pipeline('Fixture','a.json','approved',1)
        for i in range(4):seed_pipeline('Fixture',f'missing-{i}.json','approved',1)
        page=self.member.get(self.base+'page');self.assertEqual(page.status_code,200)
        data=page.json;p=data['project']
        self.assertEqual((p['total_files'],p['completed_files'],p['total_dialogues']),(2,1,4))
        self.assertEqual(p['pipeline_dialogues'],dict.fromkeys(['untranslated','translated','edited','approved'],1))
        self.assertEqual(p['pipeline_files'],{'untranslated':1,'translated':0,'edited':0,'approved':1})
        self.assertEqual((p['total_words'],p['total_chars']),(sum(len(s.split()) for s in sources),sum(map(len,sources))))
        self.assertEqual((p['total_edits'],data['user']['edits'],data['user']['comments']),(5,2,1))
        self.assertEqual(sum(row['cnt'] for row in data['activity']),3)
        self.assertEqual(sum(row['edits'] for row in data['leaderboard']),4)  # guest edit has no account
        overview=self.admin.get(self.base+'summary').json['overview']
        self.assertEqual((overview['total'],overview['translated'],overview['file_count']),(4,2,2))

    def test_empty_project_and_publication_validation_access_and_immediate_revoke(self):
        empty=self.admin.get(self.base+'summary').json['overview']
        for key in ['total','translated','file_count','speaker_count','source_chars','target_chars']:self.assertEqual(empty[key],0,key)
        for suffix in ['summary','page']:self.assertEqual(self.guest.get(self.base+suffix).status_code,401)
        self.assertEqual(fixture.patch_project_features(self.admin, 'Fixture', stats_public=True).status_code,200)
        for suffix in ['summary','page']:self.assertEqual(self.guest.get(self.base+suffix).status_code,200)
        self.assertIsNone(self.guest.get(self.base+'page').json['user'])
        self.assertEqual(fixture.patch_project_features(self.admin, 'Fixture', stats_public=False).status_code,200)
        for suffix in ['summary','page']:self.assertEqual(self.guest.get(self.base+suffix).status_code,401)
        fixture.data().revoke(2,'Fixture')
        self.assertEqual(self.member.get(self.base+'page').status_code,403)


class LocalStatsTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamStatsTests(Scenarios,fixture.AppTestCase):
    profile='team'
