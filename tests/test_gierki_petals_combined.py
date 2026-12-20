"""Owned fixtures for an explicitly partial Ren'Py profile; no game data."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image, features
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, profile_capabilities
from scriptneko.sdk import NativePackageContext, PluginContext, decode_png_rgba, encode_rgba_png, profile_to_dict
from tests.test_rewrite_renpy_container import fixture as archive_fixture
from tests.test_gierki_added_renpy_dialects import fixture as rpyc_fixture, say, text
from tests.test_rewrite_rpyc import say as native_say

ROOT=Path(__file__).resolve().parents[1]
FOLDER=plugin_path(ROOT / 'plugins', 'profile_petals_combined')
VARIANT='rpyc-7.3.2.320-unlocked-literals-v1'

class PetalsProfileTests(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch('socket.create_connection',side_effect=AssertionError('Network disabled')))
  ctx=PluginContext('vn_renpy_container');setup(ctx)
  self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
  for c in ctx.archive_codecs.values():self.assets.register_archive_codec(c)
  for c in ctx.image_codecs.values():self.assets.register_image_codec(c)
  for c in ctx.formats.values():self.formats.register(c)
  self.manifest=json.loads((FOLDER/'plugin.json').read_text(encoding='utf8'))
  self.profile=read_profile_bundle(FOLDER,self.manifest)[0]
 def test_disabled_schema_partial_label_and_explicit_rules(self):
  validate_manifest(self.manifest)
  Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text())).validate(profile_to_dict(self.profile))
  self.assertFalse(self.manifest['enabled_by_default'])
  self.assertIn('partial',self.profile.name.lower())
  self.assertEqual(profile_capabilities(self.profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
  self.assertEqual(len(self.profile.sources),3)
  source=next(x for x in self.profile.sources if x.name=='game/script.rpa')
  self.assertEqual(len(source.rules),15)
  self.assertTrue(all('/' not in r.pattern and r.codec.config['variant']==VARIANT for r in source.rules))
  self.assertEqual(self.profile.version,'1.1.0')
  self.assertTrue(all(r.codec.codec_id=='vn_renpy_container:rpyc-character-names' and len(r.codec.config['names'])==9 for r in source.rules))
  self.assertEqual({x.name for x in FOLDER.iterdir()},{'plugin.json','profiles.json','profile-catalog.json','README.md','LICENSE'})
 def test_synthetic_native_text_and_webp_roundtrip(self):
  if not features.check('webp'): self.skipTest('Pillow lacks WebP support')
  buf=BytesIO()
  with Image.new('RGBA',(2,1),(10,20,30,255)) as im:im.save(buf,format='WEBP',lossless=True,exact=True)
  originals={};sources=[]
  for source in self.profile.sources:
   if source.name=='game/script.rpa':
    entries=[(source.rules[0].pattern,rpyc_fixture([native_say(text('Owned story'),who='risa')],VARIANT)),('other.bin',b'opaque')]
   else:entries=[('owned.webp',buf.getvalue()),('other.bin',b'opaque')]
   blob=archive_fixture(entries);originals[source.name]=blob;sources.append(replace(source,sha256=sha256(blob).hexdigest()))
  profile=replace(self.profile,sources=tuple(sources))
  with TemporaryDirectory() as td:
   root=Path(td);args={'context':NativePackageContext('en','pl'),'import_kinds':['dialogue','image'],'reserve_bytes':0}
   work=create_workspace({k:BytesIO(v) for k,v in originals.items()},profile,root/'work',self.assets,self.formats,**args)
   unchanged=export_workspace(work.root,root/'same',self.assets,self.formats,reserve_bytes=0)
   for name,blob in originals.items():self.assertEqual((unchanged.root/name).read_bytes(),blob)
   dialogue=next(x for x in work.manifest['assets'] if x['kind']=='dialogue');image=next(x for x in work.manifest['assets'] if x['kind']=='image')
   adapter=self.formats.get(dialogue['codec']['codec_id']);cfg=dialogue['codec']['config']
   doc=adapter.parse((work.root/dialogue['document_path']).read_bytes(),cfg)
   self.assertEqual(doc.units[0].speaker,'Risa')
   native=adapter.render(doc,{doc.units[0].key:'Owned changed story'},cfg)
   pixels=b'\x11\x14\x1e\xff\x0a\x14\x1e\xff';png=encode_rgba_png(2,1,pixels)
   out=export_workspace(work.root,root/'out',self.assets,self.formats,document_replacements={dialogue['document_path']:native},image_replacements={image['frames'][0]['image_path']:png},reserve_bytes=0)
   changed={k:(out.root/k).read_bytes() for k in originals}
   freshprofile=replace(profile,sources=tuple(replace(s,sha256=sha256(changed[s.name]).hexdigest()) for s in sources))
   fresh=create_workspace({k:BytesIO(v) for k,v in changed.items()},freshprofile,root/'fresh',self.assets,self.formats,**args)
   fresh_dialog=next(x for x in fresh.manifest['assets'] if x['kind']=='dialogue')
   self.assertEqual(adapter.parse((fresh.root/fresh_dialog['document_path']).read_bytes(),cfg).units[0].source,'Owned changed story')
   images=[decode_png_rgba((fresh.root/x['frames'][0]['image_path']).read_bytes())[2] for x in fresh.manifest['assets'] if x['kind']=='image']
   self.assertIn(pixels,images)

if __name__=='__main__':unittest.main()
