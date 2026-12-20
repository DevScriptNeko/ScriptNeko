"""Owned staged package registration test; no game files."""
from pathlib import Path
import sys,json,unittest
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'src'),str(root)]
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from scriptneko.game_assets.profile_bundle import read_profile_bundle
class Discovery(unittest.TestCase):
 def test_disabled_discovery_and_four_pinned_choices(self):
  folder=(root/'plugins').resolve();m=PluginManager(folder,config_getter=lambda:{});self.addCleanup(m.shutdown)
  self.assertFalse([e for e in m.discovery_errors if e.get('directory') in ('vn_unity_tina_context','profile_christmas_tina_text')]);self.assertFalse(m.enabled('vn_unity_tina_context'));self.assertFalse(m.enabled('profile_christmas_tina_text'))
  ctx=m.load('vn_unity_tina_context');self.assertEqual(set(ctx.formats),{'vn_unity_tina_context:rows'})
  p=plugin_path(folder, 'profile_christmas_tina_text');profiles=read_profile_bundle(p,json.loads((p/'plugin.json').read_text()));self.assertEqual(len(profiles),4)
  self.assertEqual({x.sources[0].sha256 for x in profiles},{'f4d1b29fe7df374b3b844ee6e3be7748318323e5fd1cba4b174c5cf841e3dfac'})
  self.assertEqual({next(iter(x.sources[0].rules)).codec.config['language'] for x in profiles},{'en','ja','zh-Hans','zh-Hant'})
if __name__=='__main__':unittest.main()
