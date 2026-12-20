"""Own-data tests for fault combined profiles; no installed game or network."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path, use_staged_plugins
use_staged_plugins()
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS,read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,profile_capabilities
from scriptneko.game_patches.delta import encode,decode
from scriptneko.sdk import NativePackageContext,PluginContext,encode_rgba_png,decode_png_rgba,profile_to_dict
from tests.test_fault_renpy_dialogues import archive_fixture,document_fixture,say,text,VARIANT
ROOT=Path(os.environ.get('SCRIPTNEKO_TEST_PROJECT_ROOT',Path(__file__).resolve().parents[1])).resolve()
PLUGINS=Path(os.environ.get('SCRIPTNEKO_TEST_PLUGIN_DIR',ROOT/'plugins'))
PACKAGES=('profile_fault_one_combined','profile_fault_two_combined')
PROFILE_SHA256={'profile_fault_one_combined': 'a4ff87a8515d7c5795c6d3cb51360d53b3e355af8e92836aacbfe3f4e05e583a', 'profile_fault_two_combined': 'df9628133d57754980d99fc3fad197739aee25a72b268663d29be20f8877fb14'}

class FaultCombinedTests(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
  context=PluginContext('vn_renpy_container');setup(context)
  self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
  for codec in context.archive_codecs.values():self.assets.register_archive_codec(codec)
  for codec in context.image_codecs.values():self.assets.register_image_codec(codec)
  for codec in context.formats.values():self.formats.register(codec)
 def load(self,pid):
  folder=plugin_path(PLUGINS, pid); manifest=json.loads((folder/'plugin.json').read_text(encoding='utf-8'))
  return folder,manifest,read_profile_bundle(folder,manifest)[0]
 def test_catalog_schema_and_exact_qualified_component_merge(self):
  for i,pid in enumerate(PACKAGES):
   with self.subTest(pid=pid):
    folder,manifest,profile=self.load(pid);validate_manifest(manifest)
    self.assertEqual(sha256((folder/'profiles.json').read_bytes()).hexdigest(),PROFILE_SHA256[pid])
    self.assertFalse(manifest['enabled_by_default']);self.assertEqual(manifest['capabilities'],['game_profiles'])
    self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
    self.assertEqual({p.name for p in folder.iterdir()},{'plugin.json','profiles.json','profile-catalog.json','README.md','LICENSE'})
    schema=json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))
    Draft202012Validator(schema).validate(profile_to_dict(profile))
    self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
    catalog=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
    self.assertEqual({k:catalog[k] for k in HEADER_FIELDS},{k:getattr(profile,k) for k in HEADER_FIELDS})
    self.assertEqual(len(profile.sources),(4,3)[i]); shared=next(s for s in profile.sources if s.name=='game/archive.rpa')
    self.assertEqual(sum(r.kind=='dialogue' for r in shared.rules),(4,2)[i]);self.assertTrue(any(r.kind=='image' for r in shared.rules))
    self.assertTrue(all(dict(r.codec.config)=={'variant':VARIANT} for r in shared.rules if r.kind=='dialogue'))
 def test_same_archive_image_and_dialogue_edit_host_fresh_and_delta(self):
  png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4); changed_png=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
  for pid in PACKAGES:
   with self.subTest(pid=pid),TemporaryDirectory(prefix='fault-combined-owned-') as tmp:
    product=self.load(pid)[2]; originals={};sources=[]; rule=None
    for i,source in enumerate(product.sources):
     entries=[(f'owned/{i}.png',png),('opaque.bin',b'unchanged owned bytes')]
     if source.name=='game/archive.rpa':
      rule=next(r for r in source.rules if r.kind=='dialogue')
      entries.append((rule.pattern,document_fixture([say(text('Owned speech'))],VARIANT)))
     raw=archive_fixture(entries);originals[source.name]=raw;sources.append(replace(source,sha256=sha256(raw).hexdigest()))
    product=replace(product,sources=tuple(sources));root=Path(tmp);ctx=NativePackageContext('en','pl')
    work=create_workspace({k:BytesIO(v) for k,v in originals.items()},product,root/'work',self.assets,self.formats,context=ctx,import_kinds=['dialogue','image'],reserve_bytes=0)
    self.assertEqual(len(work.manifest['assets']),len(sources)+1)
    noop=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
    for k,v in originals.items():self.assertEqual((noop.root/k).read_bytes(),v)
    dialogue=next(x for x in work.manifest['assets'] if x['kind']=='dialogue')
    img=next(x for x in work.manifest['assets'] if x['kind']=='image' and x['source_name']=='game/archive.rpa')
    adapter=self.formats.get(rule.codec.codec_id);cfg=dict(rule.codec.config)
    doc=adapter.parse((work.root/dialogue['document_path']).read_bytes(),cfg)
    docout=adapter.render(doc,{doc.units[0].key:'Owned changed'},cfg)
    out=export_workspace(work.root,root/'out',self.assets,self.formats,document_replacements={dialogue['document_path']:docout},image_replacements={img['frames'][0]['image_path']:changed_png},reserve_bytes=0)
    changed={k:(out.root/k).read_bytes() for k in originals};self.assertEqual([k for k in originals if originals[k]!=changed[k]],['game/archive.rpa'])
    self.assertEqual(changed['game/archive.rpa'][34:len(originals['game/archive.rpa'])],originals['game/archive.rpa'][34:])
    shared=next(s for s in sources if s.name=='game/archive.rpa')
    archive=self.assets.get_archive_codec(shared.archive.codec_id,shared.archive.version)
    archive_cfg=dict(shared.archive.config)
    before=archive.inspect(BytesIO(originals[shared.name]),archive_cfg)
    after=archive.inspect(BytesIO(changed[shared.name]),archive_cfg)
    changed_keys={dialogue['member_key'],img['member_key']}
    def untouched(index):
     return [(m.key,m.name,m.size,m.state.offset) for m in index.members if m.key not in changed_keys]
    self.assertEqual(untouched(before),untouched(after))
    fresh_profile=replace(product,sources=tuple(replace(s,sha256=sha256(changed[s.name]).hexdigest()) for s in sources))
    fresh=create_workspace({k:BytesIO(v) for k,v in changed.items()},fresh_profile,root/'fresh',self.assets,self.formats,context=ctx,import_kinds=['dialogue','image'],reserve_bytes=0)
    fd=next(x for x in fresh.manifest['assets'] if x['kind']=='dialogue');d=adapter.parse((fresh.root/fd['document_path']).read_bytes(),cfg)
    self.assertEqual(d.units[0].source,'Owned changed')
    fi=next(x for x in fresh.manifest['assets'] if x['kind']=='image' and x['source_name']=='game/archive.rpa')
    self.assertEqual(decode_png_rgba((fresh.root/fi['frames'][0]['image_path']).read_bytes())[2],decode_png_rgba(changed_png)[2])
    old=originals['game/archive.rpa'];new=changed['game/archive.rpa'];delta=BytesIO();applied=BytesIO()
    encode(BytesIO(old),BytesIO(new),delta,original_size=len(old),output_size=len(new));decode(BytesIO(old),BytesIO(delta.getvalue()),applied,original_size=len(old),output_size=len(new))
    self.assertEqual(applied.getvalue(),new)
if __name__=='__main__':unittest.main()
