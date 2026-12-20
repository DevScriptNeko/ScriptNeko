"""Owned synthetic combined-host and catalog tests for staged Scarlet recipes."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

root=Path(os.environ.get('SCRIPTNEKO_TEST_PROJECT_ROOT',Path(__file__).resolve().parents[1])).resolve()
plugins=Path(os.environ.get('SCRIPTNEKO_TEST_PLUGIN_DIR',root/'plugins')).resolve()
sys.path[:0]=[str(root),str(root/'src'),str(root/'tests')]
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path, use_staged_plugins
use_staged_plugins()
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.plugin import setup
import plugins.vn_renpy_container.compiled as compiled_module
from scriptneko.sdk import NativePackageContext, PluginContext, encode_rgba_png, decode_png_rgba, profile_to_dict
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, profile_capabilities
from scriptneko.game_patches.delta import encode, decode
from test_rewrite_renpy_container import fixture as rpa_fixture
from test_gierki_added_renpy_dialects import fixture as rpyc_fixture, say, text

VARIANT='rpyc-8.0.3.22090809-py3-unlocked-literals-v1'
PACKAGES=('profile_scarlet_hollow_dialogues','profile_scarlet_hollow_combined')

class ScarletProfiles(unittest.TestCase):
 def setUp(self):
  context=PluginContext('vn_renpy_container');setup(context)
  self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
  for codec in context.archive_codecs.values():self.assets.register_archive_codec(codec)
  for codec in context.image_codecs.values():self.assets.register_image_codec(codec)
  for codec in context.formats.values():self.formats.register(codec)
 def load(self,name):
  folder=plugin_path(plugins, name); manifest=json.loads((folder/'plugin.json').read_text('utf-8'))
  return folder,manifest,read_profile_bundle(folder,manifest)[0]
 def test_exact_schema_catalog_and_rule_selection(self):
  self.assertEqual(Path(compiled_module.__file__).resolve(),(plugin_path(plugins, 'vn_renpy_container') / 'compiled.py').resolve())
  selected={r.pattern for r in self.load(PACKAGES[0])[2].sources[0].rules if r.kind=='dialogue'}
  self.assertEqual(len(selected),184)
  self.assertTrue(all(not any(c in name for c in '*?[]') for name in selected))
  for name in PACKAGES:
   with self.subTest(name=name):
    folder,manifest,profile=self.load(name); validate_manifest(manifest)
    self.assertFalse(manifest['enabled_by_default']);self.assertEqual(manifest['capabilities'],['game_profiles'])
    self.assertEqual((folder/'LICENSE').read_bytes(),(root/'LICENSE').read_bytes())
    self.assertEqual({p.name for p in folder.iterdir()},{'plugin.json','profiles.json','profile-catalog.json','README.md','LICENSE'})
    schema=json.loads((root/'schemas/game-profile-v1.schema.json').read_text('utf-8'))
    Draft202012Validator(schema).validate(profile_to_dict(profile))
    self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
    catalog=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
    self.assertEqual({k:catalog[k] for k in HEADER_FIELDS},{k:getattr(profile,k) for k in HEADER_FIELDS})
    self.assertEqual(len(profile.sources),1)
    self.assertEqual(profile.sources[0].sha256,'1dd82e3806b3be15cd209ad5ba955ea03a996519b69f8966d379b2a86205531c')
    rules=profile.sources[0].rules
    dialogues=[r for r in rules if r.kind=='dialogue'];images=[r for r in rules if r.kind=='image']
    self.assertEqual({r.pattern for r in dialogues},selected)
    self.assertTrue(all(dict(r.codec.config)=={'variant':VARIANT} for r in dialogues))
    self.assertEqual(bool(images),name.endswith('_combined'))
 def test_combined_owned_same_archive_host_and_delta(self):
  product=self.load(PACKAGES[1])[2]
  source=product.sources[0]
  rule=next(r for r in source.rules if r.kind=='dialogue')
  png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
  edit_png=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
  original=rpa_fixture([('own/one.png',png),(rule.pattern,rpyc_fixture([say(text('Owned speech'))],VARIANT)),('opaque.bin',b'owned')])
  product=replace(product,sources=(replace(source,sha256=sha256(original).hexdigest()),))
  with TemporaryDirectory(prefix='scarlet-owned-test-') as tmp:
   folder=Path(tmp).resolve()
   work=create_workspace({source.name:BytesIO(original)},product,folder/'work',self.assets,self.formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
   self.assertEqual(len(work.manifest['assets']),2)
   noop=export_workspace(work.root,folder/'noop',self.assets,self.formats,reserve_bytes=0)
   self.assertEqual((noop.root/source.name).read_bytes(),original)
   item=next(x for x in work.manifest['assets'] if x['kind']=='dialogue')
   image=next(x for x in work.manifest['assets'] if x['kind']=='image')
   adapter=self.formats.get(rule.codec.codec_id);config=dict(rule.codec.config)
   doc=adapter.parse((work.root/item['document_path']).read_bytes(),config)
   edited=adapter.render(doc,{doc.units[0].key:'Owned changed'},config)
   result=export_workspace(work.root,folder/'out',self.assets,self.formats,document_replacements={item['document_path']:edited},image_replacements={image['frames'][0]['image_path']:edit_png},reserve_bytes=0)
   changed=(result.root/source.name).read_bytes();self.assertEqual(changed[34:len(original)],original[34:])
   fresh_profile=replace(product,sources=(replace(product.sources[0],sha256=sha256(changed).hexdigest()),))
   fresh=create_workspace({source.name:BytesIO(changed)},fresh_profile,folder/'fresh',self.assets,self.formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
   item=next(x for x in fresh.manifest['assets'] if x['kind']=='dialogue');image=next(x for x in fresh.manifest['assets'] if x['kind']=='image')
   self.assertEqual(adapter.parse((fresh.root/item['document_path']).read_bytes(),config).units[0].source,'Owned changed')
   self.assertEqual(decode_png_rgba((fresh.root/image['frames'][0]['image_path']).read_bytes())[2],decode_png_rgba(edit_png)[2])
   delta=BytesIO();restored=BytesIO();encode(BytesIO(original),BytesIO(changed),delta,original_size=len(original),output_size=len(changed))
   decode(BytesIO(original),BytesIO(delta.getvalue()),restored,original_size=len(original),output_size=len(changed))
   self.assertEqual(restored.getvalue(),changed)

if __name__=='__main__':unittest.main(verbosity=2)
