"""Owned synthetic export transaction checks; no game files."""
from pathlib import Path
from io import BytesIO
from hashlib import sha256
from tempfile import TemporaryDirectory
from unittest.mock import patch
import importlib.util, json, sys, unittest

root=Path.cwd();sys.path[:0]=[str(root/'src'),str(root/'tests'),str(root)]
from test_rewrite_unity_serialized import fixture,texture
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec,VARIANT
from plugins.vn_unity_container.texture import RawTextureCodec,VARIANT as TEXTURE
from scriptneko.sdk import NativePackageContext,decode_png_rgba,encode_rgba_png,GameAssetError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
import plugins.vn_unity_container.texture_package as texture_package

import scriptneko.game_assets.workspace as candidate

class Safety(unittest.TestCase):
 def setUp(self):
  self.temp=TemporaryDirectory(prefix='sn-export-owned-');self.addCleanup(self.temp.cleanup);self.home=Path(self.temp.name)
  pixels=bytes(range(16));self.raw,_,_=fixture([(9,28,texture(streamed=False,pixels=pixels)),(10,49,b'owned opaque')])
  self.resource=b'GAP'+pixels+b'OWN'+b'A'*200000
  cfg={'variant':VARIANT,'unity_version':'2018.4.9f1','asset_file':'owned.assets','resource_files':['pixels.resS']}
  icfg={'variant':TEXTURE,'unity_version':'2018.4.9f1'}
  manifest={'id':'owned','name':'Owned','version':'1.0.0','api_version':2,'min_sdk':'2.20.0','enabled_by_default':False,'capabilities':['game_profiles'],'game_profiles':['owned:test'],'game_profiles_file':'profiles.json'}
  src={'name':'owned.assets','package':{'codec_id':'vn_unity_container:serialized-textures','version':'1.0.0','config':cfg},
   'rules':[{'pattern':'*.texture2d','kind':'image','codec':{'codec_id':'vn_unity_container:texture2d-raw','version':'1.0.0','config':icfg}}],
   'files':[{'name':'owned.assets','sha256':sha256(self.raw).hexdigest()},{'name':'pixels.resS','sha256':sha256(self.resource).hexdigest()}]}
  bundle={'schema_version':1,'profiles':[{'profile_id':'owned:test','version':'1.0.0','name':'Owned','engine':'Owned','edition':'Owned','sources':[src]}]}
  folder=self.home/'profile';folder.mkdir();(folder/'profiles.json').write_text(json.dumps(bundle));self.profile=read_profile_bundle(folder,manifest)[0]
  self.assets,self.formats=GameAssetRegistry(),FormatRegistry();self.assets.register_package_codec(SerializedTexturePackageCodec());self.assets.register_image_codec(RawTextureCodec())
  self.input_asset,self.input_resource=BytesIO(self.raw),BytesIO(self.resource)
  self.work=candidate.create_workspace({'owned.assets':self.input_asset,'pixels.resS':self.input_resource},self.profile,self.home/'work',self.assets,self.formats,context=NativePackageContext('en','pl'),import_kinds=['image'],reserve_bytes=0)
  self.item=self.work.manifest['assets'][0];p=self.work.root/self.item['frames'][0]['image_path'];w,h,rgba=decode_png_rgba(p.read_bytes());self.changed=encode_rgba_png(w,h,bytes([rgba[0]^1])+rgba[1:])
  entry=next(s for s in self.work.manifest['sources'] if s['name']=='pixels.resS');self.baseline=self.work.root/entry['original_path']

 def run_export(self,**kwargs):
  return candidate.export_workspace(self.work.root,self.home/'out',self.assets,self.formats,image_replacements={self.item['frames'][0]['image_path']:self.changed},reserve_bytes=0,**kwargs)

 def assert_inputs_untouched(self):
  self.assertEqual(self.input_asset.getvalue(),self.raw);self.assertEqual(self.input_resource.getvalue(),self.resource)

 def test_normal_export_preserves_sidecar(self):
  result=self.run_export();self.assertEqual((result.root/'pixels.resS').read_bytes(),self.resource);self.assert_inputs_untouched()

 def test_mutation_after_preflight_fails_closed(self):
  state={'done':False}
  def progress(event):
   if event['phase']=='prepare_export' and not state['done']:
    state['done']=True
    with self.baseline.open('r+b') as f:f.seek(100000);f.write(b'Z')
  with self.assertRaises(GameAssetError):self.run_export(progress=progress)
  self.assertTrue(state['done']);self.assertFalse((self.home/'out').exists());self.assert_inputs_untouched()

 def test_mutation_after_preflight_in_noop_fails_closed(self):
  state={'done':False}
  def progress(event):
   if event['phase']=='prepare_export' and not state['done']:
    state['done']=True
    with self.baseline.open('r+b') as f:f.seek(100000);f.write(b'Z')
  with self.assertRaises(GameAssetError):
   candidate.export_workspace(self.work.root,self.home/'out',self.assets,self.formats,progress=progress,reserve_bytes=0)
  self.assertTrue(state['done']);self.assertFalse((self.home/'out').exists());self.assert_inputs_untouched()

 def test_mutation_during_sidecar_copy_fails_closed(self):
  original=texture_package._write;state={'done':False}
  def write(out,data):
   if len(data)==65536 and not state['done']:
    state['done']=True
    with self.baseline.open('r+b') as f:f.seek(100000);f.write(b'Z')
   return original(out,data)
  with patch.object(texture_package,'_write',side_effect=write):
   with self.assertRaises(GameAssetError):self.run_export()
  self.assertTrue(state['done']);self.assertFalse((self.home/'out').exists());self.assert_inputs_untouched()

 def test_restored_source_after_midcopy_mutation_still_fails_closed(self):
  original=texture_package._write;state={'blocks':0}
  def write(out,data):
   if len(data)==65536:
    state['blocks']+=1
    if state['blocks'] in (1,3):
     with self.baseline.open('r+b') as f:f.seek(170000);f.write(b'Z' if state['blocks']==1 else b'A')
   return original(out,data)
  with patch.object(texture_package,'_write',side_effect=write):
   with self.assertRaises(GameAssetError):self.run_export()
  self.assertGreaterEqual(state['blocks'],3);self.assertEqual(self.baseline.read_bytes(),self.resource)
  self.assertFalse((self.home/'out').exists());self.assert_inputs_untouched()

 def test_cancel_does_not_publish(self):
  state={'cancelled':False}
  def progress(event):
   if event['phase']=='prepare_export':state['cancelled']=True
  with self.assertRaises(GameAssetError):self.run_export(progress=progress,cancel=lambda:state['cancelled'])
  self.assertFalse((self.home/'out').exists());self.assert_inputs_untouched()

 def test_output_changed_after_rebuild_is_rejected(self):
  state={'done':False}
  def progress(event):
   if event['phase']=='verify_export' and not state['done']:
    state['done']=True;stage=next(self.home.glob('.game-export-*'))
    with (stage/'pixels.resS').open('r+b') as f:f.seek(100000);f.write(b'Z')
  with self.assertRaises(GameAssetError):self.run_export(progress=progress)
  self.assertTrue(state['done']);self.assertFalse((self.home/'out').exists());self.assert_inputs_untouched()

if __name__=='__main__':unittest.main()
