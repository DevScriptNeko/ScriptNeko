"""Owned synthetic inputs for the combined Starnova profile."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tests.profile_paths import plugin_path
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,profile_capabilities
from scriptneko.sdk import NativePackageContext,PluginContext,encode_rgba_png
from tests.test_rewrite_renpy_container import fixture as archive
from tests.test_rewrite_rpyc import fixture,say,text

ROOT=Path(__file__).resolve().parents[1]; FOLDER=plugin_path(ROOT / 'plugins', 'profile_shining_song_starnova_graphics')
VARIANT='rpyc-6.99.14.3.3347-unlocked-literals-v1'
class StarnovaCombined(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
  ctx=PluginContext('vn_renpy_container');setup(ctx);self.assets=GameAssetRegistry();self.formats=FormatRegistry()
  for c in ctx.archive_codecs.values():self.assets.register_archive_codec(c)
  for c in ctx.image_codecs.values():self.assets.register_image_codec(c)
  for c in ctx.formats.values():self.formats.register(c)
  self.manifest=json.loads((FOLDER/'plugin.json').read_text(encoding='utf8'));self.profile=read_profile_bundle(FOLDER,self.manifest)[0]
 def test_exact_scope_and_capabilities(self):
  self.assertEqual(self.profile.version,'1.1.0');self.assertFalse(self.manifest['enabled_by_default']);self.assertIn('partial',self.profile.name.lower())
  self.assertEqual(profile_capabilities(self.profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
  text_sources=[s for s in self.profile.sources if s.archive.codec_id.endswith(':loose')]
  self.assertEqual(len(text_sources),8)
  self.assertTrue(all(s.rules[0].pattern==s.name and s.rules[0].codec.config['variant']==VARIANT for s in text_sources))
 def test_owned_loose_script_and_archived_graphic_roundtrip(self):
  rpyc=fixture([say(text('Owned dialogue [name]'))],variant=VARIANT);png=encode_rgba_png(2,1,b'\x10\x20\x30\xff'*2)
  native={};sources=[]
  for source in self.profile.sources:
   raw=rpyc if source.archive.codec_id.endswith(':loose') else archive([('owned.png',png),('opaque.bin',b'owned opaque')])
   native[source.name]=raw;sources.append(replace(source,sha256=sha256(raw).hexdigest()))
  profile=replace(self.profile,sources=tuple(sources))
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);work=create_workspace({n:BytesIO(b) for n,b in native.items()},profile,root/'work',self.assets,self.formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
   self.assertEqual(sum(a['kind']=='dialogue' for a in work.manifest['assets']),8);self.assertEqual(sum(a['kind']=='image' for a in work.manifest['assets']),2)
   noop=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
   for name,raw in native.items():self.assertEqual((noop.root/name).read_bytes(),raw)
   di=next(a for a in work.manifest['assets'] if a['kind']=='dialogue');im=next(a for a in work.manifest['assets'] if a['kind']=='image')
   adapter=self.formats.get('vn_renpy_container:rpyc-editable');doc=adapter.parse(rpyc,{'variant':VARIANT});edited=adapter.render(doc,{doc.units[0].key:'Edited dialogue [name]'}, {'variant':VARIANT})
   changed=encode_rgba_png(2,1,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff')
   out=export_workspace(work.root,root/'out',self.assets,self.formats,document_replacements={di['document_path']:edited},image_replacements={im['frames'][0]['image_path']:changed},reserve_bytes=0)
   for source in sources:
    if source.archive.codec_id.endswith(':loose'):
     self.assertEqual((out.root/source.name).read_bytes(),edited if source.name==di['source_name'] else native[source.name]);continue
    codec=self.assets.get_archive_codec(source.archive.codec_id,source.archive.version)
    with (out.root/source.name).open('rb') as f:
     idx=codec.inspect(f,source.archive.config)
     for member in idx.members:
      sink=BytesIO();codec.read_member(f,idx,member.key,sink,source.archive.config)
      self.assertEqual(sink.getvalue(),changed if source.name==im['source_name'] and member.name=='owned.png' else png if member.name=='owned.png' else b'owned opaque')
if __name__=='__main__':unittest.main()
