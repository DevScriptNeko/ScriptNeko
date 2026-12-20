# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded PNG framing and callback-free primitive captures."""
from binascii import crc32
import gc
import struct
from types import MappingProxyType

from scriptneko.sdk import GameAssetError

MAX_PNG=32*1024**2
MAX_AXIS=4096
MAX_CHUNKS=16384
PAD=b'snPD'
SIGNATURE=b'\x89PNG\r\n\x1a\n'


def fail(code,message):raise GameAssetError(code,message)


def require(value,code='contract',message='GameMaker image data violates its explicit bounded variant'):
    if not value:fail(code,message)


def mapping(value,maximum):
    if type(value) is MappingProxyType:
        refs=gc.get_referents(value)
        require(len(refs)==1 and type(refs[0]) is dict,'config','Only dictionary-backed JSON mappings are accepted')
        value=refs[0]
    require(type(value) is dict and len(value)<=maximum,'config','A bounded plain JSON mapping is required')
    require(all(type(key) is str and len(key)<=200 for key in value),'config','Mapping keys must be exact bounded strings')
    return tuple(value.items())


def fields(value,kind,names):
    require(type(value) is kind,'contract','Unexpected snapshot record type')
    data=object.__getattribute__(value,'__dict__')
    require(type(data) is dict and all(type(key) is str for key in data),'contract','Malformed snapshot fields')
    require(set(data)==set(names),'contract','Snapshot fields differ from their original schema')
    return tuple(data[name] for name in names)


def png_info(raw,check=lambda:None,*,allow_tail=False):
    require(type(raw) is bytes and 57<=len(raw)<=MAX_PNG,'limit','PNG prefix exceeds32MiB or is truncated')
    require(raw[:8]==SIGNATURE,'image','Expected a standard PNG prefix')
    position=8;chunks=[];seen_idat=False;ended_idat=False;seen=set();width=height=None
    allowed={b'IHDR',b'sRGB',b'gAMA',b'pHYs',b'IDAT',b'IEND',PAD}
    view=memoryview(raw)
    while position<len(raw):
        check();require(len(chunks)<MAX_CHUNKS and position<=len(raw)-12,'limit','PNG chunk table is truncated or too large')
        length,kind=struct.unpack_from('>I4s',raw,position);end=position+12+length
        require(end<=len(raw) and kind in allowed,'image','PNG chunk bounds or variant are unsupported')
        require(crc32(view[position+4:end-4])&0xffffffff==struct.unpack_from('>I',raw,end-4)[0],'image','PNG checksum is invalid')
        if kind!=b'IDAT':
            require(kind not in seen,'image','Duplicate PNG metadata or end chunk');seen.add(kind)
        if not chunks:
            require(kind==b'IHDR' and length==13,'image','PNG must start with an exact image header')
            width,height,depth,colour,compression,filtering,interlace=struct.unpack_from('>IIBBBBB',raw,position+8)
            require(0<width<=MAX_AXIS and 0<height<=MAX_AXIS and (depth,colour,compression,filtering,interlace)==(8,6,0,0,0),
                'image','Only same-size noninterlaced RGBA8 canvases up to4096 per axis are supported')
        else:require(kind!=b'IHDR','image','Duplicate PNG header')
        if kind in (b'sRGB',b'gAMA',b'pHYs'):
            require(not seen_idat and length=={b'sRGB':1,b'gAMA':4,b'pHYs':9}[kind],'image','PNG display metadata has an unsupported extent or position')
            if kind==b'sRGB':require(raw[position+8]<=3,'image','Unsupported PNG rendering intent')
            if kind==b'pHYs':require(raw[position+16]<=1,'image','Unsupported PNG pixel-density unit')
        if kind==b'IDAT':
            require(not ended_idat,'image','PNG image-data chunks must be consecutive');seen_idat=True
        elif seen_idat:ended_idat=True
        if kind==PAD:
            require(seen_idat and not any(view[position+8:end-4]),'image','Unknown private padding semantics')
        chunks.append((kind,position,end));position=end
        if kind==b'IEND':
            require(length==0 and seen_idat,'image','PNG end or image-data table is invalid')
            require(allow_tail or position==len(raw),'image','Unexpected bytes after PNG IEND')
            check();return (width,height,position,tuple(chunks))
    fail('image','PNG end marker is missing')


def fit_prefix(raw,size,check=lambda:None):
    info=png_info(raw,check)
    require(type(size) is int and 57<=size<=MAX_PNG,'limit','Original PNG prefix size is invalid')
    difference=size-len(raw)
    require(difference>=0 and (difference==0 or difference>=12),'nonrepresentable',
        'The edited PNG does not fit the original PNG prefix without moving native data')
    if difference==0:return raw
    require(all(kind!=PAD for kind,_,_ in info[3]),'image','Private padding must be regenerated from the current image data')
    payload=bytes(difference-12)
    chunk=struct.pack('>I',len(payload))+PAD+payload+struct.pack('>I',crc32(PAD+payload)&0xffffffff)
    final=raw[:-12]+chunk+raw[-12:]
    require(len(final)==size and png_info(final,check)[:2]==info[:2],'contract','Fixed PNG prefix reconstruction failed')
    return final


def merge_idat(original,rendered,check=lambda:None):
    """Retain original non-IDAT chunks; ambiguous source padding cannot be edited."""
    old=png_info(original,check);new=png_info(rendered,check)
    require(all(kind!=PAD for kind,_,_ in old[3]),'nonrepresentable',
        'Source has an ambiguous private padding chunk; editing is not supported')
    require(all(kind!=PAD for kind,_,_ in new[3]),'nonrepresentable',
        'Edited raster contains ambiguous private padding')
    require(old[:2]==new[:2] and original[:33]==rendered[:33],
        'nonrepresentable','Edited PNG must retain the exact native RGBA8 image header')
    encoded_idat=tuple(rendered[start:end] for kind,start,end in new[3] if kind==b'IDAT')
    require(bool(encoded_idat),'image','Edited PNG lacks image data')
    parts=[];inserted=False;total=0
    for kind,start,end in old[3]:
        check()
        if kind==b'IDAT':
            if inserted:continue
            items=encoded_idat;inserted=True
        else:items=(original[start:end],)
        for item in items:
            total+=len(item);require(total+8<=MAX_PNG,'limit','Rebuilt PNG exceeds32MiB')
            parts.append(item)
    result=SIGNATURE+b''.join(parts)
    require(png_info(result,check)[:2]==old[:2],'contract','Native PNG image-data merge failed')
    return result
