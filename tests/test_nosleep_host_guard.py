"""Synthetic regression for canonical native replacements; no game assets required.

Run with the project root and src on PYTHONPATH. The optional
SCRIPTNEKO_TEST_WORKSPACE_FILE selects a candidate host implementation.
Without it, this exercises the installed ScriptNeko workspace module.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from io import BytesIO
import importlib,importlib.util,json,os,sys,unittest
from scriptneko.sdk import NativePackageContext
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.single_file import SingleFileArchiveCodec
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.formats import FormatRegistry
from plugins.vn_nosleep_msgpack.format import NoSleepTextFormat,VARIANT
from plugins.vn_nosleep_msgpack import binary

candidate=os.environ.get('SCRIPTNEKO_TEST_WORKSPACE_FILE')
if candidate:
 spec=importlib.util.spec_from_file_location('scriptneko.game_assets.workspace_nosleep_regression',candidate)
 host=importlib.util.module_from_spec(spec);sys.modules[spec.name]=host;spec.loader.exec_module(host)
else:host=importlib.import_module('scriptneko.game_assets.workspace')

def make_map(rows):
 assert len(rows)<16
 return bytes([0x80+len(rows)])+b''.join(binary.string(k)+binary.string(v) for k,v in rows)

class HostGuardTest(unittest.TestCase):
 def setUp(self):
  self.tmp=TemporaryDirectory(prefix='nosleep-owned-regression-');self.addCleanup(self.tmp.cleanup);self.t=Path(self.tmp.name)
  self.raw=make_map([('001_001','Hello'),('001_002','World'),('001_003','<locked>'),('secret','private')])
  self.codec=NoSleepTextFormat();self.cfg={'variant':VARIANT}
  archive=SingleFileArchiveCodec('owned:loose');self.assets=GameAssetRegistry();self.assets.register_archive_codec(archive);self.formats=FormatRegistry();self.formats.register(self.codec)
  manifest={'id':'owned','name':'Owned','version':'1.0.0','api_version':2,'min_sdk':'2.20.0','enabled_by_default':False,'capabilities':['game_profiles'],'game_profiles':['owned:test'],'game_profiles_file':'profiles.json'}
  source={'name':'owned/a','sha256':sha256(self.raw).hexdigest(),'archive':{'codec_id':'owned:loose','version':'1.0.0','config':{'member_name':'a'}},'rules':[{'pattern':'a','kind':'dialogue','codec':{'codec_id':self.codec.format_id,'version':self.codec.version,'config':self.cfg}}]}
  bundle={'schema_version':1,'profiles':[{'profile_id':'owned:test','version':'1.0.0','name':'Owned','engine':'Owned','edition':'Owned','sources':[source]}]}
  p=self.t/'profile';p.mkdir();(p/'profiles.json').write_text(json.dumps(bundle),encoding='utf8')
  profile=read_profile_bundle(p,manifest)[0]
  self.ws=host.create_workspace({'owned/a':BytesIO(self.raw)},profile,self.t/'work',self.assets,self.formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
  self.item=self.ws.manifest['assets'][0];self.doc=self.codec.parse((self.ws.root/self.item['document_path']).read_bytes(),self.cfg)
  self.assertEqual(len(self.doc.units),2)
 def export(self,data,name):
  return host.export_workspace(self.ws.root,self.t/name,self.assets,self.formats,document_replacements={self.item['document_path']:data},reserve_bytes=0)
 def test_two_legitimate_changes_and_noop(self):
  no=self.export(self.raw,'noop');self.assertEqual((no.root/'owned/a').read_bytes(),self.raw)
  a,b=(u.key for u in self.doc.units);data=self.codec.render(self.doc,{b:'Beta',a:'Alpha'},self.cfg)
  good=self.export(data,'good');self.assertEqual((good.root/'owned/a').read_bytes(),data)
  self.assertEqual([(k,v) for k,v,_,_ in binary.read_map(binary.unpack(data))],[('001_001','Alpha'),('001_002','Beta'),('001_003','<locked>'),('secret','private')])
 def test_reject_hidden_field(self):
  bad=make_map([('001_001','Hello'),('001_002','World'),('001_003','<locked>'),('secret','modified')])
  self.assertEqual([(u.key,u.source) for u in self.codec.parse(bad,self.cfg).units],[(u.key,u.source) for u in self.doc.units])
  with self.assertRaises(GameAssetError):self.export(bad,'bad-field')
  self.assertFalse((self.t/'bad-field').exists())
 def test_reject_hidden_markup_plus_valid_edit(self):
  bad=binary.pack_literal(make_map([('001_001','Alpha'),('001_002','World'),('001_003','<changed>'),('secret','private')]))
  with self.assertRaises(GameAssetError):self.export(bad,'bad-markup')
  self.assertFalse((self.t/'bad-markup').exists())
 def test_reject_noncanonical_noop(self):
  with self.assertRaises(GameAssetError):self.export(binary.pack_literal(self.raw),'bad-noop')
  self.assertFalse((self.t/'bad-noop').exists())

if __name__=='__main__':unittest.main()
