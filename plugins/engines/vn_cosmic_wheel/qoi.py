# SPDX-License-Identifier: GPL-3.0-only
"""GameMaker-specific 2zoq with an 12-byte envelope, BZip2 and fioq image packets."""
import bz2
from collections.abc import Mapping
from hashlib import sha256
import struct
from scriptneko.sdk import GameAssetError, ImageFrame, ImageDocument, encode_rgba_png, decode_png_rgba

QCFG={'variant':'cosmic-2zoq12-bzip2-fioq-tiles-v1'}
TILE=2048
LIMIT=96*1024**2

def require(test,reason):
    if not test:raise GameAssetError('cosmic_qoi',reason)

def inflate(data,out,lut):
    # RGBA bytes, signed channel differences modulo 256.
    at=0
    p=12
    red=green=blue=0
    alpha=255
    while p<len(data):
        code=int(data[p]);p+=1
        repeat=1
        if code<64:
            i=code*4
            red=int(lut[i]);green=int(lut[i+1]);blue=int(lut[i+2]);alpha=int(lut[i+3])
        elif code<96:
            repeat=code-63
        elif code<128:
            repeat=33+(code-96)*256+int(data[p]);p+=1
        elif code<192:
            red=(red+(((code>>4)&3)^2)-2)&255
            green=(green+(((code>>2)&3)^2)-2)&255
            blue=(blue+((code&3)^2)-2)&255
        elif code<224:
            nxt=int(data[p]);p+=1
            red=(red+((code&31)^16)-16)&255
            green=(green+((nxt>>4)^8)-8)&255
            blue=(blue+((nxt&15)^8)-8)&255
        elif code<240:
            bits=(code-224)*65536+int(data[p])*256+int(data[p+1]);p+=2
            red=(red+((bits>>15)^16)-16)&255
            green=(green+(((bits>>10)&31)^16)-16)&255
            blue=(blue+(((bits>>5)&31)^16)-16)&255
            alpha=(alpha+((bits&31)^16)-16)&255
        else:
            if code&8:red=int(data[p]);p+=1
            if code&4:green=int(data[p]);p+=1
            if code&2:blue=int(data[p]);p+=1
            if code&1:alpha=int(data[p]);p+=1
        key=4*((red^green^blue^alpha)&63)
        lut[key]=red;lut[key+1]=green;lut[key+2]=blue;lut[key+3]=alpha
        if at+4*repeat>len(out):return -1
        for _ in range(repeat):
            out[at]=red;out[at+1]=green;out[at+2]=blue;out[at+3]=alpha;at+=4
    return at

def emit(pixels,dest):
    # Explicit RGBA and bounded repeat runs. Never quantize or drop hidden RGB.
    end=len(pixels)
    at=0
    used=0
    while at<end:
        dest[used]=255
        for j in range(4):dest[used+1+j]=pixels[at+j]
        used+=5
        here=at
        at+=4
        while at<end:
            if (pixels[at]!=pixels[here] or pixels[at+1]!=pixels[here+1] or
                pixels[at+2]!=pixels[here+2] or pixels[at+3]!=pixels[here+3]):break
            at+=4
        left=(at-here)//4-1
        while left:
            n=min(left,8224)
            if n<=32:
                dest[used]=63+n;used+=1
            else:
                dest[used]=96+((n-33)>>8)
                dest[used+1]=(n-33)&255;used+=2
            left-=n
    return used

# Optional accelerator for our bounded loops over untrusted image data.
# No game code or external native plugin is loaded.
try:
    from numba import njit
except ImportError:
    decode_loop,encode_loop=inflate,emit
else:
    decode_loop=njit(nogil=True,boundscheck=True,cache=False)(inflate)
    encode_loop=njit(nogil=True,boundscheck=True,cache=False)(emit)

def header(raw):
    require(type(raw) is bytes and 16<=len(raw)<=LIMIT and raw[:4]==b'2zoq' and raw[12:16]==b'BZh9','Wrong 2zoq header')
    w,h=struct.unpack_from('<HH',raw,4)
    require(0<w<=2048 and 0<h<=2048,'2zoq canvas exceeds supported bounds')
    return w,h

def native(raw):
    w,h=header(raw)
    stream=bz2.BZ2Decompressor()
    try:
        data=stream.decompress(raw[12:],max_length=w*h*5+13)
    except (OSError,ValueError) as e:
        raise GameAssetError('compression','Invalid BZip2 image') from e
    require(struct.unpack_from('<I',raw,8)[0]==len(data) and stream.eof and not stream.unused_data and 12<len(data)<=12+5*w*h,'Wrong 2zoq payload size')
    require(struct.unpack_from('<4sHHI',data)==(b'fioq',w,h,len(data)-12),'Bad inner fioq header')
    rgba=bytearray(w*h*4)
    try:decoded=decode_loop(data,rgba,bytearray(256))
    except IndexError as e:raise GameAssetError('packets','Truncated pixel packet') from e
    require(decoded==len(rgba),'Pixels do not fill the canvas exactly')
    return w,h,rgba

def write(w,h,pixels):
    require(len(pixels)==4*w*h and 0<w<=2048 and 0<h<=2048,'Invalid output canvas')
    body=bytearray(w*h*5)
    n=encode_loop(pixels,body)
    head=struct.pack('<4sHHI',b'fioq',w,h,n)
    out=struct.pack('<4sHHI',b'2zoq',w,h,n+12)+bz2.compress(head+body[:n],compresslevel=9)
    require(native(out)[2]==pixels,'Native pixels changed during 2zoq encoding')
    return out

def layout(w,h):
    for y in range(0,h,TILE):
        for x in range(0,w,TILE):
            yield f'tile-{x}-{y}',x,y,min(w-x,TILE),min(h-y,TILE)

def tile(pixels,w,x,y,tw,th):
    return b''.join(pixels[4*(j*w+x):4*(j*w+x+tw)] for j in range(y,y+th))

class Atlas:
    codec_id='vn_cosmic_wheel:atlas'
    api_version=1
    version='1.0.0'
    can_write=True
    parallel_decode=False
    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==QCFG,'Choose the 12-byte 2zoq variant')
    def decode(self,raw,config):
        self.validate_config(config)
        w,h,pix=native(raw)
        frames=tuple(ImageFrame(k,encode_rgba_png(tw,th,tile(pix,w,x,y,tw,th)),tw,th)
                     for k,x,y,tw,th in layout(w,h))
        state=(sha256(raw).digest(),tuple(sha256(f.png).digest() for f in frames))
        return ImageDocument(self.codec_id,raw,frames,state=state)
    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id==self.codec_id and document.api_version==1 and
                isinstance(replacements,Mapping) and type(document.frames) is tuple,'Wrong atlas snapshot')
        w,h=header(document.raw)
        shapes=list(layout(w,h))
        require(len(shapes)==len(document.frames) and set(replacements)<={s[0] for s in shapes},'Unknown tile')
        for frame,(key,x,y,tw,th) in zip(document.frames,shapes):
            require(type(frame) is ImageFrame and type(frame.png) is bytes and frame.state is None
                    and (frame.frame_id,frame.width,frame.height)==(key,tw,th),'Invalid tile snapshot')
        expected=(sha256(document.raw).digest(),tuple(sha256(f.png).digest() for f in document.frames))
        require(document.state==expected,'Source atlas or tile changed')
        if all(replacements.get(f.frame_id,f.png)==f.png for f in document.frames):return document.raw
        w,h,pix=native(document.raw)
        changed=False
        for frame,(key,x,y,tw,th) in zip(document.frames,shapes):
            before=tile(pix,w,x,y,tw,th)
            require(decode_png_rgba(frame.png)==(tw,th,before),'Source tile changed')
            if key not in replacements:continue
            require(type(replacements[key]) is bytes,'Expected PNG bytes')
            rw,rh,after=decode_png_rgba(replacements[key])
            require((rw,rh)==(tw,th),'Retain native tile dimensions')
            if before!=after:
                changed=True
                for j in range(th):
                    start=4*((j+y)*w+x)
                    pix[start:start+4*tw]=after[j*4*tw:(j+1)*4*tw]
        return write(w,h,pix) if changed else document.raw
