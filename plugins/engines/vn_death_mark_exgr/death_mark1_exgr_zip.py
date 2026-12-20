# SPDX-License-Identifier: GPL-3.0-only
"""Lossless carrier for the confirmed indexed graphic planes in ordinary ZIPs."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import os
from struct import Struct, pack_into
from zipfile import BadZipFile, ZipFile
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .death_mark1_indexed_bmp import PIXELS, layout


ID='vn_death_mark_exgr:source-zip'
VARIANT='death-mark-exgr-indexed-deflate-v1'
FULL_ID='vn_death_mark_exgr:pixel-source-zip'
FULL_VARIANT='death-mark-exgr-indexed-and-bgra-deflate-v1'
ZIP_LOCAL=Struct('<4s5H3I2H')
ZIP_DIRECTORY=Struct('<4s6H3I5H2I')
ZIP_END=Struct('<4s4H2IH')
EXGR_HEADER=Struct('<4sHH')
EXGR_FRAME=Struct('<II12H')
MAX_ZIP=160*1024**2
MAX_GRAPHICS=160*1024**2


@dataclass(frozen=True)
class State:
    zip_hash: bytes
    body_at: int
    central_at: int
    span: tuple[tuple[str,int,int], ...]


def fail(message):
    raise GameAssetError('variant',message)


def aliases(left,right):
    if left is right:
        return True
    try:
        a,b=os.fstat(left.fileno()),os.fstat(right.fileno())
        return bool(a.st_ino and (a.st_dev,a.st_ino)==(b.st_dev,b.st_ino))
    except (AttributeError,OSError,ValueError,TypeError):
        return False


def read(source, maximum):
    source.seek(0,2)
    size=source.tell()
    if not 0<size<=maximum:
        fail('Death Mark graphic stream exceeds its byte budget')
    source.seek(0)
    pieces=[]
    remaining=size
    while remaining:
        chunk=source.read(min(remaining,1024*1024))
        if type(chunk) is not bytes or not chunk or len(chunk)>min(remaining,1024*1024):
            fail('Death Mark graphic stream changed during read')
        pieces.append(chunk)
        remaining-=len(chunk)
    return b''.join(pieces)


def emit(output,raw):
    if output.seek(0,2)!=0:
        fail('Death Mark graphic output requires an empty stream')
    for start in range(0,len(raw),65536):
        block=raw[start:start+65536]
        if output.write(block)!=len(block):
            fail('Death Mark graphic output stopped before completion')


def unwrap_zip(raw, minimum_bytes=9):
    if len(raw)<ZIP_LOCAL.size+ZIP_DIRECTORY.size+ZIP_END.size:
        fail('Death Mark graphic ZIP has no complete single member')
    end_at=len(raw)-ZIP_END.size
    end=ZIP_END.unpack_from(raw,end_at)
    if end[:5]!=(b'PK\x05\x06',0,0,1,1) or end[7] or end[5]>end_at or end[6]+end[5]!=end_at:
        fail('Expected one ordinary ZIP directory without a trailing comment')
    central_at=end[6]
    if central_at+ZIP_DIRECTORY.size>end_at:
        fail('Death Mark graphic ZIP has malformed directory bounds')
    local=ZIP_LOCAL.unpack_from(raw)
    center=ZIP_DIRECTORY.unpack_from(raw,central_at)
    if (local[:4]!=(b'PK\x03\x04',20,0,8) or center[:5]!=(b'PK\x01\x02',63,20,0,8)
            or local[4:9]!=center[5:10] or center[-1]!=0 or center[12:16]!=(0,0,0,0x20)
            or not 1<=local[9]==center[10]<=255 or local[10] or center[11]!=36):
        fail('Death Mark graphic ZIP uses an unexpected local/central layout')
    body_at=ZIP_LOCAL.size+local[9]
    filename=raw[ZIP_LOCAL.size:body_at]
    if not filename.isascii() or not filename or any(c not in b'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.' for c in filename):
        fail('Death Mark graphic ZIP member name is outside the admitted range')
    if body_at+local[7]!=central_at or center[10]+center[11]+ZIP_DIRECTORY.size!=end[5]:
        fail('Death Mark graphic ZIP member boundaries disagree')
    if raw[central_at+ZIP_DIRECTORY.size:central_at+ZIP_DIRECTORY.size+center[10]]!=filename:
        fail('Death Mark graphic ZIP member names disagree')
    if not minimum_bytes<=local[8]<=MAX_GRAPHICS:
        fail('Death Mark graphic ZIP decoded size exceeds the native limit')
    try:
        with ZipFile(BytesIO(raw)) as zipped:
            body=zipped.read(filename.decode('ascii'))
    except (BadZipFile, KeyError, OSError, zlib.error) as error:
        raise GameAssetError('variant','Invalid unprotected Death Mark graphic ZIP member') from error
    if len(body)!=local[8]:
        fail('Death Mark graphic ZIP decoded size disagrees')
    return body_at,central_at,body


def graphic_spans(body,start,limit,full=False,prefix=''):
    if start+EXGR_HEADER.size>limit:
        fail('Death Mark EXGr header exceeds its native area')
    magic,count,flags=EXGR_HEADER.unpack_from(body,start)
    if magic!=b'EXGr' or flags or not 1<=count<=32:
        fail('Expected Death Mark native EXGr graphic records')
    start+=EXGR_HEADER.size
    spans=[]
    for index in range(count):
        if start+EXGR_FRAME.size>limit:
            fail('Death Mark graphic record descriptor exceeds its ZIP')
        descriptor=start
        size,stride,w,h,_,_,w2,h2,_,_,kind,param,z1,z2=EXGR_FRAME.unpack_from(body,start)
        start+=EXGR_FRAME.size
        end=start+size
        if not size or end>limit:
            fail('Death Mark graphic record payload exceeds its ZIP')
        if body[start:start+2]==b'BM':
            layout(body[start:end])
            spans.append((f'{prefix}bitmap-{index:04d}',start,end))
        elif full:
            if ((w,h)!=(w2,h2) or not 1<=w<=4096 or not 1<=h<=4096 or stride!=w*4
                    or size!=stride*h or kind not in (0,1) or param or z1 or z2):
                fail('EXGr graphic ZIP has an unknown pixel descriptor')
            spans.append((f'{prefix}plane-{index:04d}',descriptor,end))
        start=end
    return start,tuple(spans)


def members(spans):
    return tuple(ArchiveMember(key,key+('.bmp' if 'bitmap-' in key else '.bgra'),hi-lo)
                 for key,lo,hi in spans)


def examine(raw,full=False,*,codec_id=None):
    body_at,central_at,body=unwrap_zip(raw)
    _,spans=graphic_spans(body,0,len(body),full)
    if not spans:
        fail('Death Mark graphic ZIP has no supported image members')
    state=State(sha256(raw).digest(),body_at,central_at,tuple(spans))
    return ArchiveIndex(codec_id or (FULL_ID if full else ID),members(spans),state),body


def validate_graphic_replacement(key, old, new):
    indexed='bitmap-' in key
    header=PIXELS if indexed else EXGR_FRAME.size
    if len(new)!=len(old) or new[:header]!=old[:header]:
        fail('Death Mark edit changed its native descriptor or palette')
    if indexed:
        image=layout(new)
        if image.stride!=image.width and any(new[p+image.width:p+image.stride]!=old[p+image.width:p+image.stride]
                for p in range(PIXELS,len(new),image.stride)):
            fail('Death Mark edit changed native bitmap row padding')


def repack(original, body_at, central_at, data):
    compressor=zlib.compressobj(6,zlib.DEFLATED,-15)
    packed=compressor.compress(data)+compressor.flush()
    crc=zlib.crc32(data)
    prefix=bytearray(original[:body_at])
    trailer=bytearray(original[central_at:])
    pack_into('<II',prefix,14,crc,len(packed))
    pack_into('<II',trailer,16,crc,len(packed))
    pack_into('<I',trailer,len(trailer)-ZIP_END.size+16,len(prefix)+len(packed))
    result=b''.join((prefix,packed,trailer))
    if len(result)>MAX_ZIP:
        fail('Death Mark rebuilt ZIP exceeds its compressed size budget')
    return result


class DeathMarkGraphicZip:
    api_version=1
    codec_id=ID
    can_write=True
    version='1.0.0'
    full=False
    variant=VARIANT
    validate_replacement = staticmethod(validate_graphic_replacement)

    def validate_config(self,config):
        if dict(config)!={'variant':self.variant}:
            fail('Select the exact unprotected Death Mark indexed graphics ZIP')

    def inspect(self,source,config):
        self.validate_config(config)
        return examine(read(source,MAX_ZIP),self.full,codec_id=self.codec_id)[0]

    def checked(self,source,index,config):
        self.validate_config(config)
        native=read(source,MAX_ZIP)
        current,body=examine(native,self.full,codec_id=self.codec_id)
        if type(index) is not ArchiveIndex or index!=current or index.state!=current.state:
            fail('Death Mark graphic index changed')
        return native,body,current.state

    def read_member(self,source,index,key,output,config):
        if aliases(source,output):
            fail('Death Mark graphic output aliases its source')
        _,body,state=self.checked(source,index,config)
        index.member(key)
        _,lo,hi=next(span for span in state.span if span[0]==key)
        emit(output,body[lo:hi])

    def rebuild(self,source,index,replacements,output,config):
        if aliases(source,output) or any(aliases(stream,source) or aliases(stream,output) for stream in replacements.values()):
            fail('Death Mark graphic streams must be independent')
        original,body,state=self.checked(source,index,config)
        data=bytearray(body)
        for key,lo,hi in state.span:
            if key not in replacements:
                continue
            new=read(replacements[key],hi-lo)
            self.validate_replacement(key,body[lo:hi],new)
            data[lo:hi]=new
        if set(replacements)-{key for key,_,_ in state.span}:
            fail('Death Mark rebuild includes an unknown graphic member')
        if data==body:
            emit(output,original)
            return
        result=repack(original,state.body_at,state.central_at,data)
        if examine(result,self.full,codec_id=self.codec_id)[1]!=data or read(source,MAX_ZIP)!=original:
            fail('Death Mark native ZIP readback failed')
        emit(output,result)


class DeathMarkAllGraphicsZip(DeathMarkGraphicZip):
    codec_id=FULL_ID
    variant=FULL_VARIANT
    full=True
