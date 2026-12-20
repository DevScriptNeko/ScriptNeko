from io import BytesIO
from pathlib import Path
import struct,unittest,random
from PIL import Image
from scriptneko.sdk import GameAssetError,decode_png_rgba,encode_rgba_png
from tests.test_renpy_ico import fixture
from plugins.vn_renpy_container import ico_dib32 as module
old={"variant":"ico-dib32-alpha-zero-mask-v1"};new={"variant":"ico-dib32-alpha-zero-mask-xor-size-v2"}
def xor_sized():
 raw=bytearray(fixture());offset=struct.unpack_from("<I",raw,18)[0];struct.pack_into("<I",raw,offset+20,16);return bytes(raw)
class Candidate(unittest.TestCase):
 def setUp(self):self.codec=module.IcoDib32Codec();self.raw=xor_sized()
 def test_variant_separation_and_noop(self):
  with self.assertRaises(GameAssetError):self.codec.decode(self.raw,old)
  doc=self.codec.decode(self.raw,new);self.assertEqual(self.codec.encode(doc,{},new),self.raw)
  self.assertEqual(self.codec.encode(self.codec.decode(fixture(),old),{},old),fixture())
  self.assertEqual(self.codec.encode(self.codec.decode(fixture(),new),{},new),fixture())
 def test_edit_preserves_structures_and_pillow_pixels(self):
  doc=self.codec.decode(self.raw,new);frame=doc.frames[0];w,h,p=decode_png_rgba(frame.png);q=bytearray(p);q[0]^=1
  output=self.codec.encode(doc,{frame.frame_id:encode_rgba_png(w,h,bytes(q))},new);entries=module.parse(self.raw,new["variant"]);x=entries[0][4];end=x+w*h*4
  self.assertEqual(output[:x],self.raw[:x]);self.assertEqual(output[end:],self.raw[end:]);self.assertEqual(sum(a!=b for a,b in zip(self.raw,output)),1)
  with Image.open(BytesIO(output)) as im:self.assertEqual(im.ico.getimage((w,h)).convert("RGBA").tobytes(),bytes(q))
 def test_wrong_size_visible_mask_and_alpha_rejected(self):
  entry=module.parse(self.raw,new["variant"])[0];variants=[]
  wrong=bytearray(self.raw);struct.pack_into("<I",wrong,entry[2]+20,15);variants.append(bytes(wrong))
  mask=bytearray(self.raw);mask[entry[4]+entry[0]*entry[1]*4]=128;variants.append(bytes(mask))
  transparent=bytearray(self.raw)
  for i in range(entry[0]*entry[1]):transparent[entry[4]+i*4+3]=0
  variants.append(bytes(transparent))
  for raw in variants:
   with self.assertRaises(GameAssetError):self.codec.decode(raw,new)
 def test_mutation_noop_and_exact_header_rules(self):
  rng=random.Random(12423)
  for i in range(300):
   raw=bytearray(self.raw);pos=rng.randrange(len(raw));raw[pos]^=1<<rng.randrange(8);raw=bytes(raw)
   try:doc=self.codec.decode(raw,new)
   except GameAssetError:continue
   self.assertEqual(self.codec.encode(doc,{},new),raw)
if __name__=="__main__":unittest.main()
