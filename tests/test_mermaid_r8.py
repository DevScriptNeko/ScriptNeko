# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack
from dataclasses import replace
from unittest import TestCase
from scriptneko.sdk import GameAssetError,encode_rgba_png,decode_png_rgba
from plugins.vn_unity_container.mermaid_r8 import MermaidR8Image,VARIANT
from plugins.vn_unity_container.texture import RawTextureCodec,VARIANT as RAW

def owned():
 name=b'Owned red texture';out=pack('<i',len(name))+name;out+=bytes(-len(out)%4);out+=b'\0';out+=bytes(-len(out)%4)
 out+=pack('<6i',2,2,4,0,63,1)+bytes(3);out+=bytes(-len(out)%4);out+=bytes(4)+b'\0';out+=bytes(-len(out)%4)
 return out+pack('<3i',0,1,2)+bytes(32)+pack('<ii',0,4)+bytes((10,20,30,40))
class MermaidR8Tests(TestCase):
 def test_red_channel_maps_to_opaque_grayscale_and_roundtrips_exactly(self):
  raw=owned();codec=MermaidR8Image();cfg=dict(variant=VARIANT);doc=codec.decode(raw,cfg);frame=doc.frames[0];w,h,pixels=decode_png_rgba(frame.png)
  self.assertEqual((w,h),(2,2));self.assertEqual(pixels[:8],bytes((30,30,30,255,40,40,40,255)))
  self.assertEqual(codec.encode(doc,{},cfg),raw)
  target=bytes((77,77,77,255))+pixels[4:];new=codec.encode(doc,{frame.frame_id:encode_rgba_png(w,h,target)},cfg)
  self.assertEqual(new[:-4],raw[:-4]);self.assertEqual(new[-4:],bytes((10,20,77,40)))
  self.assertEqual(decode_png_rgba(codec.decode(new,cfg).frames[0].png)[2],target)
 def test_colored_or_transparent_inputs_and_forged_snapshot_are_rejected(self):
  codec=MermaidR8Image();cfg=dict(variant=VARIANT);doc=codec.decode(owned(),cfg);frame=doc.frames[0]
  for pixel in ((20,30,20,255),(20,20,20,100)):
   with self.assertRaises(GameAssetError):codec.encode(doc,{frame.frame_id:encode_rgba_png(2,2,bytes(pixel)*4)},cfg)
  with self.assertRaises(GameAssetError):codec.encode(replace(doc,frames=()),{},cfg)
  with self.assertRaises(GameAssetError):RawTextureCodec().decode(owned(),dict(variant=RAW,unity_version='6000.0.46f1'))
