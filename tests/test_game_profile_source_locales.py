"""Source-language admission tests against the production SDK."""
import unittest
from unittest.mock import Mock
from scriptneko.game_assets.contracts import GameAssetError,profile_from_dict,profile_to_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import validate_profile_context,inspect_sources
from scriptneko.game_assets.profile_bundle import validate_profile_sdk,ProfileBundleError
from scriptneko.project_packages.native_game_assets import validate_context
from scriptneko.project_packages.archive import PackageError

def data(locales=None):
 d={'profile_id':'profile_test:source-locale','version':'1.0.0','name':'Owned','engine':'Owned','edition':'Owned','sources':[{'name':'game/dialogue.bin','archive':{'codec_id':'codec_test:archive','version':'1.0.0'},'rules':[{'pattern':'story.txt','kind':'dialogue','codec':{'codec_id':'codec_test:dialogue','version':'1.0.0'}}]},{'name':'game/images.bin','archive':{'codec_id':'codec_test:archive','version':'1.0.0'},'rules':[{'pattern':'image.png','kind':'image','codec':{'codec_id':'codec_test:raster','version':'1.0.0'}}]}]}
 if locales is not None:d['source_locales']=locales
 return d
class SourceLocaleCandidate(unittest.TestCase):
 def test_legacy_snapshot_omits_new_field(self):
  original=profile_from_dict(data());snapshot=profile_to_dict(original)
  self.assertNotIn('source_locales',snapshot);self.assertEqual(profile_from_dict(snapshot),original)
 def test_new_field_roundtrips_exactly(self):
  profile=profile_from_dict(data(['ru','ja-JP']));self.assertEqual(profile.source_locales,('ru','ja-JP'));self.assertEqual(profile_to_dict(profile)['source_locales'],['ru','ja-JP']);self.assertEqual(profile_from_dict(profile_to_dict(profile)),profile)
 def test_wrong_language_rejected_without_touching_input_or_registry(self):
  profile=profile_from_dict(data(['ru']));stream=Mock();registry=Mock()
  with self.assertRaises(GameAssetError) as caught:inspect_sources({'game/dialogue.bin':stream},profile,registry,context=NativePackageContext('en','pl'),selected_sources=['game/dialogue.bin'],import_kinds=['dialogue'])
  self.assertEqual(caught.exception.code,'source_locale');stream.assert_not_called();self.assertEqual(stream.method_calls,[]);self.assertEqual(registry.method_calls,[])
 def test_correct_and_image_only_scopes_pass(self):
  profile=profile_from_dict(data(['ru']));registry=Mock()
  validate_profile_context(profile,registry,NativePackageContext('ru','pl'),selected_sources=['game/dialogue.bin'],import_kinds=['dialogue'])
  validate_profile_context(profile,registry,NativePackageContext('en','pl'),selected_sources=['game/images.bin'],import_kinds=['image'])
  validate_profile_context(profile,registry,NativePackageContext('en','pl'),selected_sources=['game/images.bin'],import_kinds=['dialogue','image'])
  with self.assertRaises(GameAssetError):validate_profile_context(profile,registry,NativePackageContext('en','pl'),selected_sources=['game/dialogue.bin','game/images.bin'],import_kinds=['dialogue','image'])
 def test_malformed_or_duplicate_source_locales_rejected(self):
  for values in ([],['ru','ru'],['RU'],[None],['a/b'],['x'*129],['ru']*65,'ru'):
   with self.subTest(values=values),self.assertRaises(GameAssetError):profile_from_dict(data(values))
 def test_scoped_profile_requires_new_sdk_floor(self):
  profile=profile_from_dict(data(['ru']))
  with self.assertRaises(ProfileBundleError):validate_profile_sdk([profile],'2.23.0')
  validate_profile_sdk([profile],'2.24.0');validate_profile_sdk([profile_from_dict(data())],'2.20.0')
 def test_portable_restore_rejects_forged_mismatched_context(self):
  workspace={'native_context':{'source_locale':'en','target_locale':'pl'},'profile':profile_to_dict(profile_from_dict(data(['ru']))),
             'sources':[{'name':'game/dialogue.bin'}],'assets':[]}
  value={'workspace':workspace,'import_kinds':['dialogue']};metadata={'source_locale':'en','target_locale':'pl'}
  with self.assertRaises(PackageError):validate_context(value,metadata)
  workspace['native_context']['source_locale']='ru';metadata['source_locale']='ru';validate_context(value,metadata)
if __name__=='__main__':unittest.main()
