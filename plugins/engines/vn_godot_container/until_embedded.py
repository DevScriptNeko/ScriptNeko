# SPDX-License-Identifier: GPL-3.0-only
"""Narrow exact embedded Image families. In-text mip levels are independent."""
from collections.abc import Mapping
from hashlib import sha256
import struct
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png
from .ctex import next_color_mip
from .until_embedded_scope import TABLE

ID='vn_godot_container:until-then-embedded-rgba'
VARIANT='until-then-embedded-rgba8-v1'
DECIMAL=tuple(str(n).encode('ascii') for n in range(256))

def require(good):
    if not good:raise GameAssetError('image','Expected the verified Until Then embedded RGBA8 layout')

def zstandard():
    try:from compression import zstd
    except ImportError as exc:
        raise GameAssetError('image','Use the ScriptNeko Python 3.14 runtime for compressed resources') from exc
    return zstd

def unpack(raw,kind,limit):
    require(type(raw) is bytes and 0<len(raw)<=96*1024**2)
    if kind=='text':
        require(raw.startswith(b'[gd_scene ') and len(raw)<=limit)
        return raw,[]
    if kind=='raw':
        require(raw.startswith(b'RSRC') and len(raw)==limit+4)
        return raw[4:],[]
    require(kind=='blocks' and len(raw)>24 and raw[:4]==raw[-4:]==b'RSCC')
    mode,width,size=struct.unpack_from('<III',raw,4)
    require(mode==2 and width==4096 and size==limit and 0<size<=80*1024**2)
    count=1+size//width
    p=16+4*count
    require(p<len(raw))
    sizes=struct.unpack_from('<%dI'%count,raw,16)
    require(p+sum(sizes)+4==len(raw))
    zstd=zstandard()
    chunks=[]
    data=bytearray()
    for n in sizes:
        require(0<n<=8192)
        block=raw[p:p+n]
        try:
            dec=zstd.ZstdDecompressor(options={zstd.DecompressionParameter.window_log_max:20})
            payload=dec.decompress(block,4097)
        except zstd.ZstdError as e:
            raise GameAssetError('image','Invalid compressed image resource') from e
        require(dec.eof and not dec.unused_data and len(payload)==min(4096,size-len(data)))
        chunks.append(block)
        data.extend(payload)
        p+=n
    require(len(data)==size)
    return data,chunks

def pack(raw,data,changed,chunks):
    if data==changed:return raw
    if not chunks:return (b'RSRC' if raw.startswith(b'RSRC') else b'')+bytes(changed)
    require(len(data)==len(changed))
    zstd=zstandard()
    out=[]
    for i,chunk in enumerate(chunks):
        p=i*4096
        block=changed[p:p+4096]
        out.append(chunk if block==data[p:p+4096] else zstd.compress(bytes(block)))
    return raw[:16]+struct.pack('<%dI'%len(out),*(len(x) for x in out))+b''.join(out)+raw[-4:]

def levels(w,h,mip):
    while True:
        yield w,h
        if not mip or max(w,h)==1:break
        w,h=max(1,w//2),max(1,h//2)

def decimal(pixels):
    return b', '.join(DECIMAL[q] for q in pixels)

def parse(raw,config):
    kind,limit,signature,records=TABLE[config['layout']]
    data,chunks=unpack(raw,kind,limit)
    cursor=0
    digest=sha256()
    parts=[]
    for ix,(distance,w,h,mip) in enumerate(records):
        p=cursor+distance
        geometry=tuple(levels(w,h,mip))
        n=sum(a*b*4 for a,b in geometry)
        require(cursor<p<len(data))
        digest.update(data[cursor:p])
        if kind=='text':
            q=data.find(b')',p,p+5*n+1)
            require(p<q and data[p-16:p]==b'PackedByteArray(')
            numbers=data[p:q].split(b', ')
            require(len(numbers)==n and all(0<len(v)<=3 and v.isdigit() for v in numbers))
            try:pixels=bytes(map(int,numbers))
            except ValueError as exc:raise GameAssetError('image','Invalid decimal RGBA bytes') from exc
            require(decimal(pixels)==data[p:q])
        else:
            q=p+n
            require(q<=len(data))
            pixels=bytes(data[p:q])
        members=[]
        pos=0
        previous=None
        for lev,(a,b) in enumerate(geometry):
            rgba=pixels[pos:pos+4*a*b]
            pos+=len(rgba)
            if previous is not None and kind!='text':
                require(next_color_mip(*previous)==(a,b,rgba))
            else:
                members.append((f'layer-{ix+1:03}-mip-{lev:02}',a,b,rgba))
            previous=(a,b,rgba)
        parts.append((p,q,members,geometry))
        cursor=q
    digest.update(data[cursor:])
    require(digest.hexdigest()==signature)
    return data,chunks,parts

def frames(parts):
    return tuple(ImageFrame(key,encode_rgba_png(w,h,p),w,h)
                 for _,_,series,_ in parts for key,w,h,p in series)

class EmbeddedRGBA:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True
    parallel_decode=False
    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','layout'} or config['variant']!=VARIANT
            or type(config['layout'])is not str or config['layout']not in TABLE):
            raise GameAssetError('config','Choose a reviewed Until Then image resource')
    def decode(self,raw,config):
        self.validate_config(config)
        return ImageDocument(ID,raw,frames(parse(raw,config)[2]))
    def encode(self,document,replacements,config):
        self.validate_config(config)
        require(type(document) is ImageDocument and isinstance(replacements,Mapping))
        raw=document.raw
        data,chunks,parts=parse(raw,config)
        snapshot=ImageDocument(ID,raw,frames(parts))
        require(snapshot==document)
        valid={frame.frame_id for frame in document.frames}
        edits={}
        for k,v in replacements.items():
            require(type(k)is str and k in valid and k not in edits and type(v)is bytes and 33<=len(v)<=32*1024**2)
            edits[k]=v
        require(snapshot==document)
        if not edits:return raw
        changed=bytearray()
        expected={}
        pos=0
        text=TABLE[config['layout']][0]=='text'
        for p,q,series,geometry in parts:
            changed.extend(data[pos:p])
            buf=bytearray()
            for k,w,h,body in series:
                if k in edits:
                    require(struct.unpack_from('>II',edits[k],16)==(w,h))
                    a,b,body=decode_png_rgba(edits[k])
                    require((a,b)==(w,h))
                expected[k]=sha256(body).digest()
                buf.extend(body)
            if not text:
                for size in geometry[1:]:
                    w,h,body=next_color_mip(w,h,body)
                    require((w,h)==size)
                    buf.extend(body)
            changed.extend(decimal(buf) if text else buf)
            pos=q
        changed.extend(data[pos:])
        out=pack(raw,data,changed,chunks)
        check,_,fresh=parse(out,config)
        require(check==changed and expected=={k:sha256(payload).digest() for _,_,rows,_ in fresh for k,_,_,payload in rows})
        return out
