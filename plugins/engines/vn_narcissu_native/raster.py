# SPDX-License-Identifier: GPL-3.0-only
"""Edition-profile-scoped native magic-first raster; no game code is included."""
from collections.abc import Mapping
from scriptneko.sdk import (ImageDocument,ImageFrame,GameAssetError,RasterImageCodec,decode_png_rgba,encode_rgba_png)
ID='vn_narcissu_native:magic-first-lossless-raster'
VARIANT='narcissu2-native-memory-sniff-png-promotion-v1'

def fail(code,message):raise GameAssetError(code,message)
class MagicFirstRaster:
 api_version,version,codec_id,can_write,parallel_decode=1,'1.1.0',ID,True,True
 def validate_config(self,config):
  if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:fail('config','Select the exact Narcissu memory-loader raster variant')
 def decode(self,raw,config):
  self.validate_config(config)
  kind='png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'jpeg' if raw.startswith(b'\xff\xd8') else 'bmp' if raw.startswith(b'BM') else None
  if kind is None:fail('format','Expected native PNG, JPEG or BMP magic')
  doc=RasterImageCodec('owned:raster').decode(raw,{'format':kind})
  if len(doc.frames)!=1:fail('format','Only the witnessed single-frame native rasters are admitted')
  f=doc.frames[0];return ImageDocument(ID,raw,(ImageFrame(f.frame_id,f.png,f.width,f.height),))
 def encode(self,document,replacements,config):
  if type(document) is not ImageDocument or not isinstance(replacements,Mapping):fail('contract','Expected original native image and mapping')
  before=self.decode(document.raw,config)
  if before!=document or set(replacements)-{f.frame_id for f in before.frames}:fail('snapshot','Native raster identity changed')
  f=before.frames[0];wanted=replacements.get(f.frame_id,f.png);w,h,pixels=decode_png_rgba(wanted)
  if (w,h)!=(f.width,f.height):fail('geometry','Native raster dimensions must remain unchanged')
  if decode_png_rgba(f.png)==(w,h,pixels):return before.raw
  if before.raw.startswith(b'\x89PNG\r\n\x1a\n'):
   delegate=RasterImageCodec('owned:raster');native=delegate.decode(before.raw,{'format':'png'});result=delegate.encode(native,{native.frames[0].frame_id:wanted},{'format':'png'})
  else:
   result=encode_rgba_png(w,h,pixels)
  fresh=self.decode(result,config)
  if decode_png_rgba(fresh.frames[0].png)!=(w,h,pixels):fail('projection','PNG promotion changed requested pixels')
  return result
