"""Synthetic Unity v17 host import/export and delta; no game content."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json,os,unittest
from tests.profile_paths import plugin_path, use_staged_plugins
use_staged_plugins()
from test_rewrite_unity_serialized import fixture,text
from plugins.vn_unity_container.plugin import setup as unity_setup
from plugins.vn_unity_wee_xml.plugin import setup as xml_setup
from scriptneko.sdk import PluginContext,NativePackageContext
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.game_patches.delta import encode,decode
ROOT=Path.cwd();PLUGINS=Path(os.environ.get('SCRIPTNEKO_TEST_PLUGIN_DIR',ROOT/'plugins')).resolve()
class Host(unittest.TestCase):
 def test_synthetic_source_import_noop_edit_fresh_delta(self):
  assets=GameAssetRegistry();formats=FormatRegistry()
  for identity,setup in [('vn_unity_container',unity_setup),('vn_unity_wee_xml',xml_setup)]:
   ctx=PluginContext(identity);setup(ctx)
   for c in ctx.archive_codecs.values():assets.register_archive_codec(c)
   for c in ctx.formats.values():formats.register(c)
  for game in (1,2,3):
   folder=plugin_path(PLUGINS, f'profile_wee{game}_hd_dialogues');manifest=json.loads((folder/'plugin.json').read_text());profile=read_profile_bundle(folder,manifest)[0];src=profile.sources[0];rule=replace(src.rules[0],pattern='class-49/path-p7.textasset')
   xml='<?xml version="1.0" encoding="utf-16"?><document script="owned" lang="en"><row line="1"><translation>Own words</translation></row></document>'
   unity=dict(src.archive.config)['unity_version'];raw,_,offset=fixture([(7,49,text('owned-name')+text(xml)),(8,1,b'owned opaque payload')],unity_version=unity)
   src=replace(src,sha256=sha256(raw).hexdigest(),rules=(rule,));profile=replace(profile,sources=(src,))
   with self.subTest(game=game),TemporaryDirectory(prefix='sn-wee-host-owned-') as name:
    home=Path(name);ctx=NativePackageContext('en','pl');work=create_workspace({src.name:BytesIO(raw)},profile,home/'work',assets,formats,context=ctx,import_kinds=['dialogue'],reserve_bytes=0)
    self.assertEqual(len(work.manifest['assets']),1);item=work.manifest['assets'][0];config=dict(rule.codec.config);fmt=formats.get(rule.codec.codec_id);doc=fmt.parse((work.root/item['document_path']).read_bytes(),config)
    self.assertEqual(doc.units[0].source,'Own words');out=fmt.render(doc,{doc.units[0].key:'Changed & safe'},config)
    noop=export_workspace(work.root,home/'noop',assets,formats,reserve_bytes=0);self.assertEqual((noop.root/src.name).read_bytes(),raw)
    built=export_workspace(work.root,home/'out',assets,formats,document_replacements={item['document_path']:out},reserve_bytes=0);new=(built.root/src.name).read_bytes();self.assertEqual(new[offset:len(raw)],raw[offset:])
    replacement=replace(src,sha256=sha256(new).hexdigest());fresh=replace(profile,sources=(replacement,));fw=create_workspace({src.name:BytesIO(new)},fresh,home/'fresh',assets,formats,context=ctx,import_kinds=['dialogue'],reserve_bytes=0)
    fi=fw.manifest['assets'][0];self.assertEqual(fmt.parse((fw.root/fi['document_path']).read_bytes(),config).units[0].source,'Changed & safe')
    delta=BytesIO();result=BytesIO();encode(BytesIO(raw),BytesIO(new),delta,original_size=len(raw),output_size=len(new));decode(BytesIO(raw),BytesIO(delta.getvalue()),result,original_size=len(raw),output_size=len(new));self.assertEqual(result.getvalue(),new)
if __name__=='__main__':unittest.main()
