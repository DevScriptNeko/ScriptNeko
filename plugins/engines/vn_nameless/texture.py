# SPDX-License-Identifier: GPL-3.0-only
"""Unity v9 inline textures. Keep untouched bytes. Promote revised surfaces to ARGB32."""
import struct
from hashlib import sha256
from collections.abc import Mapping
from scriptneko.sdk import (ImageDocument,ImageFrame,GameAssetError,encode_rgba_png,
                            decode_png_rgba,decode_bc1_rgba,decode_bc3_rgba)
CFG={'variant':'nameless-v9-texture'}
CAP=24*1024**2

def require(ok,why):
    if not ok:raise GameAssetError('nameless',why)

def levels(w,h,mips):
    yield w,h
    while mips and (w>1 or h>1):
        w,h=max(w//2,1),max(h//2,1)
        yield w,h

def dimension(w,h,f):
    if f in (3,5):return w*h*(3 if f==3 else 4)
    return ((w+3)//4)*((h+3)//4)*(8 if f==10 else 16)

def header(raw):
    require(type(raw)is bytes and 60<=len(raw)<=CAP,'Invalid texture size')
    at=(struct.unpack_from('<I',raw)[0]+7)&~3
    require(at<=128 and at+56<=len(raw),'Invalid texture name length')
    w,h,n,f,flags,*rest=struct.unpack_from('<14I',raw,at)
    mips=flags&255
    require(f in (3,5,10,12) and mips<=1 and 0<w<=4096 and 0<h<=4096 and w*h<=4*1024**2,
            'Invalid Unity texture parameters')
    expect=sum(dimension(a,b,f) for a,b in levels(w,h,mips))
    require(n==expect==rest[-1] and at+56+((n+3)&~3)==len(raw),'Unexpected texture length')
    return w,h,f,mips,at

def flip(p,w,h):
    stride=w*4
    return b''.join(p[y*stride:(y+1)*stride] for y in range(h-1,-1,-1))

def pixels(raw):
    w,h,f,mips,at=header(raw)
    p=raw[at+56:at+56+dimension(w,h,f)]
    if f in (10,12):
        out=(decode_bc1_rgba if f==10 else decode_bc3_rgba)(p,w,h)
    else:
        out=bytearray(b'\xff')*(4*w*h)
        if f==3:
            for i in range(3):out[i::4]=p[i::3]
        else:
            for i in range(4):out[i::4]=p[(i+1)%4::4]
    return w,h,flip(out,w,h)

def smaller(p,w,h):
    w2,h2=max(1,w//2),max(1,h//2)
    result=bytearray(4*w2*h2)
    for y in range(h2):
        for x in range(w2):
            a=4*(2*y*w+2*x)
            b=a+(4 if w>1 else 0)
            c=a+(w*4 if h>1 else 0)
            d=c+b-a
            for i in range(4):
                result[4*(y*w2+x)+i]=(p[a+i]+p[b+i]+p[c+i]+p[d+i]+2)//4
    return result,w2,h2

def update(raw,rgba):
    w,h,f,mips,at=header(raw)
    data=bytearray()
    p=flip(rgba,w,h)
    while True:
        surface=bytearray(len(p))
        for i in range(4):surface[(i+1)%4::4]=p[i::4]
        data.extend(surface)
        if not mips or (w==1 and h==1):break
        p,w,h=smaller(p,w,h)
    result=bytearray(raw[:at+56])
    struct.pack_into('<II',result,at+8,len(data),5)
    struct.pack_into('<I',result,at+52,len(data))
    return bytes(result+data)

def shape(raw):
    w,h,f,mips,at=header(raw)
    return raw[:at+8],raw[at+16:at+52]

class Texture:
    api_version=1
    version='1.0.0'
    codec_id='vn_nameless:texture'
    can_write=True
    parallel_decode=False
    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==CFG,'Select Unity v9 inline art')
    def decode(self,raw,config):
        self.validate_config(config)
        w,h,p=pixels(raw)
        png=encode_rgba_png(w,h,p)
        return ImageDocument(self.codec_id,raw,(ImageFrame('texture',png,w,h),),
                             state=(sha256(raw).digest(),sha256(png).digest()))
    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document)is ImageDocument and document.codec_id==self.codec_id and document.api_version==1
                and type(document.frames)is tuple and len(document.frames)==1 and isinstance(replacements,Mapping)
                and set(replacements)<={'texture'},'Unexpected image document')
        frame=document.frames[0];raw=document.raw
        w,h,*_=header(raw)
        require(type(frame)is ImageFrame and type(frame.png)is bytes and frame.state is None
                and (frame.frame_id,frame.width,frame.height)==('texture',w,h) and
                document.state==(sha256(raw).digest(),sha256(frame.png).digest()),'Image metadata changed')
        png=replacements.get('texture',frame.png)
        require(type(png)is bytes,'Expected PNG bytes')
        if frame.png==png:return raw
        before=pixels(raw)
        require(decode_png_rgba(frame.png)==before,'Original PNG changed')
        rw,rh,p=decode_png_rgba(png)
        require((rw,rh)==(w,h),'Keep the original texture size')
        return raw if before[2]==p else update(raw,p)
