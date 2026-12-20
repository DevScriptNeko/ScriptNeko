"""Bounded ICO containers with 32-bit alpha DIB frames and zero visible masks."""
from collections.abc import Mapping
import struct
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png

MAX_BYTES=4*1024*1024
MAX_FRAMES=16

def fail(code,message):
    raise GameAssetError(code,message)

def parse(raw, variant='ico-dib32-alpha-zero-mask-v1'):
    if type(raw) is not bytes or not 6<=len(raw)<=MAX_BYTES:
        fail('limit','ICO requires a bounded byte string')
    reserved,kind,count=struct.unpack_from('<HHH',raw)
    if reserved!=0 or kind!=1 or not 1<=count<=MAX_FRAMES or 6+count*16>len(raw):
        fail('image','Invalid ICO directory')
    entries=[];seen=set()
    for i in range(count):
        w,h,colors,zero,planes,bpp,size,offset=struct.unpack_from('<BBBBHHII',raw,6+i*16)
        w=w or 256;h=h or 256
        if colors or zero or planes not in (0,1) or bpp!=32 or (w,h) in seen:
            fail('image','Only distinct 32-bit ICO canvases are supported')
        seen.add((w,h)); mask_stride=((w+31)//32)*4
        expected=40+w*h*4+mask_stride*h
        if size!=expected or offset<6+count*16 or offset+size>len(raw):
            fail('image','Invalid ICO image bounds or DIB length')
        header=struct.unpack_from('<IiiHHIIiiII',raw,offset)
        if (header[0]!=40 or header[1]!=w or header[2]!=2*h or header[3]!=1 or header[4]!=32
                or header[5]!=0 or header[6] not in ((0,expected-40,w*h*4) if variant=='ico-dib32-alpha-zero-mask-xor-size-v2' else (0,expected-40)) or header[9]!=0 or header[10]!=0):
            fail('image','Only uncompressed bottom-up 32-bit DIB icons are supported')
        xor=offset+40;mask=xor+w*h*4
        whole,tail=divmod(w,8)
        for row in range(h):
            start=mask+row*mask_stride
            if any(raw[start:start+whole]) or (tail and raw[start+whole] & (0xff << (8-tail))):
                fail('image','Nonzero visible ICO AND mask bits are not yet supported')
        rgba=bytearray(w*h*4);has_alpha=False
        for y in range(h):
            for x in range(w):
                k=xor+((h-1-y)*w+x)*4
                b,g,r,a=raw[k:k+4];has_alpha|=bool(a)
                j=(y*w+x)*4;rgba[j:j+4]=bytes((r,g,b,a))
        if not has_alpha:
            fail('image','ICO without a usable alpha channel is unsupported')
        entries.append((w,h,offset,size,xor,bytes(rgba)))
    ordered=sorted((e[2],e[2]+e[3]) for e in entries)
    if any(a[1]>b[0] for a,b in zip(ordered,ordered[1:])):
        fail('image','ICO image regions overlap')
    return entries

class IcoDib32Codec:
    api_version=1
    codec_id='vn_renpy_container:ico-dib32'
    version='1.0.0'
    can_write=True
    parallel_decode=False

    def validate_config(self,config):
        try:
            if (not isinstance(config,Mapping) or len(config)!=1 or tuple(config)!=('variant',)
                    or type(config['variant']) is not str or config['variant'] not in ('ico-dib32-alpha-zero-mask-v1','ico-dib32-alpha-zero-mask-xor-size-v2')):
                fail('config','Explicit ICO DIB32 alpha variant required')
        except GameAssetError: raise
        except Exception: fail('config','Explicit ICO DIB32 alpha variant required')

    def decode(self,raw,config):
        self.validate_config(config)
        entries=parse(raw,config['variant'])
        frames=tuple(ImageFrame(f'{w}x{h}',encode_rgba_png(w,h,rgba),w,h) for w,h,_,_,_,rgba in entries)
        return ImageDocument(self.codec_id,raw,frames)

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id:
            fail('contract','ICO requires its own image document')
        original=document.raw
        fresh=self.decode(original,config)
        if fresh!=document:
            fail('snapshot','ICO image document was altered')
        try:
            if not isinstance(replacements,Mapping) or len(replacements)>len(fresh.frames):
                fail('image','ICO replacements require a bounded frame mapping')
            declared=len(replacements);captured={}
            for ordinal,(key,value) in enumerate(replacements.items()):
                if ordinal>=len(fresh.frames) or type(key) is not str or type(value) is not bytes or key in captured:
                    fail('image','ICO replacements changed while being captured')
                captured[key]=value
            if len(captured)!=declared or len(replacements)!=declared:
                fail('image','ICO replacements changed while being captured')
        except GameAssetError: raise
        except Exception: fail('image','ICO replacements could not be captured')
        known={frame.frame_id:frame for frame in fresh.frames}
        if any(key not in known for key in captured):
            fail('unknown_key','Unknown ICO frame')
        entries=parse(original,config['variant']);out=bytearray(original);expected={}
        for (w,h,_,_,xor,rgba),frame in zip(entries,fresh.frames,strict=True):
            if frame.frame_id not in captured: continue
            value=captured[frame.frame_id]
            if (not 24<=len(value)<=1024*1024 or value[:8]!=b'\x89PNG\r\n\x1a\n'
                    or value[12:16]!=b'IHDR' or struct.unpack_from('>II',value,16)!=(w,h)):
                fail('image','ICO replacement must be a bounded PNG of the same dimensions')
            width,height,pixels=decode_png_rgba(value)
            if (width,height)!=(w,h): fail('image','ICO canvas dimensions must not change')
            if not any(pixels[3::4]): fail('nonrepresentable','ICO needs at least one nonzero alpha sample')
            expected[frame.frame_id]=pixels
            if pixels==rgba: continue
            for y in range(h):
                for x in range(w):
                    j=(y*w+x)*4;r,g,b,a=pixels[j:j+4]
                    k=xor+((h-1-y)*w+x)*4;out[k:k+4]=bytes((b,g,r,a))
        result=bytes(out);verified=self.decode(result,config)
        for old,new in zip(fresh.frames,verified.frames,strict=True):
            pixels=decode_png_rgba(new.png)[2]
            if pixels!=expected.get(old.frame_id,decode_png_rgba(old.png)[2]):
                fail('nonrepresentable','ICO decoded pixels changed unexpectedly')
        if document!=fresh or document.raw!=original:
            fail('snapshot','ICO image document changed during export')
        return result
