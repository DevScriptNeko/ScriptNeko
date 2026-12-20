"""Data-only exact-profile checks; no game assets required."""
from pathlib import Path
import json,os,sys,unittest
root=Path(os.environ.get('SCRIPTNEKO_TEST_ROOT',Path(__file__).resolve().parents[1]));stage=Path(os.environ.get('SCRIPTNEKO_TEST_STAGE',root))
sys.path[:0]=[str(root/'src'),str(root)]
from tests.profile_paths import plugin_path, use_staged_plugins
use_staged_plugins(project_stage=True)
from plugins.vn_tokyo_dark_selected.package import TokyoSelectedPackage
from plugins.vn_tokyo_dark_selected.selected_format import SelectedXML
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.sdk import NativePackageContext
from scriptneko.adapters.game_library_profile_selection import superseded_selections

EXPECTED={
 'data.js':'d7f84a1b27a954266a0e8e094cd1adcdfe28dc6448d711e13b7485bd7aaad1a1',
 'c2runtime.js':'c159d8610b96c25d76ac752acd5466aba8814083cec3690dc71866f8474a9fcc',
 'english.xml':'f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526',
 'japanese.xml':'4eee256d58bae042334786728b76d17d06aa5e1ad16dd629d038a3a7537b53fe'}
class Tests(unittest.TestCase):
 def test_combined_bundle_registers_current_and_saved_profiles_within_byte_limit(self):
  folder=plugin_path(stage / 'plugins', 'profile_tokyo_dark_combined')
  manifest=json.loads((folder/'plugin.json').read_bytes())
  profiles=read_profile_bundle(folder,manifest)
  installed={}
  for profile in profiles:
   package,*images=profile.sources
   files={(source.name,source.sha256) for source in images}
   files.update((entry.name,entry.sha256) for entry in package.files)
   installed[profile.profile_id]=(profile.profile_id,profile.version,'exact-install',files)
  defaults = {
   'profile_tokyo_dark_combined:en-windows-tv-choice-v7',
   'profile_tokyo_dark_combined:ja-windows-tv-choice-v7',
   'profile_tokyo_dark_combined:en-windows-credit-video-v9',
  }
  self.assertIn('profile_tokyo_dark_combined:en-windows-exact-v1',installed)
  self.assertIn('profile_tokyo_dark_combined:ja-windows-exact-v1',installed)
  records={manifest['id']:{'path':folder,'manifest':manifest}}
  self.assertEqual(superseded_selections(installed,records),set(installed)-defaults)
  if stage == root:
   optional_folder = plugin_path(root / 'plugins', 'profile_tokyo_dark_short_png')
   optional_manifest = json.loads((optional_folder / 'plugin.json').read_bytes())
   optional, = read_profile_bundle(optional_folder, optional_manifest)
   self.assertEqual(len(optional.sources), 787)
   self.assertNotIn('package.nw/sprite8-sheet0.png', {source.name for source in optional.sources})
   pins = frozenset((source.name, source.sha256) for source in optional.sources)
   records[optional_manifest['id']] = {'path': optional_folder, 'manifest': optional_manifest}
   installed[optional.profile_id] = (optional.profile_id, optional.version, 'exact-install', pins)
   self.assertEqual(superseded_selections(installed, records), set(installed) - defaults)
   installed[optional.profile_id] = (optional.profile_id, optional.version, 'another-install', pins)
   self.assertEqual(superseded_selections(installed, records), set(installed) - defaults - {optional.profile_id})
 def test_profiles_pin_exact_files_and_supported_configuration(self):
  folder=plugin_path(stage / 'plugins', 'profile_tokyo_dark_selected');manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'))
  self.assertFalse(manifest['enabled_by_default']);profiles=read_profile_bundle(folder,manifest);self.assertEqual(len(profiles),2)
  languages=set()
  for profile in profiles:
   self.assertEqual(len(profile.sources),1);pkg=profile.sources[0];cfg=dict(pkg.archive.config);language=cfg['language'];languages.add(language)
   self.assertEqual({f.name:f.sha256 for f in pkg.files},{'package.nw/'+n:EXPECTED[n] for n in ('data.js','c2runtime.js',language+'.xml')})
   TokyoSelectedPackage().validate_context(cfg,context=NativePackageContext('en','pl'))
   self.assertEqual(len(pkg.rules),1);rule=pkg.rules[0];self.assertEqual(rule.pattern,'package.nw/'+language+'.xml')
   SelectedXML().validate_config(dict(rule.codec.config))
  self.assertEqual(languages,{'english','japanese'})
if __name__=='__main__':unittest.main()
