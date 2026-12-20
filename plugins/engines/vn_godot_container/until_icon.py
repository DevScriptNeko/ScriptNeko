# SPDX-License-Identifier: GPL-3.0-only
"""Until Then Windows PCK native window icon, six mixed opaque representations."""
from collections.abc import Mapping
from struct import Struct, unpack_from, pack
from zlib import crc32
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png

CONFIG={'variant':'until-then-win-ico-png-dib32-six-v1'}
SIZES=(256,128,64,48,32,16)
DIRECTORY=Struct('<BBBBHHII')
HEADER=Struct('<IiiHHIIiiII')
MAGIC=b'\0\0\1\0\6\0'
PNG=b'\x89PNG\r\n\x1a\n'
BASE=len(MAGIC)+len(SIZES)*DIRECTORY.size
MAX_BYTES=1024**2

def require(test,reason):
    if not test:raise GameAssetError('image',reason)

def samples(data,width):
    require(type(data) is bytes and 33<=len(data)<=MAX_BYTES and data.startswith(PNG)
            and unpack_from('>II',data,16)==(width,width),'Expected a same-size bounded PNG')
    w,h,rgba=decode_png_rgba(data)
    require(w==h==width and rgba[3::4]==b'\xff'*(w*h),'This exact opaque ICO requires unchanged alpha')
    return rgba

def payload(png,*,stock):
    require(png.startswith(PNG) and png[24:29]==b'\x08\x06\0\0\0','Unsupported ICO PNG format')
    pos=8; tags=[]; data=[]
    while pos<len(png):
        require(pos+12<=len(png) and len(tags)<128,'Invalid ICO PNG chunk count')
        n,kind=unpack_from('>I4s',png,pos)
        end=pos+n+12
        require(end<=len(png) and crc32(png[pos+4:end-4])==unpack_from('>I',png,end-4)[0],
                'Invalid ICO PNG framing')
        tags.append(kind)
        if kind==b'IDAT':data.append(png[pos+8:end-4])
        pos=end
    require(tags==[b'IHDR']+[b'IDAT']*len(data)+[b'IEND'] and data
            and (not stock or len(data)==2),'Unqualified ICO PNG metadata')
    return b''.join(data)

def chunk(data):
    block=b'IDAT'+data
    return pack('>I',len(data))+block+pack('>I',crc32(block))

def changed_png(raw,rgba):
    # Preserve the source RGBA8 IHDR, two payload slots and exact IEND.
    compressed=payload(encode_rgba_png(256,256,rgba),stock=False)
    split=min(32768,len(compressed)-1)
    return raw[:33]+chunk(compressed[:split])+chunk(compressed[split:])+raw[-12:]

def dib(width):
    return HEADER.pack(40,width,width*2,1,32,0,width*width*4,0,0,0,0)

def swap(data,width):
    # RGBA top-down <-> BGRA bottom-up, same transform in both directions.
    step=4*width
    out=bytearray(len(data))
    for y in range(width):
        source=y*step;target=len(data)-source-step
        for dst,src in enumerate((2,1,0,3)):
            out[target+dst:target+step:4]=data[source+src:source+step:4]
    return bytes(out)

def parse(raw):
    require(type(raw) is bytes and BASE<=len(raw)<=MAX_BYTES and raw.startswith(MAGIC),'Expected six ICO frames')
    cursor=BASE
    result=[]
    for i,w in enumerate(SIZES):
        row=DIRECTORY.unpack_from(raw,6+i*16)
        n,start=row[-2:]
        require(row[:6]==(w%256,w%256,0,0,1,32) and start==cursor and 40<n<=len(raw)-start,
                'Invalid mixed icon geometry or offset')
        block=raw[start:start+n]
        if i==0:
            payload(block,stock=True)
            rgba=samples(block,w)
        else:
            end=40+w*w*4
            require(block[:40]==dib(w) and block[end:]==bytes(((w+31)//32)*4*w)
                    and block[43:end:4]==b'\xff'*(w*w),'Unexpected DIB metadata, alpha or mask')
            rgba=swap(block[40:end],w)
        result.append((block,rgba))
        cursor+=n
    require(cursor==len(raw),'Trailing ICO data')
    return result

class UntilThenWindowsIcon:
    api_version=1
    codec_id='vn_godot_container:until-then-win-ico-six'
    version='1.0.0'
    can_write=True
    parallel_decode=False

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Select the Until Then native six-frame icon')

    def decode(self,raw,config):
        self.validate_config(config)
        return ImageDocument(self.codec_id,raw,tuple(
            ImageFrame(f'{w}x{w}',encode_rgba_png(w,w,rgba),w,w)
            for w,(_,rgba) in zip(SIZES,parse(raw),strict=True)))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document) is ImageDocument and isinstance(replacements,Mapping),'Expected an ICO snapshot and replacements')
        raw=document.raw
        snapshot=self.decode(raw,config)
        require(document==snapshot,'ICO snapshot changed')
        edits={}
        for name,value in replacements.items():
            require(type(name) is str and name not in edits and name in {f.frame_id for f in snapshot.frames},
                    'Duplicate or unknown ICO representation')
            edits[name]=value
        require(document==snapshot,'ICO snapshot changed during replacement collection')
        if not edits:return raw
        header=bytearray(raw[:BASE])
        output=bytearray()
        expected=[]
        for i,((block,pixels),frame) in enumerate(zip(parse(raw),snapshot.frames,strict=True)):
            w=frame.width
            changed=samples(edits[frame.frame_id],w) if frame.frame_id in edits else pixels
            expected.append(changed)
            if changed!=pixels:
                if i==0:block=changed_png(block,changed)
                else:block=block[:40]+swap(changed,w)+block[40+w*w*4:]
            offset=6+16*i+8
            header[offset:offset+8]=pack('<II',len(block),BASE+len(output))
            output.extend(block)
        candidate=bytes(header+output)
        require([rgba for _,rgba in parse(candidate)]==expected,'ICO native pixel readback failed')
        return candidate

