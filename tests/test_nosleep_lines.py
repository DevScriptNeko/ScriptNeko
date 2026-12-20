"""Owned synthetic safety tests; no game data."""
from pathlib import Path
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryDirectory
import json,sys,unittest
root=Path.cwd()
from plugins.vn_nosleep_msgpack.format import NoSleepTextFormat,VARIANT,LINES_VARIANT
from plugins.vn_nosleep_msgpack import binary
from scriptneko.sdk import NativePackageContext,FormatError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.single_file import SingleFileArchiveCodec
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.formats import FormatRegistry

def mk(rows):return bytes([0x80+len(rows)])+b''.join(binary.string(k)+binary.string(v) for k,v in rows)
class Lines(unittest.TestCase):
 def setUp(self):
  self.codec=NoSleepTextFormat();self.raw=mk([('001_001','Hello\nworld'),('001_002','One\nTwo\nThree'),('001_003','<locked>'),('private','secret')]);self.cfg={'variant':LINES_VARIANT}
 def test_old_variant_unchanged(self):
  d=self.codec.parse(self.raw,{'variant':VARIANT});self.assertEqual(len(d.units),0);self.assertEqual(self.codec.render(d,{}, {'variant':VARIANT}),self.raw)
 def test_new_variant_preserves_exact_break_sequences(self):
  d=self.codec.parse(self.raw,self.cfg);self.assertEqual(len(d.units),2);self.assertEqual(self.codec.render(d,{},self.cfg),self.raw);self.assertEqual(self.codec.render(d,{x.key:x.source for x in d.units},self.cfg),self.raw)
  out=self.codec.render(d,{d.units[0].key:'Czesc\nswiecie',d.units[1].key:'Jeden\nDwa\nTrzy'},self.cfg);a=self.codec.parse(out,self.cfg)
  self.assertEqual([u.source for u in a.units],['Czesc\nswiecie','Jeden\nDwa\nTrzy']);self.assertEqual([(k,v) for k,v,_,_ in binary.read_map(binary.unpack(out))][2:],[('001_003','<locked>'),('private','secret')])
 def test_unsafe_or_changed_breaks_refused(self):
  d=self.codec.parse(self.raw,self.cfg);key=d.units[1].key
  for x in ('plain','A\r\nB\nC','A\rB\nC','A\nB\nC\n','A\n<x>\nC','A\nB\t\nC','A\nB\u2028\nC','A\nB\u200d\nC'):
   with self.subTest(v=x),self.assertRaises((FormatError,binary.Refused)):self.codec.render(d,{key:x},self.cfg)
 def test_line_break_diagnostic_is_specific_to_lines_variant(self):
  d=self.codec.parse(self.raw,self.cfg);key=d.units[1].key
  for target in ('plain','A\nB','A\nB\nC\n'):
   with self.subTest(target=target),self.assertRaises(FormatError) as caught:self.codec.render(d,{key:target},self.cfg)
   self.assertEqual(caught.exception.diagnostic.code,'line_break_count');self.assertEqual(caught.exception.diagnostic.location,key);self.assertIn('original number of LF',str(caught.exception))
  old=self.codec.parse(mk([('001_001','hello')]),{'variant':VARIANT})
  with self.assertRaises(FormatError) as caught:self.codec.render(old,{old.units[0].key:'hello\nworld'},{'variant':VARIANT})
  self.assertEqual(caught.exception.diagnostic.code,'mapping')
 def test_unsupported_newline_source_remains_opaque(self):
  for v in ('One\rTwo','One\r\nTwo','One\u2028Two','\n'.join(['X']*66),'One\tTwo'):
   with self.subTest(v=v):self.assertEqual(len(self.codec.parse(mk([('001_001',v)]),self.cfg).units),0)
 def test_private_host_rejects_hidden_changes_and_accepts_lines(self):
  with TemporaryDirectory(prefix='sn-owned-lines-') as tmp:
   home=Path(tmp);ar=SingleFileArchiveCodec('owned:loose');reg=GameAssetRegistry();reg.register_archive_codec(ar);fmt=FormatRegistry();fmt.register(self.codec)
   manifest={'id':'owned','name':'Owned','version':'1.0.0','api_version':2,'min_sdk':'2.20.0','enabled_by_default':False,'capabilities':['game_profiles'],'game_profiles':['owned:test'],'game_profiles_file':'profiles.json'}
   source={'name':'owned/a','sha256':sha256(self.raw).hexdigest(),'archive':{'codec_id':'owned:loose','version':'1.0.0','config':{'member_name':'a'}},'rules':[{'pattern':'a','kind':'dialogue','codec':{'codec_id':self.codec.format_id,'version':self.codec.version,'config':self.cfg}}]}
   profile=home/'p';profile.mkdir();(profile/'profiles.json').write_text(json.dumps({'schema_version':1,'profiles':[{'profile_id':'owned:test','version':'1.0.0','name':'Owned','engine':'Owned','edition':'Owned','sources':[source]}]}));p=read_profile_bundle(profile,manifest)[0]
   work=create_workspace({'owned/a':BytesIO(self.raw)},p,home/'work',reg,fmt,context=NativePackageContext('ja','en'),import_kinds=['dialogue'],reserve_bytes=0);item=work.manifest['assets'][0];d=self.codec.parse(self.raw,self.cfg);valid=self.codec.render(d,{d.units[0].key:'Hi\nthere'},self.cfg);out=export_workspace(work.root,home/'good',reg,fmt,document_replacements={item['document_path']:valid},reserve_bytes=0);self.assertEqual((out.root/'owned/a').read_bytes(),valid)
   attack=mk([('001_001','Hi\nthere'),('001_002','One\nTwo\nThree'),('001_003','<locked>'),('private','changed')]);self.assertEqual([(x.key,x.source) for x in self.codec.parse(attack,self.cfg).units],[(x.key,x.source) for x in self.codec.parse(valid,self.cfg).units])
   with self.assertRaises(GameAssetError):export_workspace(work.root,home/'bad',reg,fmt,document_replacements={item['document_path']:attack},reserve_bytes=0)
   self.assertFalse((home/'bad').exists())
if __name__=='__main__':unittest.main()
