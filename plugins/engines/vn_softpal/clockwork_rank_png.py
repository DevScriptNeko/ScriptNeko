# SPDX-License-Identifier: GPL-3.0-only
"""Exact truecolour rank-art carrier preserving PNG colour and Adam7 metadata."""
from collections.abc import Mapping
from struct import Struct,pack
import zlib
from PIL import Image
from scriptneko.sdk import GameAssetError,ImageDocument,RasterImageCodec,decode_png_rgba

CODEC='vn_softpal:clockwork-rank-png'
VARIANT='softpal-clockwork-rank-truecolour-png-v1'
SIG=b'\x89PNG\r\n\x1a\n'
DIMENSIONS=Struct('>IIBBBBB')
WIRE=Struct('>I4s')
RGBA=6
RGB=2
GEOMETRY=(5016,3541)
MAX=96*1024**2
MAX_PAGE=4096
CHUNK=2*1024**2
ADAM=((0,0,8,8),(4,0,8,8),(0,4,4,8),(2,0,4,4),(0,2,2,4),(1,0,2,2),(0,1,1,2))
ALLOWED={b'IHDR',b'IDAT',b'IEND',b'iTXt',b'pHYs',b'cHRM'}


def parse(raw):
    if type(raw) is not bytes or not 57<=len(raw)<=MAX or raw[:8]!=SIG:
        raise GameAssetError('layout','Expected a bounded native reward PNG')
    chunks=[]
    at=8; seen=set(); idat_center=None
    while at<len(raw):
        if at+12>len(raw) or len(chunks)>512:
            raise GameAssetError('limit','Native PNG chunk directory exceeds its bound')
        count,kind=WIRE.unpack_from(raw,at)
        end=at+count+12
        if (kind not in ALLOWED or end>len(raw) or kind!=b'IDAT' and kind in seen
                or zlib.crc32(memoryview(raw)[at+4:end-4])!=int.from_bytes(raw[end-4:end],'big')):
            raise GameAssetError('layout','Unsupported native reward PNG chunk, order or checksum')
        if kind==b'IDAT':
            if idat_center is None:
                idat_center=len(chunks)
            elif chunks[-1][0]!=b'IDAT':
                raise GameAssetError('layout','Native reward PNG IDAT must be contiguous')
        chunks.append((kind,at,end))
        seen.add(kind)
        at=end
    if (idat_center is None or chunks[0][0]!=b'IHDR' or chunks[0][2]!=33
            or chunks[-1][0]!=b'IEND' or chunks[-1][2]-chunks[-1][1]!=12):
        raise GameAssetError('layout','Native reward PNG chunk structure is incomplete')
    w,h,bpp,kind,method,filter_,interlace=DIMENSIONS.unpack_from(raw,16)
    if (w,h)!=GEOMETRY or (bpp,method,filter_)!=(8,0,0) or (kind,interlace) not in {(RGB,1),(RGBA,0)}:
        raise GameAssetError('variant','Select the pinned Clockwork rank PNG geometry and colour storage')
    return kind,interlace,tuple(chunks),idat_center


def chunk(kind,payload):
    return WIRE.pack(len(payload),kind)+payload+pack('>I',zlib.crc32(kind+payload))


def compress_native(image,interlace,check):
    w,h=image.size; channels=len(image.mode)
    rows=memoryview(image.tobytes())
    compressor=zlib.compressobj(6)
    parts=[]
    for x,y,dx,dy in ADAM if interlace else ((0,0,1,1),):
        for line in range(y,h,dy):
            check()
            first=(line*w+x)*channels
            if dx==1:
                pixels=bytes(rows[first:(line+1)*w*channels])
            else:
                stop=(line+1)*w*channels
                width=(w-x+dx-1)//dx
                line_data=bytearray(width*channels)
                for color in range(channels):
                    line_data[color::channels]=rows[first+color:stop:dx*channels]
                pixels=bytes(line_data)
            parts.append(compressor.compress(bytes(1) + pixels))
    parts.append(compressor.flush())
    compressed=b''.join(parts)
    return b''.join(chunk(b'IDAT',compressed[k:k+CHUNK]) for k in range(0,len(compressed),CHUNK))


class ClockworkRankPng:
    api_version=1
    version='1.0.0'
    codec_id=CODEC
    can_write=True

    def __init__(self,check=lambda:None):
        self.check=check

    @staticmethod
    def validate_config(cfg):
        if not isinstance(cfg,Mapping) or dict(cfg)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact Clockwork reward PNG variant')

    def decode(self,raw,cfg):
        self.validate_config(cfg)
        parse(raw)
        return RasterImageCodec(CODEC).decode(raw,{'format':'png'})

    def encode(self,document,replacements,cfg):
        self.validate_config(cfg)
        if type(document) is not ImageDocument or document.codec_id!=CODEC or not isinstance(replacements,Mapping):
            raise GameAssetError('contract','Use the native reward PNG snapshot and exact tile mapping')
        raw=document.raw
        original=self.decode(raw,cfg)
        if original.frames!=document.frames or not set(replacements)<= {f.frame_id for f in original.frames}:
            raise GameAssetError('snapshot','Native reward PNG tile identity changed')
        if not replacements or all(value==next(f.png for f in original.frames if f.frame_id==key)
                                   for key,value in replacements.items()):
            return raw
        kind,interlace,chunks,middle=parse(raw)
        patches={}
        for frame in original.frames:
            value=replacements.get(frame.frame_id)
            if value is None: continue
            width,height,pixels=decode_png_rgba(value)
            if (width,height)!=(frame.width,frame.height):
                raise GameAssetError('geometry','Native reward PNG tile dimensions are fixed')
            if kind==RGB and any(a!=255 for a in pixels[3::4]):
                raise GameAssetError('representation','The source PNG stores RGB and requires opaque edits')
            if pixels!=decode_png_rgba(frame.png)[2]:
                patches[frame.frame_id]=(width,height,pixels)
        if not patches:
            return raw
        from io import BytesIO
        with Image.open(BytesIO(raw)) as source:
            mode='RGB' if kind==RGB else 'RGBA'
            if source.mode!=mode:
                raise GameAssetError('representation','Native PNG decoder returned another storage mode')
            source.load()
            for frame in original.frames:
                if frame.frame_id not in patches: continue
                width,height,pixels=patches[frame.frame_id]
                with Image.frombytes('RGBA',(width,height),pixels) as rgba, rgba.convert(mode) as tile:
                    source.paste(tile,(frame.state['x'],frame.state['y']))
            data=compress_native(source,interlace,self.check)
        merged=SIG+b''.join(data if index==middle else raw[start:end]
                            for index,(tag,start,end) in enumerate(chunks) if tag!=b'IDAT' or index==middle)
        reopened=self.decode(merged,cfg)
        for original_frame,fresh in zip(original.frames,reopened.frames,strict=True):
            expect=patches.get(original_frame.frame_id)
            if expect is None:
                expect=decode_png_rgba(original_frame.png)
            if decode_png_rgba(fresh.png)!=expect:
                raise GameAssetError('verify','Native reward PNG pixel readback differs')
        return merged
