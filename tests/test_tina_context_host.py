"""Owned synthetic host no-op / edit / fresh / delta."""
from pathlib import Path
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryDirectory
import json,struct,sys,types,importlib.util,unittest
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'src'),str(root)]
from tests.test_rewrite_unity_serialized import fixture
from plugins.vn_unity_container.serialized import SerializedArchiveCodec,VARIANT
from scriptneko.sdk import NativePackageContext
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_patches.delta import encode,decode
from plugins.vn_unity_tina_context import format as mod
def field(v):return struct.pack('<i',len(v))+v+b'\0'*(-len(v)%4)
def native(text):return field(b'owned')+field(text)
class Host(unittest.TestCase):
 def test_full_host_flow_and_untouched_records(self):
  value=native(b'msgctxt "owned.key"\nmsgstr "Owned"\n');raw,_,_=fixture([(1,49,value),(2,1,b'opaque')],version=17,unity_version='2017.4.25f1')
  archive=SerializedArchiveCodec();idx=archive.inspect(BytesIO(raw),{'variant':VARIANT,'unity_version':'2017.4.25f1'});fm=mod.TinaContextFormat();cfg={'variant':mod.VARIANT,'unity_version':'2017.4.25f1','language':'en'}
  assets,formats=GameAssetRegistry(),FormatRegistry();assets.register_archive_codec(archive);formats.register(fm)
  manifest={'id':'owned','name':'Owned','version':'1.0.0','api_version':2,'min_sdk':'2.20.0','enabled_by_default':False,'capabilities':['game_profiles'],'game_profiles':['owned:test'],'game_profiles_file':'profiles.json'}
  src={'name':'game/a','sha256':sha256(raw).hexdigest(),'archive':{'codec_id':archive.codec_id,'version':archive.version,'config':{'variant':VARIANT,'unity_version':'2017.4.25f1'}},'rules':[{'pattern':idx.members[0].name,'kind':'dialogue','codec':{'codec_id':fm.format_id,'version':fm.version,'config':cfg}}]}
  bundle={'schema_version':1,'profiles':[{'profile_id':'owned:test','version':'1.0.0','name':'Owned','engine':'Owned','edition':'Owned','sources':[src]}]}
  with TemporaryDirectory(prefix='tina-owned-') as t:
   t=Path(t);p=t/'profile';p.mkdir();(p/'profiles.json').write_text(json.dumps(bundle));profile=read_profile_bundle(p,manifest)[0];ctx=NativePackageContext('en','pl')
   w=create_workspace({'game/a':BytesIO(raw)},profile,t/'work',assets,formats,context=ctx,import_kinds=['dialogue'],reserve_bytes=0);item=w.manifest['assets'][0];d=fm.parse((w.root/item['document_path']).read_bytes(),cfg)
   no=export_workspace(w.root,t/'noop',assets,formats,reserve_bytes=0);self.assertEqual((no.root/'game/a').read_bytes(),raw)
   changed=fm.render(d,{d.units[0].key:'Owned changed'},cfg);out=export_workspace(w.root,t/'out',assets,formats,document_replacements={item['document_path']:changed},reserve_bytes=0);built=(out.root/'game/a').read_bytes()
   fresh_index=archive.inspect(BytesIO(built),{'variant':VARIANT,'unity_version':'2017.4.25f1'})
   old_other,new_other=idx.members[1],fresh_index.members[1];self.assertEqual(old_other,new_other)
   old_body,new_body=BytesIO(),BytesIO();archive.read_member(BytesIO(raw),idx,old_other.key,old_body,{'variant':VARIANT,'unity_version':'2017.4.25f1'});archive.read_member(BytesIO(built),fresh_index,new_other.key,new_body,{'variant':VARIANT,'unity_version':'2017.4.25f1'})
   self.assertEqual(old_body.getvalue(),b'opaque');self.assertEqual(new_body.getvalue(),old_body.getvalue());self.assertEqual(built[idx.state.data_offset:len(raw)],raw[idx.state.data_offset:])
   new=replace(profile,sources=(replace(profile.sources[0],sha256=sha256(built).hexdigest()),));fresh=create_workspace({'game/a':BytesIO(built)},new,t/'fresh',assets,formats,context=ctx,import_kinds=['dialogue'],reserve_bytes=0);d2=fm.parse((fresh.root/fresh.manifest['assets'][0]['document_path']).read_bytes(),cfg);self.assertEqual(d2.units[0].source,'Owned changed')
   delta,recovered=BytesIO(),BytesIO();encode(BytesIO(raw),BytesIO(built),delta,original_size=len(raw),output_size=len(built));decode(BytesIO(raw),BytesIO(delta.getvalue()),recovered,original_size=len(raw),output_size=len(built));self.assertEqual(recovered.getvalue(),built)
if __name__=='__main__':unittest.main()
