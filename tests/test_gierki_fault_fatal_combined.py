"""Owned synthetic subset-host checks for three qualified Ren'Py recipes."""
from pathlib import Path
from hashlib import sha256
from io import BytesIO
from dataclasses import replace
import tempfile,unittest,json
from unittest.mock import patch
from tests.profile_paths import plugin_path
from plugins.vn_renpy_container.plugin import setup
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,profile_capabilities
from scriptneko.formats import FormatRegistry
from scriptneko.sdk import NativePackageContext,PluginContext,encode_rgba_png
from tests.test_rewrite_renpy_container import fixture as archive
from tests.test_rewrite_rpyc import fixture,say,text
ROOT=Path(__file__).resolve().parents[1]
CASES=[('profile_fault_milestone_one_graphics','rpyc-fault-6.99.13-observed-unlocked-literals-v1',18),('profile_fault_milestone_two_graphics','rpyc-fault-6.99.13-observed-unlocked-literals-v1',7),('profile_fatal_twelve_graphics','rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5',31)]
class CombinedProfileTests(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
  ctx=PluginContext('vn_renpy_container');setup(ctx);self.assets=GameAssetRegistry();self.formats=FormatRegistry()
  for c in ctx.archive_codecs.values():self.assets.register_archive_codec(c)
  for c in ctx.package_codecs.values():self.assets.register_package_codec(c)
  for c in ctx.image_codecs.values():self.assets.register_image_codec(c)
  for c in ctx.formats.values():self.formats.register(c)
 def test_profile_scope_and_subset_host(self):
  for package,variant,count in CASES:
   with self.subTest(package=package),tempfile.TemporaryDirectory() as td:
    folder=plugin_path(ROOT / 'plugins', package);manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'));profile=read_profile_bundle(folder,manifest)[0]
    self.assertEqual(profile.version,'1.4.0' if 'fatal' in package else '1.3.0');self.assertFalse(manifest['enabled_by_default']);self.assertIn('partial',profile.name.lower());self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
    selected=[(s,r) for s in profile.sources for r in s.rules if r.kind=='dialogue'];self.assertEqual(len(selected),count);self.assertTrue(all(r.codec.config['variant']==variant for s,r in selected))
    text_src,text_rule=selected[0];image_src=text_src if any(r.kind=='image' for r in text_src.rules) else next(s for s in profile.sources if s.archive.codec_id.endswith(':rpa3-py2') or s.archive.codec_id.endswith(':rpa3'))
    rpyc=fixture([say(text('Owned [person]'))],variant=variant);png=encode_rgba_png(2,1,b'\x10\x20\x30\xff'*2)
    source_map={}
    if text_src.name==image_src.name:
     native=archive([(text_rule.pattern,rpyc),('owned.png',png),('opaque.bin',b'opaque')]);source_map[text_src.name]=native;sources=[replace(text_src,sha256=sha256(native).hexdigest())]
    else:
     iraw=archive([('owned.png',png),('opaque.bin',b'opaque')]);source_map[image_src.name]=iraw;source_map[text_src.name]=rpyc
     sources=[replace(image_src,sha256=sha256(iraw).hexdigest()),replace(text_src,sha256=sha256(rpyc).hexdigest())]
    subset=replace(profile,sources=tuple(sources));root=Path(td);work=create_workspace({n:BytesIO(b) for n,b in source_map.items()},subset,root/'work',self.assets,self.formats,context=NativePackageContext(profile.source_locales[0],'pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
    di=next(x for x in work.manifest['assets'] if x['kind']=='dialogue');im=next(x for x in work.manifest['assets'] if x['kind']=='image')
    noop=export_workspace(work.root,root/'same',self.assets,self.formats,reserve_bytes=0)
    for n,b in source_map.items():self.assertEqual((noop.root/n).read_bytes(),b)
    adapter=self.formats.get('vn_renpy_container:rpyc-editable');config={'variant':variant};doc=adapter.parse(rpyc,config);edited=adapter.render(doc,{doc.units[0].key:'Changed [person]'},config);changed=encode_rgba_png(2,1,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff')
    out=export_workspace(work.root,root/'out',self.assets,self.formats,document_replacements={di['document_path']:edited},image_replacements={im['frames'][0]['image_path']:changed},reserve_bytes=0)
    if text_src.archive.codec_id.endswith(':loose'):self.assertEqual((out.root/text_src.name).read_bytes(),edited)
    codec=self.assets.get_archive_codec(image_src.archive.codec_id,image_src.archive.version)
    with (out.root/image_src.name).open('rb') as f:
     idx=codec.inspect(f,image_src.archive.config)
     for m in idx.members:
      buf=BytesIO();codec.read_member(f,idx,m.key,buf,image_src.archive.config)
      self.assertEqual(buf.getvalue(),edited if text_src.name==image_src.name and m.name==text_rule.pattern else changed if m.name=='owned.png' else b'opaque')
if __name__=='__main__':unittest.main()
