"""Metadata checks for pinned local WEE profiles; no game assets."""
from pathlib import Path
import json,os,re,unittest
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path, use_staged_plugins
use_staged_plugins()
from plugin_manifest import validate_manifest
from scriptneko.sdk import profile_to_dict
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.catalog import HEADER_FIELDS,read_profile_catalog
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.formats import FormatRegistry
from scriptneko.sdk import PluginContext
from plugins.vn_unity_container.plugin import setup as unity_setup
from plugins.vn_unity_wee_xml.plugin import setup as xml_setup
ROOT=Path.cwd();PLUGINS=Path(os.environ.get('SCRIPTNEKO_TEST_PLUGIN_DIR',ROOT/'plugins')).resolve();COUNTS=((98,96),(101,99),(70,70));HASHES=('3578d6c3d76c6e39a01f690dec5651080fbd36bf9d699624ea89c5282808680c','f3d81d15407fa5360748f3e36bce1384d0ddca1975cd04ae1c3ddedad18a8413','1e461066d18ea07fe621335a15f40810219382c4314f58f3994ac4411c4457b0')
class Profiles(unittest.TestCase):
 def test_schema_catalog_rules_and_pinning(self):
  assets=GameAssetRegistry();formats=FormatRegistry()
  for id,setup in [('vn_unity_container',unity_setup),('vn_unity_wee_xml',xml_setup)]:
   ctx=PluginContext(id);setup(ctx)
   for c in ctx.archive_codecs.values():assets.register_archive_codec(c)
   for c in ctx.formats.values():formats.register(c)
  schema=json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text())
  for n in (1,2,3):
   folder=plugin_path(PLUGINS, f'profile_wee{n}_hd_dialogues');manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'));validate_manifest(manifest)
   self.assertFalse(manifest['enabled_by_default']);profiles=read_profile_bundle(folder,manifest);self.assertEqual(len(profiles),2)
   self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
   rulesets=[]
   for i,p in enumerate(profiles):
    Draft202012Validator(schema).validate(profile_to_dict(p));self.assertEqual(profile_capabilities(p,assets,formats),{'read':True,'write':True,'reason':None})
    c=read_profile_catalog({'path':folder,'manifest':manifest})[p.profile_id];self.assertEqual({k:c[k] for k in HEADER_FIELDS},{k:getattr(p,k) for k in HEADER_FIELDS})
    self.assertEqual(len(p.sources),1);src=p.sources[0];self.assertEqual(src.sha256,HASHES[n-1]);self.assertEqual(len(src.rules),COUNTS[n-1][i]);lang=('en','ja')[i];patterns=set()
    for r in src.rules:
     self.assertIsNotNone(re.fullmatch(r'class-49/path-p[0-9]+[.]textasset',r.pattern));self.assertNotIn(r.pattern,patterns);patterns.add(r.pattern)
     self.assertEqual(r.kind,'dialogue');self.assertEqual(r.codec.codec_id,'vn_unity_wee_xml:rows');self.assertEqual(dict(r.codec.config)['language'],lang)
     self.assertEqual(dict(r.codec.config)['unity_version'],'2018.4.0f1' if n==3 else '2018.4.36f1')
    rulesets.append(patterns)
   self.assertFalse(rulesets[0]&rulesets[1])
if __name__=='__main__':unittest.main()
