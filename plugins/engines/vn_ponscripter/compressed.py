# SPDX-License-Identifier: GPL-3.0-only
"""NScripter's explicit compression methods for plain BMP archive records.
Format references: ONScripter (GPL-2.0-or-later) DirectReader, SarReader.
This codec is independent. No key table, implicit codec or fallback.
"""
from collections.abc import Mapping
import struct
from .archive import _fail, _size, CHUNK
from .nbz_archive import NSANBZArchiveCodec

VARIANT='plain-nsa-spb-lzss-v1'
LIMIT=32*1024**2

class Bits:
    def __init__(self,data):
        self.data=data
        self.pos=0

    def get(self,width):
        pos=self.pos
        self.pos=pos+width
        if self.pos>len(self.data)*8:
            _fail('bounds','Incomplete NSA compression token')
        at=pos>>3
        available=8-(pos&7)
        if available>=width:
            return (self.data[at]>>(available-width)) & ((1<<width)-1)
        return (((self.data[at]<<8)|self.data[at+1])>>(8+available-width)) & ((1<<width)-1)

    def remaining(self):
        return len(self.data)*8-self.pos

class Writer:
    def __init__(self):
        self.body=bytearray()
        self.pending=0
        self.width=0

    def put(self,n,v):
        self.pending=(self.pending<<n)|v
        self.width+=n
        while self.width>=8:
            self.width-=8
            self.body.append(self.pending>>self.width)
            self.pending &= (1<<self.width)-1

    def finish(self):
        if self.width:self.put(8-self.width,0)
        return bytes(self.body)

def unpack_lz(data,target):
    if not 54<=target<=LIMIT:
        _fail('bounds','Unsupported compressed bitmap extent')
    src=Bits(data)
    plain=bytearray()
    while len(plain)<target:
        if src.get(1):
            plain.append(src.get(8))
        else:
            start=src.get(8)
            count=src.get(4)+2
            distance=1+((238+len(plain)-start)&255)
            if len(plain)+count>target:
                _fail('bounds','NSA match exceeds the original bitmap')
            for _ in range(count):
                if len(plain)<distance:
                    if distance-len(plain)>239:
                        _fail('bounds','Uninitialized NSA dictionary reference')
                    plain.append(0)
                else:plain.append(plain[-distance])
    return bytes(plain),src.remaining()

def unpack_spb(data,target):
    if len(data)<7:_fail('bounds','Missing SPB channels')
    width,height=struct.unpack_from('>HH',data)
    count=width*height
    stride=(width*3+3)&~3
    if not (0<width<=8192 and 0<height<=8192 and target<=LIMIT and target-54-stride*height in (0,2)):
        _fail('bounds','Invalid SPB geometry')
    out=bytearray(target)
    struct.pack_into('<2sI4xIIiiHH4xI',out,0,b'BM',target,54,40,width,height,1,24,stride*height)
    bits=Bits(data[4:])
    for ch in range(3):
        value=bits.get(8)
        row=bytearray([value])
        while len(row)<count:
            op=bits.get(3)
            if not op:
                row.extend(bytes([value])*4)
                continue
            if op==6:
                # Decode four consecutive absolute samples.
                for _ in range(4):row.append(bits.get(8))
                value=row[-1]
                continue
            n=bits.get(1)+1 if op==7 else op+2
            for _ in range(4):
                signed=bits.get(n)
                value=(value+((signed+1)//2 if signed&1 else -(signed//2)))&255
                row.append(value)
        for y in range(height):
            start=54+(height-1-y)*stride+ch
            part=row[y*width:(y+1)*width]
            out[start:start+width*3:3]=part[::-1] if y&1 else part
    return bytes(out),bits.remaining()

def compressed_bitmap(payload,method,declared):
    if method not in (1,2):_fail('variant','Unknown bitmap transport')
    bmp, tail=(unpack_spb if method==1 else unpack_lz)(payload,declared)
    if tail>=8 or bmp[:2]!=b'BM' or not 54<=struct.unpack_from('<I',bmp,2)[0]<=len(bmp):
        _fail('bounds','Bitmap length or compressed extent changed')
    return bmp

def encode_spb(bmp):
    width,height=struct.unpack_from('<ii',bmp,18)
    stride=(width*3+3)&~3
    if not (0<width<=8192 and 0<height<=8192 and len(bmp)-54-stride*height in (0,2)):
        _fail('bounds','Invalid SPB replacement geometry')
    bits=Writer()
    for ch in range(3):
        pixels=bytearray()
        for y in range(height):
            start=54+(height-1-y)*stride+ch
            part=bmp[start:start+width*3:3]
            pixels.extend(part[::-1] if y&1 else part)
        bits.put(8,pixels[0])
        total=len(pixels)
        pixels.extend(bytes([pixels[-1]])*3)
        for pos in range(1,total,4):
            chunk=pixels[pos:pos+4]
            if chunk==bytes([pixels[pos-1]])*4:bits.put(3,0)
            else:
                bits.put(3,6)
                bits.put(32,int.from_bytes(chunk,'big'))
    return struct.pack('>HH',width,height)+bits.finish()

def encode_lz(bmp):
    # Literal packets preserve every byte, including the original palette.
    stream=Writer()
    for sample in bmp: stream.put(9,256+sample)
    return stream.finish()

class NSACompressedBitmapCodec(NSANBZArchiveCodec):
    """Reuse the existing NSA snapshot, streaming planner and append-only writer."""
    codec_id='vn_ponscripter:nsa-spb-lzss'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            _fail('config','Select the explicit plain NSA SPB/LZSS variant')

    def _batch_require(self, member):
        # The host compares unchanged audio during native export.
        # Only the read-only batch path admits these stored members.
        if not member.state.raw_supported:
            self._require_supported(member)

    @staticmethod
    def _require_supported(member):
        record=member.state
        if record.raw_supported and member.name.lower().endswith(('.jpg','.png','.bmp')):return
        if not (record.method in (1,2) and member.name.lower().endswith('.bmp')
                and 0<record.stored<=2*LIMIT and 54<=record.original<=LIMIT):
            _fail('unsupported','Select a stored raster or compressed bitmap')

    def _plain_blocks(self,source,record):
        if record.method==0:
            yield from self._blocks(source,record.offset,record.stored)
            return
        raw=self._read(source,record.offset,record.stored)
        plain=compressed_bitmap(raw,record.method,record.original)
        for start in range(0,len(plain),CHUNK):
            self._check()
            yield plain[start:start+CHUNK]

    def _encoded_blocks(self,stream,length,method,digest):
        if method==0:
            yield from super()._encoded_blocks(stream,length,method,digest)
            return
        if not (method in (1,2) and 54<=length<=LIMIT):
            _fail('bounds','Unknown or oversized bitmap replacement')
        bmp=self._read(stream,0,length)
        digest.update(bmp)
        if _size(stream)!=length or bmp[:2]!=b'BM':
            _fail('conflict','Invalid bitmap replacement')
        out=(encode_spb if method==1 else encode_lz)(bmp)
        if compressed_bitmap(out,method,length)!=bmp:
            _fail('image','Bitmap is not exactly representable in its source method')
        for start in range(0,len(out),CHUNK):
            self._check()
            yield out[start:start+CHUNK]

