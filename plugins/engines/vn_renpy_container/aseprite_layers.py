"""Research-only bounded single-frame Aseprite RGBA layer candidate.

Original implementation based on Aseprite public file specification;
GPL-3.0-only. No game resources or third-party implementation included.
"""
from collections.abc import Mapping
import struct,zlib
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png
MAX_FILE=64*1024*1024
MAX_PIXELS=16000000
MAX_TOTAL_PIXELS=32*1024*1024
ALLOWED={0x0004,0x2004,0x2005,0x2007,0x2019}
def fail(code,message):raise GameAssetError(code,message)
def parse(raw):
 if type(raw) is not bytes or not 144<=len(raw)<=MAX_FILE:fail('limit','Aseprite file size is invalid')
 size,magic,frames,width,height,depth=struct.unpack_from('<IHHHHH',raw)
 if size!=len(raw) or magic!=0xA5E0 or frames!=1 or depth!=32 or not width or not height or width>8192 or height>8192 or width*height>MAX_PIXELS or struct.unpack_from('<I',raw,14)[0] not in (0,1):fail('image','Only one bounded RGBA Aseprite frame is supported')
 frame_size,marker,old,duration,reserved,new=struct.unpack_from('<IHHHHI',raw,128)
 count=new or old
 if frame_size!=len(raw)-128 or marker!=0xF1FA or reserved!=0 or not 1<=count<=1024:fail('image','Invalid Aseprite frame')
 pos=144;layers=[];cels=[];chunks=[];total_pixels=0
 for _ in range(count):
  if pos+6>len(raw):fail('image','Truncated Aseprite chunk')
  size,kind=struct.unpack_from('<IH',raw,pos)
  if kind not in ALLOWED or size<6 or pos+size>len(raw):fail('image','Unknown or invalid Aseprite chunk')
  end=pos+size
  if kind==0x2004:
   if size<24 or len(layers)>=16:fail('image','Invalid layer')
   flags,layertype,level,layerw,layerh,blend=struct.unpack_from('<HHHHHH',raw,pos+6)
   if layertype!=0 or level!=0 or blend!=0:fail('image','Only ungrouped normal RGBA layers supported')
   namebytes=struct.unpack_from('<H',raw,pos+22)[0]
   if pos+24+namebytes!=end:fail('image','Invalid layer name or unsupported layer metadata')
   try:raw[pos+24:end].decode('utf8')
   except UnicodeDecodeError:fail('image','Invalid layer name encoding')
   layers.append(flags)
  if kind==0x2005:
   if size<26:fail('image','Invalid cel')
   layer,x,y,opacity,celtype,z=struct.unpack_from('<HhhBHh',raw,pos+6)
   w,h=struct.unpack_from('<HH',raw,pos+22)
   if celtype!=2 or z!=0 or not w or not h or w>8192 or h>8192 or x<0 or y<0 or x+w>width or y+h>height or w*h>MAX_PIXELS:fail('image','Unsupported cel geometry or type')
   total_pixels+=w*h
   if total_pixels>MAX_TOTAL_PIXELS:fail('limit','Aseprite cel budget exceeded')
   try:
    dec=zlib.decompressobj();pixels=dec.decompress(raw[pos+26:end],w*h*4+1)
    if len(pixels)!=w*h*4 or not dec.eof or dec.unused_data or dec.unconsumed_tail:fail('image','Invalid compressed cel length')
   except zlib.error:fail('image','Invalid compressed cel')
   cels.append((layer,x,y,w,h,pos,end,pixels))
  chunks.append((kind,pos,end));pos=end
 if pos!=len(raw) or not layers or len(cels)!=len(layers) or sorted(c[0] for c in cels)!=list(range(len(layers))):fail('image','Every layer must have exactly one cel')
 return layers,cels,chunks
class AsepriteLayersCodec:
 api_version=1;codec_id='vn_renpy_container:aseprite-layers';version='1.0.0';can_write=True;parallel_decode=False
 def validate_config(self,config):
  if not isinstance(config,Mapping) or len(config)!=1 or tuple(config)!=('variant',) or type(config['variant']) is not str or config['variant']!='aseprite-rgba-one-frame-normal-layers-v1':fail('config','Explicit Aseprite layer variant required')
 def decode(self,raw,config):
  self.validate_config(config);layers,cels,chunks=parse(raw)
  frames=tuple(ImageFrame(f'layer-{layer:02d}',encode_rgba_png(w,h,pixels),w,h) for layer,x,y,w,h,start,end,pixels in sorted(cels))
  return ImageDocument(self.codec_id,raw,frames)
 def encode(self,document,replacements,config):
  self.validate_config(config)
  if type(document) is not ImageDocument or document.codec_id!=self.codec_id:fail('contract','Invalid Aseprite image document')
  fresh=self.decode(document.raw,config)
  if fresh!=document:fail('snapshot','Aseprite image document altered')
  if not isinstance(replacements,Mapping) or len(replacements)>len(fresh.frames):fail('image','Invalid replacement mapping')
  declared=len(replacements);captured={}
  for ordinal,(key,value) in enumerate(replacements.items()):
   if ordinal>=len(fresh.frames) or type(key) is not str or type(value) is not bytes or key in captured:fail('image','Invalid replacement')
   captured[key]=value
  if len(captured)!=declared or len(replacements)!=declared:fail('image','Replacement mapping changed')
  known={f.frame_id:f for f in fresh.frames}
  if any(k not in known for k in captured):fail('unknown_key','Unknown layer')
  layers,cels,chunks=parse(document.raw);edits={};expected={}
  for layer,x,y,w,h,start,end,pixels in cels:
   key=f'layer-{layer:02d}'
   if key not in captured:continue
   png=captured[key]
   if not 24<=len(png)<=MAX_FILE or png[:8]!=b'\x89PNG\r\n\x1a\n' or png[12:16]!=b'IHDR' or struct.unpack_from('>II',png,16)!=(w,h):fail('image','Layer dimensions must remain unchanged')
   pw,ph,changed=decode_png_rgba(png)
   if (pw,ph)!=(w,h):fail('image','Layer dimensions must remain unchanged')
   expected[key]=changed
   if changed!=pixels:
    data=zlib.compress(changed);prefix=bytearray(document.raw[start:start+26]);struct.pack_into('<I',prefix,0,26+len(data));edits[start]=bytes(prefix)+data
  if not edits:return document.raw
  data=bytearray(document.raw[:144])
  for kind,start,end in chunks:data.extend(edits.get(start,document.raw[start:end]))
  if len(data)>MAX_FILE:fail('limit','Output exceeds file budget')
  struct.pack_into('<I',data,0,len(data));struct.pack_into('<I',data,128,len(data)-128)
  result=bytes(data);verified=self.decode(result,config)
  for frame in verified.frames:
   if frame.frame_id in expected and decode_png_rgba(frame.png)[2]!=expected[frame.frame_id]:fail('image','Reparse mismatch')
  return result
