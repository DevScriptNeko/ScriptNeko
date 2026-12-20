# SPDX-License-Identifier: GPL-3.0-only
"""Exact Unity 2021 R8 red-channel texture views, scoped to Honjo's native layout."""
from dataclasses import replace
from struct import pack_into
from collections.abc import Mapping
from scriptneko.sdk import GameAssetError,ImageDocument,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.texture import Reader,string,describe,RawTextureCodec,VARIANT as RAW
from plugins.vn_unity_container.snapshot import same
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec
from plugins.vn_unity_container.coffee2_stream_package import Coffee2StreamPackage
from plugins.vn_unity_container.seabed_texture_archive import SeaBedTextureArchive
from plugins.vn_unity_container.offset_archive import OffsetArchive
from .honjo_archives import UNITY

VARIANT='honjo-unity2021-red-channel-r8-v1'

def fail(message):raise GameAssetError('variant',message)

def carrier(raw):
 if type(raw)is not bytes or not 16<=len(raw)<=128*1024**2:fail('Native R8 texture exceeds its byte budget')
 r=Reader(raw,0);string(r);r.take(4);r.boolean();r.boolean();r.align();r.take(16);position=r.pos
 if r.number('i')!=63:fail('Select the exact native R8 red-channel texture')
 out=bytearray(raw);pack_into('<i',out,position,1)
 return bytes(out),position

class HonjoR8Layout:
 @staticmethod
 def describe_texture(prefix,unity_version,size):
  if unity_version!=UNITY:fail('Select the exact Honjo Unity player')
  patched,_=carrier(prefix);layout=describe(patched,unity_version,size)
  return replace(layout,native_format=63,prefix=prefix[:len(layout.prefix)])

class HonjoR8Projection(HonjoR8Layout,SerializedTexturePackageCodec):pass
class HonjoR8Writer(HonjoR8Layout,Coffee2StreamPackage):unity_versions=(UNITY,)
class HonjoR8Leaf(SeaBedTextureArchive):
 variant='honjo-unity2021-native-r8-textures-v1'
 projection_type=HonjoR8Projection
 writer_type=HonjoR8Writer
class HonjoR8Archive(OffsetArchive):
 codec_id='vn_paranormasight_stream:honjo-r8-archive'
 variant='honjo-unity2021-offset-r8-v1'
 padding_alignment=4
 def __init__(self,cancellation=None):
  leaf=HonjoR8Leaf(cancellation);super().__init__(leaf,{'variant':leaf.variant},cancellation)

class HonjoR8Image:
 api_version=1;version='1.0.0';can_write=True;parallel_decode=True
 codec_id='vn_paranormasight_stream:honjo-r8-image'
 @staticmethod
 def validate_config(config):
  if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:fail('Select the exact Honjo native R8 view')
 def decode(self,raw,config):
  self.validate_config(config);patched,position=carrier(raw);codec=RawTextureCodec();inner=codec.decode(patched,{'variant':RAW,'unity_version':UNITY});frames=[]
  for frame in inner.frames:
   w,h,pixels=decode_png_rgba(frame.png);out=bytearray()
   for i in range(3,len(pixels),4):v=pixels[i];out.extend((v,v,v,255))
   frames.append(replace(frame,png=encode_rgba_png(w,h,bytes(out))))
  return ImageDocument(self.codec_id,raw,tuple(frames),(inner,position))
 def encode(self,document,replacements,config):
  self.validate_config(config)
  if type(document)is not ImageDocument or not isinstance(replacements,Mapping):fail('Expected the original R8 texture snapshot')
  baseline=self.decode(document.raw,config)
  if not same(document,baseline):fail('R8 texture snapshot changed')
  known={f.frame_id:f for f in baseline.frames};converted={}
  for key,png in replacements.items():
   if key not in known:fail('Unknown R8 mip view')
   w,h,pixels=decode_png_rgba(png);frame=known[key]
   if (w,h)!=(frame.width,frame.height):fail('Preserve native R8 view dimensions')
   out=bytearray()
   for i in range(0,len(pixels),4):
    red,green,blue,alpha=pixels[i:i+4]
    if red!=green or red!=blue or alpha!=255:fail('R8 views require opaque grayscale PNG values')
    out.extend((255,255,255,red))
   converted[key]=encode_rgba_png(w,h,bytes(out))
  inner,position=baseline.state;codec=RawTextureCodec();result=bytearray(codec.encode(inner,converted,{'variant':RAW,'unity_version':UNITY}));pack_into('<i',result,position,63);result=bytes(result)
  fresh=self.decode(result,config)
  for frame in fresh.frames:
   expected=replacements.get(frame.frame_id,known[frame.frame_id].png)
   if decode_png_rgba(frame.png)!=decode_png_rgba(expected):fail('Native R8 edit changed selected or unselected pixels')
  return result
