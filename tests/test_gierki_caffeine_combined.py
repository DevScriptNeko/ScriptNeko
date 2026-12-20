"""Owned data only: combined Caffeine profile and native host boundaries."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image,features
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,profile_capabilities
from scriptneko.sdk import NativePackageContext,PluginContext,decode_png_rgba,encode_rgba_png,profile_to_dict
from tests.test_rewrite_renpy_container import fixture as archive
from tests.test_rewrite_rpyc import fixture,record,sequence,text
from tests.test_renpy_ico_png import fixture as icon_fixture
ROOT=Path(__file__).resolve().parents[1]
FOLDER=plugin_path(ROOT / 'plugins', 'profile_caffeine_victorias_legacy_graphics')
VARIANT='rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2'
class CaffeineCombinedTests(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch('socket.create_connection',side_effect=AssertionError('Network disabled')))
  context=PluginContext('vn_renpy_container');setup(context);self.assets=GameAssetRegistry();self.formats=FormatRegistry()
  for c in context.archive_codecs.values():self.assets.register_archive_codec(c)
  for c in context.image_codecs.values():self.assets.register_image_codec(c)
  for c in context.formats.values():self.formats.register(c)
  self.manifest=json.loads((FOLDER/'plugin.json').read_text(encoding='utf8'));self.profile=read_profile_bundle(FOLDER,self.manifest)[0]
 def test_explicit_partial_combined_recipe_and_exact_rules(self):
  validate_manifest(self.manifest);Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text())).validate(profile_to_dict(self.profile))
  self.assertFalse(self.manifest['enabled_by_default']);self.assertEqual(self.profile.version,'1.3.0');self.assertIn('partial',self.profile.name.lower())
  self.assertEqual(profile_capabilities(self.profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
  self.assertEqual({s.name for s in self.profile.sources},{'game/images.rpa','game/scripts.rpa','game/icon.ico','game/gui/icon.ico'})
  scripts=next(s for s in self.profile.sources if s.name=='game/scripts.rpa');images=next(s for s in self.profile.sources if s.name=='game/images.rpa')
  self.assertEqual(len(scripts.rules),133);self.assertTrue(all(r.kind=='dialogue' and r.codec.config['variant']==VARIANT and '/' not in r.pattern for r in scripts.rules))
  self.assertTrue(all(r.codec.codec_id=='vn_renpy_container:rpyc-character-names' and len(r.codec.config['names'])==64 for r in scripts.rules))
  rules={r.pattern:r for r in images.rules};self.assertEqual(set(rules),{'*.jpg','*.png','*.webp','images/cg/golden.jpg'})
  self.assertEqual(rules['images/cg/golden.jpg'].codec.config['format'],'png');self.assertIn('images/cg/golden.jpg',rules['*.jpg'].excludes)
  self.assertEqual(rules['*.webp'].codec.config['format'],'webp')
 def test_owned_menu_and_webp_edits_preserve_png_misnamed_jpeg_and_rpy(self):
  if not features.check('webp'):self.skipTest('Pillow lacks WebP support')
  png=encode_rgba_png(2,1,b'\x10\x20\x30\xff'*2);jpg=BytesIO();webp=BytesIO()
  with Image.new('RGB',(2,1),(20,40,60)) as im:im.save(jpg,format='JPEG')
  with Image.new('RGBA',(2,1),(10,20,30,255)) as im:im.save(webp,format='WEBP',lossless=True,exact=True)
  rows=sequence([text('Owned choice')+text('condition')+sequence([])+b'\x87'])
  menu=record('Menu',[('statement_start',b'h\x01'),('items',rows)],memo=b'q\x01');rpyc=fixture([menu],variant=VARIANT)
  rule=next(s for s in self.profile.sources if s.name=='game/scripts.rpa').rules[0]
  content={'game/images.rpa':[('owned.png',png),('owned.jpg',jpg.getvalue()),('images/cg/golden.jpg',png),('owned.webp',webp.getvalue()),('opaque.bin',b'opaque')],
           'game/scripts.rpa':[(rule.pattern,rpyc),(rule.pattern[:-1],b'owned RPY preserved'),('opaque.bin',b'opaque')]}
  originals={n:archive(members) for n,members in content.items()}
  originals.update({'game/icon.ico':icon_fixture(),'game/gui/icon.ico':icon_fixture()})
  sources=tuple(replace(s,sha256=sha256(originals[s.name]).hexdigest()) for s in self.profile.sources);profile=replace(self.profile,sources=sources)
  with TemporaryDirectory() as td:
   root=Path(td);work=create_workspace({n:BytesIO(b) for n,b in originals.items()},profile,root/'work',self.assets,self.formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
   self.assertEqual(sum(x['kind']=='image' for x in work.manifest['assets']),6);self.assertEqual(sum(x['kind']=='dialogue' for x in work.manifest['assets']),1)
   noop=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
   for n,b in originals.items():self.assertEqual((noop.root/n).read_bytes(),b)
   di=next(x for x in work.manifest['assets'] if x['kind']=='dialogue');im=next(x for x in work.manifest['assets'] if x['member_name']=='owned.webp')
   adapter=self.formats.get(di['codec']['codec_id']);dc=di['codec']['config'];doc=adapter.parse((work.root/di['document_path']).read_bytes(),dc);edited=adapter.render(doc,{doc.units[0].key:'Owned edited choice'},dc)
   pix=b'\x11\x14\x1e\xff\x0a\x14\x1e\xff';changed=encode_rgba_png(2,1,pix)
   out=export_workspace(work.root,root/'out',self.assets,self.formats,document_replacements={di['document_path']:edited},image_replacements={im['frames'][0]['image_path']:changed},reserve_bytes=0)
   for src in sources:
    if src.name not in content:
     self.assertEqual((out.root/src.name).read_bytes(), originals[src.name])
     continue
    codec=self.assets.get_archive_codec(src.archive.codec_id,src.archive.version)
    with (out.root/src.name).open('rb') as f:
     idx=codec.inspect(f,src.archive.config);self.assertEqual([m.name for m in idx.members],[n for n,_ in content[src.name]])
     for m,(_name,old) in zip(idx.members,content[src.name],strict=True):
      sink=BytesIO();codec.read_member(f,idx,m.key,sink,src.archive.config);result=sink.getvalue()
      if src.name=='game/scripts.rpa' and m.name==di['member_name']:self.assertEqual(result,edited)
      elif src.name=='game/images.rpa' and m.name=='owned.webp':self.assertEqual(decode_png_rgba(self.assets.get_image_codec('vn_renpy_container:raster','1.0.0').decode(result,{'format':'webp'}).frames[0].png)[2],pix)
      else:self.assertEqual(result,old)
if __name__=='__main__':unittest.main()
