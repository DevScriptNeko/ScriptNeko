"""Read-only authoring contracts on disposable local and team installations."""
from fixture_data import FixtureData
import codecs
import json
import sqlite3
from unittest.mock import patch
import test_plugin_app as fixture
from scriptneko.formats.contracts import FormatError

BASE = '/api/v1/recipes'


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin); fixture.authenticate(self.member, admin=False)
        self.recipe = dict(schema_version=2, name='Preview', file_extension='.json', template_type='json',
            config={'mapping': {'records': [{'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}},
            sample_content='[{"id":"1","text":"Hello"}]')

    def preview(self, client=None, body=None, **kwargs):
        return (client or self.admin).post(BASE+'/preview', json=self.recipe if body is None else body, **kwargs)

    def decode(self, raw=b'Hello', encoding='utf-8', client=None, **kwargs):
        return (client or self.admin).post(BASE+'/samples/decode', query_string={'encoding':encoding},
            data=raw, content_type='application/octet-stream', **kwargs)

    def test_does_not_write_recipes_projects_or_entries(self):
        before = {p.relative_to(self.runtime.paths.templates):p.read_bytes()
                  for p in self.runtime.paths.templates.rglob('*') if p.is_file()}
        with patch.object(self.runtime.templates,'load_definitions',side_effect=AssertionError('No registry reload')):
            self.assertEqual(self.decode().json['content'],'Hello')
            result = self.preview()
            self.assertEqual(result.status_code,200,result.json)
            self.assertEqual(result.json['units'][0]['source'],'Hello')
        after = {p.relative_to(self.runtime.paths.templates):p.read_bytes()
                 for p in self.runtime.paths.templates.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'sample.json')),[])

    def test_local_and_project_decoding_have_identical_bom_encoding_and_hash(self):
        project = fixture.project_id(); path = self.runtime.paths.projects/'Fixture/sample.txt'
        for encoding,text,bom in [('cp1250','Zażółć',b''),('cp932','こんにちは',b''),
                ('utf-16-le','Hello',codecs.BOM_UTF16_LE), ('utf-32-be','Hello',codecs.BOM_UTF32_BE),
                ('utf-8','Hello',codecs.BOM_UTF8)]:
            raw = bom + text.encode(encoding); path.write_bytes(raw)
            selected = 'utf-8' if bom else encoding
            result = self.decode(raw,selected)
            self.assertEqual(result.status_code,200,result.json)
            remote = self.admin.get('/api/v1/projects/'+project+'/recipe-sources/content',
                query_string={'source_key':'sample.txt','encoding':selected}).json
            self.assertEqual(result.json,{k:v for k,v in remote.items() if k not in {'project_id','source_key'}})
            self.assertEqual(result.json['content'],text)
        self.assertEqual(self.decode(b'\xffbad').status_code,400)
        self.assertEqual(self.decode(b'').json['content'],'')
        self.assertEqual(self.decode(b'Hi',encoding='rot13').status_code,400)

    def test_current_admin_csrf_and_origin_are_required(self):
        for client in [self.member,self.guest]:
            expected = 403 if client is self.member else 401
            self.assertEqual(self.preview(client).status_code,expected)
            self.assertEqual(self.decode(client=client).status_code,expected)
        for request in [self.preview,self.decode]:
            self.assertEqual(request(headers={'X-CSRF-Token':''}).status_code,403)
            self.assertEqual(request(headers={'Origin':'https://foreign.invalid'}).status_code,403)
        fixture.data().active(1,False)
        self.assertEqual(self.preview().status_code,401)
        self.assertEqual(self.decode().status_code,401)

    def test_rechecks_admin_after_parser_and_after_public_diagnostic(self):
        parse = self.runtime.templates.registry.parse
        def revoke(*args):
            result = parse(*args);fixture.data().active(1,False);return result
        with patch.object(self.runtime.templates.registry,'parse',side_effect=revoke):
            response = self.preview()
        self.assertEqual(response.status_code,401)
        self.assertNotIn('units',response.json)
        fixture.data().active(1,True);fixture.authenticate(self.admin)
        def failure(*args):
            fixture.data().active(1,False)
            raise FormatError('invalid','Public diagnostic')
        with patch.object(self.runtime.templates.registry,'parse',side_effect=failure):
            self.assertEqual(self.preview().status_code,401)

    def test_rechecks_admin_after_decoding(self):
        from scriptneko.services.recipe_previews import decode_sample
        def revoke(*args):
            result = decode_sample(*args);fixture.data().active(1,False);return result
        with patch('scriptneko.services.recipe_previews.decode_sample',side_effect=revoke):
            response = self.decode()
        self.assertEqual(response.status_code,401)
        self.assertNotIn('content',response.json)

    def test_limits_input_encoded_bytes_config_and_output(self):
        with patch('scriptneko.services.recipe_previews.MAX_SAMPLE_BYTES',4):
            self.assertEqual(self.preview().status_code,413)
            # UTF-32 exceeds the byte bound although the Unicode input fits it.
            body = self.recipe | {'sample_content':'[]','config':dict(self.recipe['config'],encoding='utf-32-le')}
            self.assertEqual(self.preview(body=body).status_code,413)
        with patch('scriptneko.services.recipe_samples.MAX_SAMPLE_BYTES',4):
            self.assertEqual(self.decode().status_code,413)
        with patch('scriptneko.services.recipe_previews.MAX_RECIPE_BYTES',4):
            self.assertEqual(self.preview().status_code,413)
        with patch('scriptneko.services.recipe_previews.MAX_PREVIEW_BYTES',4):
            response = self.preview();self.assertEqual(response.status_code,413)
            self.assertNotIn('units',response.json)
        with patch('scriptneko.adapters.http.recipe_previews.MAX_SAMPLE_BYTES',4):
            self.assertEqual(self.decode().status_code,413)
            # The limit applies before the host middleware attempts to parse invalid JSON.
            response = self.admin.post(BASE+'/preview',data=b' '*(512*1024),content_type='application/json')
            self.assertEqual(response.status_code,413,response.json)

    def test_strict_payload_query_media_and_encoding(self):
        for body in [{},[],self.recipe|{'sample_content':False},self.recipe|{'config':{'encoding':False}},
                     self.recipe|{'sample_content':'\ud800'},self.recipe|{'config':dict(self.recipe['config'],encoding='unknown')},
                     self.recipe|{'config':dict(self.recipe['config'],author_option=float('nan'))}]:
            self.assertEqual(self.preview(body=body).status_code,400,body)
        self.assertEqual(self.admin.post(BASE+'/preview?unexpected=1',json=self.recipe).status_code,400)
        for query in ['unexpected=1','encoding=utf-8&encoding=cp1250']:
            self.assertEqual(self.admin.post(BASE+'/samples/decode?'+query,data=b'ok',content_type='application/octet-stream').status_code,400)
        self.assertEqual(self.admin.post(BASE+'/samples/decode',json={}).status_code,400)
        self.assertEqual(self.admin.post('/templates/preview',json=self.recipe).status_code,404)

    def test_plugin_format_and_safe_unexpected_failure(self):
        from scriptneko.formats.contracts import Document, Unit
        class AuthorFormat:
            format_id='author_fixture';api_version=1
            def parse(self,raw,config):
                return Document(self.format_id,raw,(Unit('author',raw.decode(),speaker='Author'),),None)
            def render(self,document,translations,config):
                return document.raw
        self.runtime.templates.registry.register(AuthorFormat())
        result = self.preview(body=self.recipe|{'template_type':'author_fixture','sample_content':'Hello'})
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['units'],[{'key':'author','source':'Hello','speaker':'Author','gender':'unknown'}])
        with patch.object(self.runtime.templates.registry,'parse',side_effect=RuntimeError('private path and data')):
            result = self.preview()
            self.assertEqual(result.status_code,503)
            self.assertNotIn('private',result.get_data(as_text=True))
        with patch.object(self.runtime.recipe_previews,'work',side_effect=sqlite3.OperationalError('private DB')):
            self.assertEqual(self.decode().status_code,503)

    def test_format_diagnostics_are_bounded_and_literal(self):
        with patch.object(self.runtime.templates.registry,'parse',side_effect=FormatError('author','<literal>'*1000,'where'*1000)):
            response = self.preview()
        self.assertEqual(response.status_code,400)
        self.assertEqual(response.json['diagnostic']['code'],'author')
        self.assertLessEqual(len(response.json['error']),512)
        self.assertLessEqual(len(response.json['diagnostic']['location']),256)

    def test_metadata_extensions_are_not_mistaken_for_project_paths(self):
        response = self.preview(body=self.recipe | {'folder':'../author-metadata','author':{'preserve':True}})
        self.assertEqual(response.status_code,200,response.json)

    def test_schema_examples(self):
        from jsonschema import Draft202012Validator
        spec = json.loads((fixture.ROOT/'schemas/recipe-previews.openapi.json').read_text(encoding='utf-8'))
        for name,response in [('Sample',self.decode()),('Preview',self.preview()),('Error',self.decode(b'\xff')),('Error',self.decode(client=self.guest))]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':spec['components']}).validate(response.json)
        for schema in spec['components']['schemas'].values(): Draft202012Validator.check_schema(schema)


class LocalRecipePreviewTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamRecipePreviewTests(Scenarios,fixture.AppTestCase):
    profile='team'
