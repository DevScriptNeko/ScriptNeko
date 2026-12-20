"""Recipes/v1 acceptance: actual sessions/storage, local and team profiles."""
import json
from uuid import uuid4
from unittest.mock import patch
from pathlib import Path
import test_plugin_app as fixture
from test_recipe_store import recipe
from scriptneko.adapters.recipe_store import RecipeStore
from scriptneko.formats.contracts import FormatError

BASE = '/api/v1/recipes'


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin); fixture.authenticate(self.member, admin=False)

    def command(self, name='Contract', revision=None, **changes):
        return dict(operation_id=str(uuid4()), revision=revision, recipe=recipe(name) | changes)

    def save(self, command):
        return self.admin.post(BASE, json=command)

    def get(self, name='Contract'):
        return self.admin.get(BASE+'/item', query_string={'name':name})

    def remove(self, revision, name='Contract'):
        return dict(operation_id=str(uuid4()), revision=revision, name=name)

    def test_retry_survives_store_recreation_and_never_resurrects_deleted_recipe(self):
        command=self.command();first=self.save(command)
        self.assertEqual(first.status_code,200,first.json)
        self.runtime.recipes.store=RecipeStore(self.runtime.paths.templates,self.runtime.templates.registry)
        self.assertEqual(self.save(command).json,first.json)
        deletion=self.remove(first.json['revision'])
        deleted=self.admin.delete(BASE+'/item',json=deletion)
        self.assertEqual(deleted.status_code,200,deleted.json)
        self.assertEqual(self.admin.delete(BASE+'/item',json=deletion).json,deleted.json)
        self.assertEqual(self.save(command).status_code,409)
        self.assertEqual(self.get().status_code,404)
        recreated=self.save(self.command())
        self.assertEqual(recreated.status_code,200)
        self.assertNotEqual(recreated.json['revision'],first.json['revision'])
        self.assertEqual(self.admin.delete(BASE+'/item',json=deletion).status_code,409)
        self.assertEqual(self.get().status_code,200)

    def test_update_retry_reused_id_conflict_and_aba_are_distinguished(self):
        first=self.save(self.command()).json
        update=self.command(revision=first['revision'],description='Changed')
        result=self.save(update)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.save(update).json,result.json)
        altered={**update,'recipe':{**update['recipe'],'description':'Different'}}
        self.assertEqual(self.save(altered).status_code,409)
        back=self.save(self.command(revision=result.json['revision']))
        self.assertEqual(back.status_code,200,back.json)
        self.assertEqual(self.save(update).status_code,409)
        self.assertNotEqual(back.json['revision'],first['revision'])

    def test_catalog_excludes_samples_and_associations_but_preserves_author_metadata(self):
        data=self.command(author={'nested':[1,True]},folder='author/metadata')
        self.assertEqual(self.save(data).status_code,200)
        result=self.get().json
        self.assertEqual(result['template']['author'],data['recipe']['author'])
        self.assertEqual(result['template']['folder'],'author/metadata')
        listing=self.admin.get(BASE).json
        item=next(t for t in listing['templates'] if t['name']=='Contract')
        self.assertEqual(item['revision'],result['revision'])
        self.assertNotIn('associations',listing);self.assertNotIn('sample_content',item)
        self.assertIsNotNone(self.runtime.templates.get_template('Contract'))

    def test_admin_policy_query_validation_csrf_and_removed_routes(self):
        command=self.command()
        for client,status in [(self.member,403),(self.guest,401)]:
            self.assertEqual(client.get(BASE).status_code,status)
            self.assertEqual(client.get(BASE+'/item?name=Contract').status_code,status)
            self.assertEqual(client.post(BASE,json=command).status_code,status)
            self.assertEqual(client.delete(BASE+'/item',json=self.remove('a'*64)).status_code,status)
        for headers in [{'X-CSRF-Token':''},{'Origin':'https://foreign.invalid'}]:
            self.assertEqual(self.admin.post(BASE,json=command,headers=headers).status_code,403)
        for url in [BASE+'?unexpected=1',BASE+'/item',BASE+'/item?name=A&name=B']:
            self.assertEqual(self.admin.get(url).status_code,400)
        for path,method in [('/templates/list','get'),('/templates/get/Contract','get'),
                            ('/templates/save','post'),('/templates/delete','post')]:
            self.assertEqual(getattr(self.admin,method)(path).status_code,404)

    def test_reauth_after_parser_prevents_publication_and_redacts_diagnostic(self):
        parse=self.runtime.templates.registry.parse
        for diagnostic in [False,True]:
            def revoke(*args):
                result=parse(*args)
                fixture.data().active(1,False)
                if diagnostic: raise FormatError('recipe','PRIVATE SAMPLE')
                return result
            with patch.object(self.runtime.templates.registry,'parse',side_effect=revoke):
                response=self.save(self.command())
            self.assertEqual(response.status_code,401,response.json)
            self.assertNotIn('PRIVATE',response.text)
            fixture.data().active(1,True);fixture.authenticate(self.admin)
            self.assertEqual(self.get().status_code,404)

    def test_reauth_after_read_and_before_retry(self):
        command=self.command();self.save(command)
        original=self.runtime.recipe_store.get
        def revoke(*args):
            result=original(*args);fixture.data().active(1,False);return result
        with patch.object(self.runtime.recipe_store,'get',side_effect=revoke):
            self.assertEqual(self.get().status_code,401)
        fixture.data().active(1,True);fixture.authenticate(self.admin)
        fixture.authenticate(self.admin,admin=False)
        self.assertEqual(self.save(command).status_code,403)

    def test_bounded_input_storage_scan_and_diagnostic(self):
        for payload in [None,[],{}, self.command() | {'unknown':1}, self.command() | {'revision':'bad'},
                        self.command() | {'operation_id':'no'}, self.command(sample_content=3), self.command(name='x'*257)]:
            self.assertEqual(self.save(payload).status_code,400)
        self.assertEqual(self.save(self.command(description='x'*65536)).status_code,413)
        self.assertEqual(self.save(self.command(sample_content='x'*(8*1024*1024+1))).status_code,413)
        with patch('scriptneko.adapters.recipe_store.MAX_FILES',0):
            self.assertEqual(self.admin.get(BASE).status_code,413)
        path=self.runtime.paths.templates/'invalid.json';path.write_bytes(b'{invalid')
        self.assertEqual(self.admin.get(BASE).status_code,400)
        path.unlink()
        with patch.object(self.runtime.templates.registry,'parse',side_effect=FormatError('x'*100,'y'*1000)):
            response=self.save(self.command())
        self.assertEqual(response.status_code,400)
        self.assertLessEqual(len(response.json['diagnostic']['message']),512)

    def test_symlink_rejected_without_reading_target(self):
        with patch.object(Path,'is_symlink',return_value=True):
            self.assertEqual(self.admin.get(BASE).status_code,400)
        with patch.object(Path,'is_junction',return_value=True):
            self.assertEqual(self.get().status_code,400)

    def test_unknown_plugin_failure_is_safe_and_does_not_write(self):
        with patch.object(self.runtime.templates.registry,'parse',side_effect=RuntimeError('SECRET PATH')):
            response=self.save(self.command())
        self.assertEqual(response.status_code,503)
        self.assertNotIn('SECRET',response.text);self.assertEqual(self.get().status_code,404)

    def test_lost_response_after_publication_can_reload_registry_on_retry(self):
        command=self.command()
        with patch.object(self.runtime.recipes,'reload',side_effect=OSError('reload failure')):
            response=self.save(command)
        self.assertEqual(response.status_code,503)
        revision=self.get().json['revision']
        retried=self.save(command)
        self.assertEqual(retried.status_code,200,retried.json)
        self.assertEqual(retried.json['revision'],revision)
        self.assertIsNotNone(self.runtime.templates.get_template('Contract'))

    def test_delete_and_update_with_same_revision_have_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        first=self.save(self.command()).json
        update=self.command(revision=first['revision'],description='New')
        deletion=self.remove(first['revision'])
        def execute(delete):
            client=self.app.test_client();fixture.authenticate(client)
            return (client.delete(BASE+'/item',json=deletion) if delete else client.post(BASE,json=update)).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(execute,[True,False])),[200,409])

    def test_limits_refuse_publication_and_flat_files_are_not_runtime_input(self):
        first=self.save(self.command()).json
        before=self.get().json
        with patch('scriptneko.adapters.recipe_store.MAX_PREVIEW_BYTES',1):
            response=self.save(self.command(revision=first['revision'],description='New'))
        self.assertEqual(response.status_code,413);self.assertEqual(self.get().json,before)
        with patch('scriptneko.adapters.recipe_store.MAX_FILE_BYTES',1):
            self.assertEqual(self.get().status_code,413)
        data=recipe('Legacy');data.pop('sample_content')
        (self.runtime.paths.templates/'legacy.json').write_text(json.dumps(data),encoding='utf-8')
        self.assertEqual(self.get('Legacy').status_code,400)
        self.assertEqual(self.save(self.command(name='Nan',config={'unknown':float('nan')})).status_code,400)

    def test_slow_reload_cannot_replace_a_newer_saved_registry(self):
        from concurrent.futures import ThreadPoolExecutor, TimeoutError
        from threading import Event
        from scriptneko.adapters.format_files import GenericFileTemplate
        revision=self.save(self.command()).json['revision']
        entered, release, submitted = Event(), Event(), Event()
        first = True
        def slow(data, **kwargs):
            nonlocal first
            result=GenericFileTemplate(data, **kwargs)
            if first:
                first=False;entered.set()
                if not release.wait(5): raise AssertionError('Test release missing')
            return result
        def update():
            client=self.app.test_client();fixture.authenticate(client)
            submitted.set()
            return client.post(BASE,json=self.command(revision=revision,description='Newest'))
        with patch('scriptneko.adapters.project_recipes.GenericFileTemplate',side_effect=slow):
            with ThreadPoolExecutor(max_workers=2) as pool:
                old=pool.submit(self.runtime.templates.load_definitions)
                try:
                    self.assertTrue(entered.wait(5))
                    new=pool.submit(update);self.assertTrue(submitted.wait(5))
                    with self.assertRaises(TimeoutError): new.result(timeout=0.15)
                finally:
                    release.set()
                old.result(timeout=5);response=new.result(timeout=5)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.runtime.templates.get_template('Contract').description,'Newest')

    def test_schema_matches_catalog_get_and_commands(self):
        from jsonschema import Draft202012Validator
        spec=json.loads((fixture.ROOT/'schemas/recipes.openapi.json').read_text(encoding='utf-8'))
        saved=self.save(self.command())
        for name,response in [('CommandResult',saved),('RecipeResult',self.get()),('Catalog',self.admin.get(BASE))]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':spec['components']}).validate(response.json)


class LocalRecipesTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamRecipesTests(Scenarios,fixture.AppTestCase):
    profile='team'
