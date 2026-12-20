"""Recipe samples on disposable local/team stores, without parser side effects."""
from fixture_data import FixtureData
import codecs
import hashlib
import json
import sqlite3
import stat
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import test_plugin_app as fixture


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin); fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, 'Fixture', 1)
        self.project = fixture.project_id()
        self.base = '/api/v1/projects/' + self.project + '/recipe-sources'
        self.root = self.runtime.paths.projects / 'Fixture'
        self.storage = self.runtime.recipe_sources.storage
        self.path = self.root / 'sample.json'
        self.path.write_text('{"text":"Hello"}', encoding='utf-8')

    def read(self, client=None, **query):
        return (client or self.admin).get(self.base + '/content', query_string={'source_key':'sample.json'} | query)

    def test_draft_without_recipes_and_outputs_are_available_without_import(self):
        draft = self.runtime.projects.create(1, {'name':'Draft', 'folder':'Draft', 'status':'draft', 'templates':[]})
        for key in ['file.xml','out.csv','nested/file.xliff','output/a.json','output2/a.sc','msg/a.txt']:
            path = self.runtime.paths.projects / 'Draft' / key
            path.parent.mkdir(parents=True, exist_ok=True); path.write_text('raw', encoding='utf-8')
        for key in ['prompt.txt','glossary.csv','characters.csv','glossary.en.ja.csv','.git/config.json','file.bin']:
            path = self.runtime.paths.projects / 'Draft' / key
            path.parent.mkdir(parents=True, exist_ok=True); path.write_text('private', encoding='utf-8')
        with patch.object(self.runtime.templates.registry, 'parse', side_effect=AssertionError('No parsing')):
            result = self.admin.get('/api/v1/projects/' + draft['id'] + '/recipe-sources')
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json['files'], sorted(['file.xml','out.csv','nested/file.xliff','output/a.json','output2/a.sc','msg/a.txt']))
            self.assertEqual(self.read().json['content'], '{"text":"Hello"}')
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'sample.json')), [])

    def test_strict_encoding_and_bom_use_original_byte_snapshot(self):
        for encoding, content, bom in [('cp1250','Zażółć', b''), ('shift_jis','こんにちは', b''),
                ('utf-16-le','Hello',codecs.BOM_UTF16_LE), ('utf-32-be','Hello',codecs.BOM_UTF32_BE),
                ('utf-8','Zażółć',codecs.BOM_UTF8)]:
            raw = bom + content.encode(encoding); self.path.write_bytes(raw)
            result = self.read(encoding='utf-8' if bom else encoding)
            self.assertEqual(result.status_code, 200, result.json)
            self.assertEqual(result.json['content'], content)
            self.assertEqual(result.json['encoding'], encoding)
            self.assertEqual(result.json['size'], len(raw))
            self.assertEqual(result.json['sha256'], hashlib.sha256(raw).hexdigest())
        self.path.write_bytes(b'\xffinvalid')
        self.assertEqual(self.read().status_code, 400)
        self.assertNotIn('content', self.read().json)
        self.path.write_bytes(b'')
        self.assertEqual(self.read().json['content'], '')
        self.path.write_bytes(b'{invalid JSON')
        self.assertEqual(self.read().json['content'], '{invalid JSON')

    def test_current_membership_guest_and_foreign_project(self):
        self.assertEqual(self.read(self.member).status_code, 200)
        fixture.set_guest_policy('Fixture', allow_guest_edit=True); self.guest.get('/editor/Fixture/')
        self.assertEqual(self.read(self.guest).status_code, 401)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.read(self.member).status_code, 404)
        self.assertEqual(self.member.get(self.base).status_code, 404)
        fixture.data().active(2, False)
        self.assertEqual(self.read(self.member).status_code, 401)
        self.assertEqual(self.admin.get(self.base.replace(self.project, 'f'*32)).status_code, 404)

    def test_acl_rechecked_after_read_and_list(self):
        for method, url in [('read',self.base+'/content?source_key=sample.json'), ('files',self.base)]:
            fixture.data().grant(2,'Fixture',1)
            original = getattr(self.storage, method)
            def revoke(*args):
                result = original(*args); fixture.data().revoke(2,'Fixture'); return result
            with patch.object(self.storage, method, side_effect=revoke):
                response = self.member.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertNotIn('content',response.json); self.assertNotIn('files',response.json)

    def test_retired_project_cannot_return_a_sample(self):
        original = self.storage.read
        def retire(*args):
            result = original(*args); self.runtime.projects.retire(1,self.project,delete_folder=False); return result
        with patch.object(self.storage, 'read', side_effect=retire):
            self.assertEqual(self.read().status_code, 404)

    def test_path_metadata_encoding_and_query_validation(self):
        for key in ['../outside.json','C:/outside.json','/outside.json','a\\b.json',
                    'prompt.txt','glossary.en.pl.csv','.git/a.json','file.bin','CON.json','a//b.json','a.json:stream',None]:
            response = self.read(source_key=key)
            self.assertEqual(response.status_code, 400, (key,response.json))
        for query in ['extra=1','source_key=sample.json&source_key=sample.json', 'source_key=sample.json&encoding=rot13']:
            self.assertEqual(self.admin.get(self.base+'/content?'+query).status_code, 400)
        self.assertEqual(self.admin.get(self.base+'?limit=1').status_code,400)
        self.assertEqual(self.read(source_key='missing.json').status_code,404)
        self.assertEqual(self.admin.get(self.base.replace(self.project,'Fixture')).status_code,400)

    def test_limits_are_explicit_not_truncated(self):
        with patch('scriptneko.adapters.recipe_sources.MAX_BYTES', 4):
            self.assertEqual(self.read().status_code,413)
        with patch('scriptneko.adapters.recipe_sources.MAX_ENTRIES', 0):
            self.assertEqual(self.admin.get(self.base).status_code,413)
            self.assertEqual(self.admin.get('/api/v1/projects/storage-folders').status_code,413)
        (self.root/'nested').mkdir()
        with patch('scriptneko.adapters.recipe_sources.MAX_DEPTH',1):
            self.assertEqual(self.admin.get(self.base).status_code,413)

    def test_occupied_names_include_unmanaged_storage_and_create_never_adopts_it(self):
        unmanaged = self.runtime.paths.projects/'Unmanaged'; unmanaged.mkdir()
        (unmanaged/'important.json').write_text('original')
        self.assertIn('Unmanaged',self.admin.get('/api/v1/projects/storage-folders').json['folders'])
        self.assertEqual(self.member.get('/api/v1/projects/storage-folders').status_code,403)
        self.assertEqual(self.guest.get('/api/v1/projects/storage-folders').status_code,401)
        response = self.admin.post('/api/v1/projects',json={'name':'New','folder':'Unmanaged'})
        self.assertEqual(response.status_code,409,response.json)
        self.assertEqual((unmanaged/'important.json').read_text(),'original')
        self.assertNotIn('Unmanaged',[p['folder'] for p in self.runtime.projects.list(1)['items']])

    def test_safe_storage_and_database_errors_and_no_legacy_routes(self):
        with patch('scriptneko.adapters.recipe_sources.os.scandir', side_effect=OSError('private path')):
            response = self.admin.get(self.base)
            self.assertEqual(response.status_code,503); self.assertNotIn('private',response.get_data(as_text=True))
        with patch.object(self.runtime.recipe_sources,'work',side_effect=sqlite3.OperationalError('private DB')):
            self.assertEqual(self.read().status_code,503)
        for path,method in [('/projects/list_files','post'),('/projects/read_file','post'),('/utils/list_project_folders','get')]:
            self.assertEqual(getattr(self.admin,method)(path).status_code,404)

    def test_changed_snapshot_and_link_paths_are_rejected(self):
        original = self.storage._path
        calls = 0
        def change(*args):
            nonlocal calls
            result = original(*args); calls += 1
            if calls == 2: self.path.write_bytes(b'Changed content')
            return result
        with patch.object(self.storage,'_path',side_effect=change):
            self.assertEqual(self.read().status_code,409)
        # Model lstat on the sample only. The shared path check reads both
        # POSIX link modes and Windows reparse tags from that one snapshot.
        lstat = Path.lstat
        for mode, tag in ((stat.S_IFLNK, 0), (stat.S_IFDIR, 0xA0000003), (stat.S_IFREG, 0xA000000C)):
            info = SimpleNamespace(st_mode=mode, st_reparse_tag=tag)
            def linked(path, snapshot=info):
                return snapshot if path == self.path else lstat(path)
            with self.subTest(mode=mode, tag=tag), patch.object(Path, 'lstat', linked):
                self.assertEqual(self.read().status_code, 400)

    def test_folder_hints_recheck_admin_after_io(self):
        original = self.storage.folders
        def deactivate():
            result = original(); fixture.data().active(1,False); return result
        with patch.object(self.storage,'folders',side_effect=deactivate):
            self.assertEqual(self.admin.get('/api/v1/projects/storage-folders').status_code,401)

    def test_schema_examples(self):
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/recipe-sources.openapi.json').read_text(encoding='utf-8'))
        for name, response in [('Sample',self.read()),('Files',self.admin.get(self.base)),
                               ('Folders',self.admin.get('/api/v1/projects/storage-folders'))]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(response.json)
        for spec in schema['components']['schemas'].values(): Draft202012Validator.check_schema(spec)


class LocalRecipeSourcesTests(Scenarios, fixture.AppTestCase):
    profile='local'


class TeamRecipeSourcesTests(Scenarios, fixture.AppTestCase):
    profile='team'
