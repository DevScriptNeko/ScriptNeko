# SPDX-License-Identifier: GPL-3.0-only
"""Separate exact Unity 2022.3.17 LDR mip carrier and BC-to-RGBA32 editing."""
from dataclasses import dataclass
from struct import pack_into
from scriptneko.sdk import GameAssetError,ImageDocument
from .texture import describe,string
from .serialized import Reader
from .naninovel_texture import NaninovelBlockTexture
from .exact_textures import level_size,MAX_BYTES,MAX_PIXELS
from .bc1 import decode_bc1
from .texture_bc3 import decode_bc3_rgba
from . import bc7
from .freeze import configuration,mapping
from .snapshot import same

UNITY='2022.3.17f1'
VARIANT='investigations-unity2022-lossless-bc-rgba32-v1'


def fail(code,message):raise GameAssetError(code,message)


class InvestigationsTextureLayout:
    @staticmethod
    def describe_texture(prefix,unity_version,size):
        if unity_version!=UNITY:fail('variant','Select the exact Investigations Unity2022 player')
        layout=describe(prefix,UNITY,size,allow_blocks=True,allow_bc7=True,allow_streaming_mipmaps=True)
        if sum(max(1,layout.width>>level)*max(1,layout.height>>level) for level in range(layout.mip_count))>MAX_PIXELS:
            fail('limit','Investigations mip pixels exceed their bounded carrier')
        return layout

    @staticmethod
    def validate_tail(tail):
        if type(tail) is not bytes or len(tail) not in (0,16,19) or any(tail):
            fail('variant','Retain exact Investigations empty native StreamingInfo')


class InvestigationsRawImage(InvestigationsTextureLayout,NaninovelBlockTexture):
    codec_id='vn_unity_container:investigations-ldr-raw'
    variant='investigations-unity2022-ldr-raw-v1'
    unity_version=UNITY
    family='raw'


RAW={'variant':InvestigationsRawImage.variant,'unity_version':UNITY}


@dataclass(frozen=True)
class Fields:
    complete:int
    native_format:int
    inline_count:int


def fields(prefix,layout):
    """Common named fields precede the separately validated 2022 mip-group data."""
    reader=Reader(prefix,0);name=string(reader);reader.take(4);reader.boolean();reader.boolean();reader.align()
    width,height=reader.number('i'),reader.number('i');complete=reader.pos;count=reader.number('i')
    stripped=reader.number('i');native_format=reader.pos;fmt=reader.number('i');mips=reader.number('i')
    if (name,width,height,count,stripped,fmt,mips)!=(layout.name,layout.width,layout.height,layout.byte_count,0,layout.native_format,layout.mip_count):
        fail('metadata','Investigations named fields differ from strict native layout')
    return Fields(complete,native_format,layout.pixel_offset-4)


def promoted_header(prefix,layout):
    positions=fields(prefix,layout)
    count=sum(max(1,layout.width>>level)*max(1,layout.height>>level)*4 for level in range(layout.mip_count))
    if count+len(prefix)>MAX_BYTES:fail('limit','Investigations RGBA32 mip carrier exceeds128MiB')
    output=bytearray(prefix)
    for offset,value in ((positions.complete,count),(positions.native_format,4),(positions.inline_count,count)):
        pack_into('<i',output,offset,value)
    return bytes(output),count,positions


@dataclass(frozen=True)
class Snapshot:
    original_format:int
    inner:ImageDocument


class InvestigationsLosslessImage:
    api_version,version,can_write,parallel_decode=1,'1.0.0',True,True
    codec_id='vn_unity_container:investigations-lossless-rgba32'

    def __init__(self,cancellation=None):self.cancellation=cancellation;self.raw=InvestigationsRawImage(cancellation)

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def validate_config(config):
        try:safe=configuration(config)
        except ValueError as error:raise GameAssetError('config','Invalid Investigations RGBA32 configuration') from error
        if dict(safe)!={'variant':VARIANT,'unity_version':UNITY}:fail('config','Select the exact Investigations Unity2022 lossless variant')

    def carrier(self,original):
        if type(original) is not bytes or not 1<=len(original)<=MAX_BYTES:fail('limit','Native image carrier exceeds its immutable bound')
        layout=InvestigationsTextureLayout.describe_texture(original[:73728],UNITY,len(original))
        if layout.stream_path:fail('package_required','Streamed pixels require the qualified native storage package')
        tail=original[layout.pixel_offset+layout.byte_count:];InvestigationsTextureLayout.validate_tail(tail)
        if layout.native_format not in (10,12,25):return original,layout.native_format
        header,count,_=promoted_header(original[:layout.pixel_offset],layout);parts=[header];cursor=layout.pixel_offset
        for level in range(layout.mip_count):
            self.check();width,height=max(1,layout.width>>level),max(1,layout.height>>level)
            size=level_size(width,height,layout.native_format);body=original[cursor:cursor+size]
            if layout.native_format==10:pixels=decode_bc1(body,width,height,cancellation=self.cancellation)
            elif layout.native_format==12:pixels=decode_bc3_rgba(body,width,height,cancellation=self.cancellation)
            else:pixels=bc7.decode(body,width,height)
            if len(pixels)!=width*height*4:fail('image','Native mip RGBA extent differs from its geometry')
            parts.append(pixels);cursor+=size
        parts.append(tail);result=b''.join(parts)
        if len(result)>MAX_BYTES or len(result)!=len(header)+count+len(tail):fail('limit','RGBA32 carrier exceeds its exact byte extent')
        return result,layout.native_format

    def decode(self,raw,config):
        self.validate_config(config);self.check();carrier,native_format=self.carrier(raw)
        inner=self.raw.decode(carrier,RAW)
        return ImageDocument(self.codec_id,raw,inner.frames,Snapshot(native_format,inner))

    def encode(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id or type(document.raw) is not bytes:
            fail('snapshot','Expected the original Investigations image document')
        original=document.raw;baseline=self.decode(original,config)
        if not same(document,baseline):fail('snapshot','Investigations native snapshot changed')
        try:targets=mapping(replacements,128)
        except ValueError as error:raise GameAssetError('mapping','Invalid native frame replacements') from error
        if not same(document,baseline):fail('snapshot','Native snapshot changed during caller callbacks')
        result=self.raw.encode(baseline.state.inner,targets,RAW)
        if not same(document,baseline):fail('snapshot','Native snapshot changed during pixel encoding')
        if result==baseline.state.inner.raw:return original
        checked=self.decode(result,config);fresh=self.raw.decode(result,RAW)
        if not same(checked.frames,fresh.frames):fail('image','Promoted native view identities changed')
        if not same(document,baseline):fail('snapshot','Native snapshot changed during output validation')
        self.check();return result
