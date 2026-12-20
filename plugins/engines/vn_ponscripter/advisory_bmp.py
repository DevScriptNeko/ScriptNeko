# SPDX-License-Identifier: GPL-3.0-only
"""Explicit BI_RGB8/24 advisory size hint; old raster codec remains strict."""
from collections.abc import Mapping
from dataclasses import dataclass,replace
from hashlib import sha256
import struct

from scriptneko.sdk import GameAssetError,ImageDocument,ImageFrame,RasterImageCodec

VARIANT='bmp-birgb-advisory-size-preserved-v1'
IDENTITY='vn_ponscripter:bmp-advisory-size'
MAX_RAW=64*1024**2


def fail(code,message):raise GameAssetError(code,message)


def config(value):
    if not isinstance(value,Mapping):fail('config','Select the explicit BI_RGB advisory-size variant')
    rows=[]
    for n,key in enumerate(value):
        if n or type(key) is not str or key!='variant':fail('config','Only the explicit variant is accepted')
        item=value[key]
        if type(item) is not str or item!=VARIANT:fail('config','Select the explicit BI_RGB advisory-size variant')
        rows.append((key,item))
    if len(rows)!=1:fail('config','Exactly one variant is required')


def normalize(raw):
    if type(raw) is not bytes or not 58<=len(raw)<=MAX_RAW or raw[:2]!=b'BM':fail('variant','Bounded native BM bytes required')
    size,reserved,offset,dib,width,height,planes,bits,compression,hint=struct.unpack_from('<I4sIIiiHHII',raw,2)
    colors,important=struct.unpack_from('<II',raw,46)
    if (reserved!=b'\0'*4 or dib!=40 or planes!=1 or bits not in (8,24) or compression
            or not 1<=width<=8192 or not 1<=height<=8192 or width*height>16000000):
        fail('variant','Only bounded bottom-up BI_RGB8/24 is admitted')
    count=(colors or 256) if bits==8 else 0
    if colors>(256 if bits==8 else 0) or important>count:fail('variant','BMP color table declaration is inconsistent')
    if offset!=54+count*4:fail('variant','BMP requires its exact conventional palette extent')
    pixels=((width*bits+31)//32)*4*height;end=offset+pixels
    if len(raw)-end not in (0,2) or size not in (end,len(raw)):
        fail('variant','BMP pixel rows/file-size word/two-byte tail do not match the explicit variant')
    # Two independently measured producer shapes only: BI_RGB24 low-byte size
    # hint with an uncounted two-byte tail, or a hint counting that exact tail.
    # Other inconsistent hints stay refused rather than becoming a fallback.
    if not ((bits==24 and len(raw)==end+2 and size==end and hint==pixels%256)
            or (len(raw)==end+2 and size==len(raw) and hint==pixels+2)):
        fail('variant','BMP does not match the explicit low-byte or counted-tail size hint')
    result=bytearray(raw);struct.pack_into('<I',result,34,pixels)
    return bytes(result)


@dataclass(frozen=True,slots=True)
class Snapshot:
    raw_sha:str
    normalized_sha:str
    pins:tuple


def capture(document):
    try:
        if (type(document) is not ImageDocument or document.codec_id!=IDENTITY or type(document.codec_id) is not str
                or type(document.raw) is not bytes or len(document.raw)>MAX_RAW or type(document.api_version) is not int
                or document.api_version!=1 or type(document.frames) is not tuple or not 1<=len(document.frames)<=64
                or type(document.state) is not Snapshot):fail('snapshot','Original bounded BMP snapshot required')
        state=document.state
        if (type(state.raw_sha) is not str or len(state.raw_sha)!=64 or type(state.normalized_sha) is not str
                or len(state.normalized_sha)!=64 or type(state.pins) is not tuple or len(state.pins)>64):
            fail('snapshot','BMP snapshot fields changed')
        frames=[]
        for frame in document.frames:
            if (type(frame) is not ImageFrame or type(frame.frame_id) is not str or len(frame.frame_id)>64
                    or type(frame.png) is not bytes or len(frame.png)>32*1024**2
                    or type(frame.width) is not int or type(frame.height) is not int or frame.state is not None):
                fail('snapshot','BMP frame fields changed')
            frames.append((frame.frame_id,frame.png,frame.width,frame.height))
        for row in state.pins:
            if (type(row) is not tuple or len(row)!=4 or type(row[0]) is not str or len(row[0])>64
                    or type(row[1]) is not int or type(row[2]) is not int or type(row[3]) is not str or len(row[3])!=64):
                fail('snapshot','BMP frame pins changed')
        return (document.codec_id,document.raw,document.api_version,tuple(frames),state.raw_sha,state.normalized_sha,state.pins)
    except AttributeError as error:raise GameAssetError('snapshot','BMP snapshot field is missing') from error


class AdvisoryBMPCodec:
    api_version=1
    codec_id=IDENTITY
    version='1.0.0'
    can_write=True
    parallel_decode=True
    @staticmethod
    def validate_config(value):config(value)

    def decode(self,raw,value):
        config(value);normal=normalize(raw)
        inner=RasterImageCodec(IDENTITY).decode(normal,{'format':'bmp'})
        frames=tuple(replace(frame,state=None) for frame in inner.frames)
        pins=tuple((f.frame_id,f.width,f.height,sha256(f.png).hexdigest()) for f in frames)
        return ImageDocument(IDENTITY,raw,frames,Snapshot(sha256(raw).hexdigest(),sha256(normal).hexdigest(),pins))

    def encode(self,document,replacements,value):
        before=capture(document);config(value)
        canonical=self.decode(before[1],{'variant':VARIANT})
        if capture(canonical)!=before or capture(document)!=before:fail('snapshot','BMP source/frame snapshot changed')
        if not isinstance(replacements,Mapping):fail('contract','BMP replacements require a mapping')
        known={f.frame_id for f in canonical.frames};targets={};total=0
        for n,key in enumerate(replacements):
            if n>=len(known) or type(key) is not str or key not in known or key in targets:fail('unknown_frame','Select a known BMP frame')
            png=replacements[key]
            if type(png) is not bytes or len(png)>32*1024**2:fail('limit','Bounded immutable PNG required')
            total+=len(png)
            if total>64*1024**2:fail('limit','BMP replacements exceed their aggregate budget')
            targets[key]=png
        if capture(document)!=before:fail('snapshot','BMP source changed during mapping callbacks')
        normal=normalize(before[1]);delegate=RasterImageCodec(IDENTITY)
        inner=delegate.decode(normal,{'format':'bmp'});output=delegate.encode(inner,targets,{'format':'bmp'})
        if output==normal:
            if capture(document)!=before:fail('snapshot','BMP source changed before equal output')
            return before[1]
        restored=bytearray(output);restored[34:38]=before[1][34:38];restored=bytes(restored)
        offset=int.from_bytes(before[1][10:14],'little')
        if (len(restored)!=len(before[1]) or restored[:offset]!=before[1][:offset]
                or normalize(restored)!=output):fail('verify','BMP preserved native metadata changed')
        if capture(document)!=before:fail('snapshot','BMP source changed before output')
        return restored
