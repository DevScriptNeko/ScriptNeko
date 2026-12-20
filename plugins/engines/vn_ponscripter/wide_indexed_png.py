# SPDX-License-Identifier: GPL-3.0-only
"""Bounded wide indexed PNG views; exact existing-palette edits only.

Independent PNG envelope from W3C format facts. Pillow is the existing bundled
pixel engine. Native indexed canvas stays P-mode; no full RGBA canvas is made.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import struct
import warnings
import zlib

from PIL import Image
from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png

VARIANT='png-indexed8-wide-native-palette-v1'
IDENTITY='vn_ponscripter:wide-indexed-png'
SIGNATURE=b'\x89PNG\r\n\x1a\n'
MAX_RAW=128*1024**2
MAX_PIXELS=128000000
MAX_VIEWS=64


def fail(code,message):raise GameAssetError(code,message)


def configuration(value):
    if not isinstance(value,Mapping):fail('config','Select the explicit wide indexed PNG variant')
    rows=[]
    for n,key in enumerate(value):
        if n or type(key) is not str or key!='variant':fail('config','Exactly one PNG variant is accepted')
        item=value[key]
        if type(item) is not str or item!=VARIANT:fail('config','Select the explicit wide indexed PNG variant')
        rows.append((key,item))
    if len(rows)!=1:fail('config','An explicit PNG variant is required')


def chunks(raw):
    if type(raw) is not bytes or not 57<=len(raw)<=MAX_RAW or raw[:8]!=SIGNATURE:fail('variant','Bounded native PNG required')
    position=8;rows=[];seen_idat=ended=False;palette=alpha=None;width=height=None
    while position<len(raw):
        if len(rows)>=16384 or position+12>len(raw):fail('bounds','PNG chunk table is truncated or too large')
        length,kind=struct.unpack_from('>I4s',raw,position);end=position+12+length
        if end>len(raw) or any(not(65<=c<=90 or 97<=c<=122) for c in kind) or kind[2]&32:
            fail('bounds','PNG chunk type or extent is invalid')
        data=raw[position+8:end-4]
        if zlib.crc32(kind+data)&0xffffffff!=int.from_bytes(raw[end-4:end],'big'):fail('checksum','PNG chunk CRC mismatch')
        if not rows:
            if kind!=b'IHDR' or length!=13:fail('header','PNG starts with one complete IHDR')
            width,height,depth,color,compression,filtering,interlace=struct.unpack('>IIBBBBB',data)
            if (not 1<=width<=131072 or not 1<=height<=2048 or width*height>MAX_PIXELS
                    or (depth,color,compression,filtering,interlace)!=(8,3,0,0,0)):
                fail('variant','Only bounded noninterlaced indexed8 native PNG is admitted')
        elif kind==b'IHDR':fail('header','Duplicate PNG header')
        if kind in (b'acTL',b'fcTL',b'fdAT'):fail('variant','Animation is not the indexed wide variant')
        if not kind[0]&32 and kind not in (b'IHDR',b'PLTE',b'IDAT',b'IEND'):fail('variant','Unknown critical PNG chunk')
        if kind==b'PLTE':
            if palette is not None or seen_idat or not length or length%3 or length>768:fail('palette','PNG requires one bounded palette before IDAT')
            palette=data
        if kind==b'tRNS':
            if alpha is not None or palette is None or seen_idat or not 1<=length<=len(palette)//3:fail('palette','PNG transparency table is inconsistent')
            alpha=data
        if kind==b'IDAT':
            if ended or palette is None:fail('chunks','PNG requires contiguous IDAT after its palette')
            seen_idat=True
        elif seen_idat:ended=True
        rows.append((kind,data,raw[position:end]));position=end
        if kind==b'IEND':
            if length or not seen_idat:fail('chunks','PNG has an invalid end marker')
            break
    if not rows or rows[-1][0]!=b'IEND':fail('chunks','PNG is missing IEND')
    palette_rgba=tuple(palette[i:i+3]+bytes((alpha[i//3] if alpha and i//3<len(alpha) else 255,)) for i in range(0,len(palette),3))
    return width,height,tuple(rows),palette_rgba,raw[position:]


def strict_stream(width,height,rows,check):
    decoder=zlib.decompressobj();size=0;expected=(width+1)*height;stride=width+1
    try:
        for kind,data,_ in rows:
            if kind!=b'IDAT':continue
            for at in range(0,len(data),65536):
                pending=data[at:at+65536]
                while pending:
                    check();old=len(pending)
                    decoded=decoder.decompress(pending,min(65536,expected-size+1))
                    pending=decoder.unconsumed_tail
                    if size+len(decoded)>expected or decoder.unused_data:fail('bounds','PNG inflated scanlines or compressed extent exceed geometry')
                    start=(-size)%stride
                    if any(decoded[i]>4 for i in range(start,len(decoded),stride)):fail('filter','PNG scanline filter is invalid')
                    size+=len(decoded)
                    if not decoded and len(pending)==old:fail('compression','PNG DEFLATE did not progress')
        if size!=expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:fail('compression','PNG stream requires complete exact rows and checksum')
    except zlib.error as error:raise GameAssetError('compression','PNG DEFLATE/checksum is invalid') from error


class Budget(BytesIO):
    def write(self,value):
        if self.tell()+len(value)>MAX_RAW:fail('limit','Native indexed PNG exceeds its output budget')
        return super().write(value)


def opened(raw,width,height,rows,check):
    strict_stream(width,height,rows,check)
    clean=SIGNATURE+b''.join(encoded for kind,_,encoded in rows if kind in (b'IHDR',b'PLTE',b'tRNS',b'IDAT',b'IEND'))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',Image.DecompressionBombWarning)
            image=Image.open(BytesIO(clean));image.load()
        if image.mode!='P' or image.size!=(width,height) or image.getextrema()[1]>=len(next(data for kind,data,_ in rows if kind==b'PLTE'))//3:
            image.close();fail('palette','PNG native indices exceed its explicit palette')
        return image
    except (OSError,ValueError,Image.DecompressionBombError) as error:
        if isinstance(error,GameAssetError):raise
        raise GameAssetError('image','Indexed PNG cannot be decoded') from error


@dataclass(frozen=True,slots=True)
class Snapshot:
    digest:str
    pins:tuple


def capture(document):
    try:
        if (type(document) is not ImageDocument or type(document.codec_id) is not str or document.codec_id!=IDENTITY
                or type(document.raw) is not bytes or len(document.raw)>MAX_RAW or type(document.api_version) is not int
                or document.api_version!=1 or type(document.frames) is not tuple or not 1<=len(document.frames)<=MAX_VIEWS
                or type(document.state) is not Snapshot):fail('snapshot','Original indexed PNG snapshot required')
        state=document.state
        if type(state.digest) is not str or len(state.digest)!=64 or type(state.pins) is not tuple or len(state.pins)>MAX_VIEWS:fail('snapshot','Indexed PNG pins changed')
        frames=[]
        for frame in document.frames:
            if (type(frame) is not ImageFrame or type(frame.frame_id) is not str or len(frame.frame_id)>64
                    or type(frame.png) is not bytes or len(frame.png)>32*1024**2 or frame.state is not None
                    or type(frame.width) is not int or type(frame.height) is not int):fail('snapshot','Indexed PNG frame changed')
            frames.append((frame.frame_id,frame.png,frame.width,frame.height))
        for row in state.pins:
            if (type(row) is not tuple or len(row)!=4 or type(row[0]) is not str or len(row[0])>64
                    or type(row[1]) is not int or type(row[2]) is not int or type(row[3]) is not str or len(row[3])!=64):
                fail('snapshot','Indexed PNG frame pins changed')
        return (document.codec_id,document.raw,document.api_version,tuple(frames),state.digest,state.pins)
    except AttributeError as error:raise GameAssetError('snapshot','Indexed PNG snapshot field missing') from error


class WideIndexedPNGCodec:
    api_version=1
    codec_id=IDENTITY
    version='1.0.0'
    can_write=True
    parallel_decode=False
    def __init__(self,cancellation=None):self.cancellation=cancellation
    def check(self):
        if self.cancellation is not None:self.cancellation.check()
    @staticmethod
    def validate_config(value):configuration(value)
    def decode(self,raw,value):
        configuration(value);self.check();width,height,rows,palette,tail=chunks(raw)
        frames=[];total=0
        with opened(raw,width,height,rows,self.check) as image:
            for x in range(0,width,2048):
                self.check();w=min(2048,width-x)
                with image.crop((x,0,x+w,height)) as tile:
                    with tile.convert('RGBA') as rgba:png=encode_rgba_png(w,height,rgba.tobytes())
                total+=len(png)
                if total>256*1024**2:fail('limit','Indexed PNG views exceed the document budget')
                frames.append(ImageFrame('tile-'+str(x//2048),png,w,height))
        frames=tuple(frames);pins=tuple((f.frame_id,f.width,f.height,sha256(f.png).hexdigest()) for f in frames)
        return ImageDocument(IDENTITY,raw,frames,Snapshot(sha256(raw).hexdigest(),pins))
    def encode(self,document,replacements,value):
        before=capture(document);configuration(value)
        canonical=self.decode(before[1],{'variant':VARIANT})
        if capture(canonical)!=before or capture(document)!=before:fail('snapshot','Indexed PNG source/frames changed')
        if not isinstance(replacements,Mapping):fail('contract','Indexed PNG targets require a mapping')
        known={f.frame_id:f for f in canonical.frames};targets={};total=0
        for n,key in enumerate(replacements):
            if n>=len(known) or type(key) is not str or key not in known or key in targets:fail('unknown_frame','Select a native indexed PNG view')
            png=replacements[key]
            if type(png) is not bytes or len(png)>32*1024**2:fail('limit','Bounded immutable PNG target required')
            total+=len(png)
            if total>256*1024**2:fail('limit','Indexed PNG target budget exceeded')
            if png!=known[key].png:targets[key]=png
        if capture(document)!=before:fail('snapshot','Indexed PNG source changed during callbacks')
        if not targets:return before[1]
        width,height,rows,palette,tail=chunks(before[1]);lookup={color:i for i,color in reversed(tuple(enumerate(palette)))}
        changed=False
        with opened(before[1],width,height,rows,self.check) as image:
            for key,png in targets.items():
                self.check();frame=known[key];w,h,rgba=decode_png_rgba(png)
                if (w,h)!=(frame.width,frame.height):fail('dimensions','Indexed PNG view dimensions cannot change')
                x=int(key.split('-')[1])*2048
                with image.crop((x,0,x+w,height)) as old:indices=bytearray(old.tobytes())
                for pixel in range(w*h):
                    if pixel%16384==0:self.check()
                    color=rgba[pixel*4:pixel*4+4];original=indices[pixel]
                    if palette[original]==color:continue
                    index=lookup.get(color)
                    if index is None:fail('nonrepresentable','Edited pixels must use the original exact PNG palette and alpha')
                    indices[pixel]=index;changed=True
                with Image.frombytes('P',(w,h),bytes(indices)) as tile:image.paste(tile,(x,0))
            if not changed:
                if capture(document)!=before:fail('snapshot','Indexed PNG source changed before equal output')
                return before[1]
            sink=Budget();image.save(sink,format='PNG',bits=8,compress_level=1)
            generated=sink.getvalue()
        _,_,new_rows,new_palette,_=chunks(generated)
        idat=b''.join(encoded for kind,_,encoded in new_rows if kind==b'IDAT')
        emitted=False;pieces=[SIGNATURE]
        fixed={b'IHDR',b'PLTE',b'tRNS',b'IEND',b'gAMA',b'cHRM',b'sRGB',b'iCCP',b'bKGD',b'pHYs'}
        for kind,_,encoded in rows:
            if kind==b'IDAT':
                if not emitted:pieces.append(idat);emitted=True
            elif kind in fixed or kind[3]&32:pieces.append(encoded)
        pieces.append(tail);result=b''.join(pieces)
        fresh=self.decode(result,{'variant':VARIANT})
        for old,new in zip(canonical.frames,fresh.frames,strict=True):
            expected=decode_png_rgba(targets.get(old.frame_id,old.png))
            if decode_png_rgba(new.png)!=expected:fail('verify','Indexed PNG writer changed requested or untouched native pixels')
        if capture(document)!=before:fail('snapshot','Indexed PNG source changed before output')
        return result
