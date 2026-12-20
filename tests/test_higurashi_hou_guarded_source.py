"""Public synthetic contract tests; no game resources."""
from pathlib import Path
from hashlib import sha256
from dataclasses import replace
from io import BytesIO
from tempfile import TemporaryDirectory
import json,os,sys,unittest
ROOT=Path(os.environ.get('SCRIPTNEKO_TEST_PROJECT_ROOT',Path(__file__).resolve().parents[1])).resolve()
PLUGINS=Path(os.environ.get('SCRIPTNEKO_TEST_PLUGIN_DIR',ROOT/'plugins')).resolve()
sys.path[:0]=[str(ROOT/'src'),str(ROOT)]
from tests.profile_paths import plugin_path, use_staged_plugins
use_staged_plugins()
from plugins.vn_mgscript_guard.plugin import setup
from plugin_manifest import validate_manifest
from scriptneko.sdk import NativePackageContext,PluginContext,profile_to_dict
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.catalog import read_profile_catalog,HEADER_FIELDS
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.game_patches.delta import encode,decode
from scriptneko.formats import FormatRegistry
from jsonschema import Draft202012Validator

class TestHiguHouPackage(unittest.TestCase):
 def setUp(self):
  self.folder=plugin_path(PLUGINS, 'profile_higurashi_hou_guarded_source');self.m=json.loads((self.folder/'plugin.json').read_text());self.p=read_profile_bundle(self.folder,self.m)
  ctx=PluginContext('vn_mgscript_guard');setup(ctx);self.a,self.f=GameAssetRegistry(),FormatRegistry()
  for c in ctx.archive_codecs.values():self.a.register_archive_codec(c)
  for c in ctx.formats.values():self.f.register(c)
 def test_schema_catalog_and_safe_defaults(self):
  validate_manifest(self.m);self.assertFalse(self.m['enabled_by_default']);self.assertEqual(len(self.p),2)
  catalog=read_profile_catalog({'path':self.folder,'manifest':self.m});schema=json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text())
  for lang,p in zip(('en','ja'),self.p):
   Draft202012Validator(schema).validate(profile_to_dict(p));self.assertEqual(len(p.sources),13)
   self.assertEqual(len({x.name for x in p.sources}),13)
   self.assertEqual({k:catalog[p.profile_id][k] for k in HEADER_FIELDS},{k:getattr(p,k) for k in HEADER_FIELDS})
   self.assertTrue(all(x.archive.codec_id=='vn_mgscript_guard:loose' and len(x.rules)==1 and dict(x.rules[0].codec.config)['language']==lang for x in p.sources))
 def test_owned_host_roundtrip_both_languages(self):
  raw=b'OutputLine(NULL,"ja plain",NULL,"english plain",Line_Normal);\nOutputLine(NULL,"<i>opaque</i>",NULL,"<i>opaque</i>",Line_Normal);\n'
  for lang,p in zip(('en','ja'),self.p):
   with self.subTest(lang=lang),TemporaryDirectory(prefix='higu6-synthetic-') as tmp:
    source=replace(p.sources[0],sha256=sha256(raw).hexdigest());profile=replace(p,sources=(source,));name=source.name;root=Path(tmp);cfg=dict(source.rules[0].codec.config)
    w=create_workspace({name:BytesIO(raw)},profile,root/'work',self.a,self.f,context=NativePackageContext(lang,'pl'),import_kinds=['dialogue'],reserve_bytes=0)
    self.assertEqual(len(w.manifest['assets']),1);item=w.manifest['assets'][0];adapter=self.f.get('vn_mgscript_guard:source')
    noop=export_workspace(w.root,root/'noop',self.a,self.f,reserve_bytes=0);self.assertEqual((noop.root/name).read_bytes(),raw)
    doc=adapter.parse((w.root/item['document_path']).read_bytes(),cfg);self.assertEqual(len(doc.units),1)
    changed=adapter.render(doc,{doc.units[0].key:'Owned edit'},cfg);out=export_workspace(w.root,root/'out',self.a,self.f,document_replacements={item['document_path']:changed},reserve_bytes=0)
    native=(out.root/name).read_bytes();self.assertEqual(native,changed);self.assertIn(b'<i>opaque</i>',native)
    p2=replace(profile,sources=(replace(source,sha256=sha256(native).hexdigest()),));f=create_workspace({name:BytesIO(native)},p2,root/'fresh',self.a,self.f,context=NativePackageContext(lang,'pl'),import_kinds=['dialogue'],reserve_bytes=0)
    self.assertEqual(adapter.parse((f.root/f.manifest['assets'][0]['document_path']).read_bytes(),cfg).units[0].source,'Owned edit')
    delta,restored=BytesIO(),BytesIO();encode(BytesIO(raw),BytesIO(native),delta,original_size=len(raw),output_size=len(native));decode(BytesIO(raw),BytesIO(delta.getvalue()),restored,original_size=len(raw),output_size=len(native));self.assertEqual(restored.getvalue(),native)
if __name__=='__main__':unittest.main()
