"""No game data: discovery and exact profile schema checks."""
from pathlib import Path
import sys,json,unittest
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'src'),str(root)]
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from scriptneko.game_assets.profile_bundle import read_profile_bundle
class Tests(unittest.TestCase):
 def test_profiles_disabled_and_explicit_columns(self):
  folder=root/'plugins';mgr=PluginManager(folder,config_getter=lambda:{});self.addCleanup(mgr.shutdown)
  self.assertFalse([e for e in mgr.discovery_errors if e.get('directory') in ('vn_letter_sqlite','profile_letter_sqlite_text')]);self.assertFalse(mgr.enabled('vn_letter_sqlite'));self.assertFalse(mgr.enabled('profile_letter_sqlite_text'))
  self.assertEqual(set(mgr.load('vn_letter_sqlite').formats),{'vn_letter_sqlite:rows','vn_letter_sqlite:protected-ui'})
  path=(plugin_path(folder, 'profile_letter_sqlite_text')).resolve();profiles=read_profile_bundle(path,json.loads((path/'plugin.json').read_text()));self.assertEqual(len(profiles),4)
  self.assertEqual([len(x.sources) for x in profiles],[2,3,3,3]);self.assertEqual(len({x.sources[0].sha256 for x in profiles}),1)
  self.assertEqual({x.profile_id.split(':')[1].split('-')[0] for x in profiles},{'en','cn','ru','zh'})
if __name__=='__main__':unittest.main()
