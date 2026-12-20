from pathlib import Path
import importlib.util,sys,struct,unittest,zlib,random
from dataclasses import replace
from scriptneko.sdk import GameAssetError,encode_rgba_png,decode_png_rgba
from plugins.vn_renpy_container import aseprite_layers as m
cfg={"variant":"aseprite-rgba-one-frame-normal-layers-v1"}
def chunk(kind,data):return struct.pack("<IH",6+len(data),kind)+data
def layer(name,visible):
 b=name.encode();return chunk(0x2004,struct.pack("<HHHHHHB3sH",2+visible,0,0,0,0,0,255,b"\0"*3,len(b))+b)
def cel(index,x,y,w,h,pixels):return chunk(0x2005,struct.pack("<HhhBHh5sHH",index,x,y,255,2,0,b"\0"*5,w,h)+zlib.compress(pixels))
def fixture():
 chunks=[chunk(0x2007,b"owned-profile"),layer("hidden",0),layer("shown",1),cel(0,0,0,4,4,bytes((1,2,3,255))*16),cel(1,1,1,2,2,bytes((9,8,7,200))*4)]
 frame=struct.pack("<IHHHHI",16+sum(map(len,chunks)),0xF1FA,len(chunks),100,0,0)+b"".join(chunks);header=bytearray(128);struct.pack_into("<IHHHHHI",header,0,128+len(frame),0xA5E0,1,4,4,32,1);return bytes(header)+frame
def chunks(raw):
 pos=144;out=[]
 while pos<len(raw):
  size,kind=struct.unpack_from("<IH",raw,pos);out.append((kind,raw[pos:pos+size]));pos+=size
 return out
class AsepriteCandidateTests(unittest.TestCase):
 def setUp(self):self.codec=m.AsepriteLayersCodec();self.raw=fixture()
 def test_exact_noop_and_layer_metadata(self):
  doc=self.codec.decode(self.raw,cfg);self.assertEqual([f.frame_id for f in doc.frames],["layer-00","layer-01"]);self.assertEqual(self.codec.encode(doc,{},cfg),self.raw)
  self.assertEqual([(f.width,f.height) for f in doc.frames],[(4,4),(2,2)])
 def test_edit_layer_preserves_other_chunks_and_independent_pixels(self):
  doc=self.codec.decode(self.raw,cfg);old=decode_png_rgba(doc.frames[1].png)[2];new=bytes((21,22,23,24))+old[4:];out=self.codec.encode(doc,{"layer-01":encode_rgba_png(2,2,new)},cfg)
  before,after=chunks(self.raw),chunks(out);self.assertEqual(len(before),len(after))
  for i,((k,a),(k2,b)) in enumerate(zip(before,after)):
   self.assertEqual(k,k2)
   if i!=4:self.assertEqual(a,b)
   else:self.assertEqual(a[4:26],b[4:26]);self.assertEqual(zlib.decompress(b[26:]),new)
  self.assertEqual(decode_png_rgba(self.codec.decode(out,cfg).frames[1].png)[2],new)
 def test_reject_unknown_chunk_bad_geometry_and_oversized_zlib(self):
  variants=[];u=bytearray(self.raw);struct.pack_into("<H",u,148,0xABCD);variants.append(bytes(u));u=bytearray(self.raw);struct.pack_into("<H",u,6,2);variants.append(bytes(u))
  u=bytearray(self.raw);k,c=next((k,c) for k,c in chunks(self.raw) if k==0x2005);at=self.raw.find(c);struct.pack_into("<h",u,at+8,-1);variants.append(bytes(u))
  for raw in variants:
   with self.assertRaises(GameAssetError):self.codec.decode(raw,cfg)
  blob=bytearray(self.raw);k,c=next((k,c) for k,c in chunks(self.raw) if k==0x2005);at=self.raw.find(c);blob[at+26]^=255
  with self.assertRaises(GameAssetError):self.codec.decode(bytes(blob),cfg)
 def test_bad_replacements_and_forged_snapshot(self):
  doc=self.codec.decode(self.raw,cfg)
  with self.assertRaises(GameAssetError):self.codec.encode(doc,{"bad":doc.frames[0].png},cfg)
  with self.assertRaises(GameAssetError):self.codec.encode(doc,{"layer-00":encode_rgba_png(1,1,b"\xff"*4)},cfg)
  forged=replace(doc,frames=(replace(doc.frames[0],png=encode_rgba_png(4,4,b"\xff"*64)),*doc.frames[1:]))
  with self.assertRaises(GameAssetError):self.codec.encode(forged,{},cfg)
 def test_duplicate_missing_and_grouped_layers_are_rejected(self):
  entries=chunks(self.raw);cels=[c for k,c in entries if k==0x2005];second=self.raw.find(cels[1]);bad=bytearray(self.raw);struct.pack_into('<H',bad,second+6,0)
  with self.assertRaises(GameAssetError):self.codec.decode(bytes(bad),cfg)
  layers=[c for k,c in entries if k==0x2004];first=self.raw.find(layers[0]);bad=bytearray(self.raw);struct.pack_into('<H',bad,first+8,1)
  with self.assertRaises(GameAssetError):self.codec.decode(bytes(bad),cfg)
 def test_oversized_or_trailing_compressed_cel_is_rejected(self):
  entries=chunks(self.raw);cel=next(c for k,c in entries if k==0x2005);at=self.raw.find(cel)
  for compressed in (zlib.compress(b'X'*65),cel[26:]+b'junk'):
   modified=bytearray(cel[:26]+compressed);struct.pack_into('<I',modified,0,len(modified));raw=bytearray(self.raw[:at]+modified+self.raw[at+len(cel):]);struct.pack_into('<I',raw,0,len(raw));struct.pack_into('<I',raw,128,len(raw)-128)
   with self.assertRaises(GameAssetError):self.codec.decode(bytes(raw),cfg)
 def test_owned_workspace_import_noop_and_layer_export(self):
  from io import BytesIO
  from tempfile import TemporaryDirectory
  from hashlib import sha256
  from scriptneko.sdk import CodecRef,GameAssetRule,GameProfile,GameSource,NativePackageContext
  from scriptneko.game_assets.workspace import create_workspace,export_workspace
  from tests.test_gierki_renpy_graphics_profiles import archive,providers,RPA_CONFIG
  native=archive([('gui/a.aseprite',self.raw),('other.bin',b'owned-data')]);source=GameSource('game/archive.rpa',CodecRef('vn_renpy_container:rpa3-py2','1.0.0',RPA_CONFIG),(GameAssetRule('gui/a.aseprite','image',CodecRef('vn_renpy_container:aseprite-layers','1.0.0',cfg)),),sha256(native).hexdigest());profile=GameProfile('fixture:ase','1.0.0','Owned Ase','Synthetic','Test',(source,));assets,formats=providers()
  with TemporaryDirectory(prefix='ase-owned-') as temporary:
   root=Path(temporary);work=create_workspace({source.name:BytesIO(native)},profile,root/'work',assets,formats,context=NativePackageContext('en','pl'),import_kinds=['image'],reserve_bytes=0);asset=work.manifest['assets'][0];self.assertEqual(len(asset['frames']),2)
   noop=export_workspace(work.root,root/'same',assets,formats,reserve_bytes=0);self.assertEqual((noop.root/source.name).read_bytes(),native)
   frame=asset['frames'][1];rgba=decode_png_rgba((work.root/frame['image_path']).read_bytes())[2];changed=bytes((3,4,5,6))+rgba[4:];result=export_workspace(work.root,root/'out',assets,formats,image_replacements={frame['image_path']:encode_rgba_png(2,2,changed)},reserve_bytes=0)
   arc=assets.get_archive_codec(source.archive.codec_id,source.archive.version)
   with (result.root/source.name).open('rb') as stream:
    index=arc.inspect(stream,RPA_CONFIG);found={}
    for member in index.members:
     buf=BytesIO();arc.read_member(stream,index,member.key,buf,RPA_CONFIG);found[member.name]=buf.getvalue()
   self.assertEqual(found['other.bin'],b'owned-data');self.assertEqual(decode_png_rgba(self.codec.decode(found['gui/a.aseprite'],cfg).frames[1].png)[2],changed)
 def test_mutations_are_rejected_or_noop_exact(self):
  rng=random.Random(182021)
  for _ in range(300):
   raw=bytearray(self.raw);pos=rng.randrange(len(raw));raw[pos]^=1<<rng.randrange(8);raw=bytes(raw)
   try:doc=self.codec.decode(raw,cfg)
   except GameAssetError:continue
   self.assertEqual(self.codec.encode(doc,{},cfg),raw)
if __name__=="__main__":unittest.main()
