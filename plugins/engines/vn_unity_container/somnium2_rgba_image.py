# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in Unity2020.3.30 BC mip chains promoted to exact native RGBA32.

Native storage/loader qualification is a separate package boundary. Existing
BC palette encoders and raw mask semantics are not changed.
"""
from dataclasses import dataclass
from struct import pack_into
from scriptneko.sdk import GameAssetError,ImageDocument
from .somnium2_complete import Somnium2CompleteLayout,Somnium2AllRaw
from .somnium2_assets import UNITY
from .serialized import Reader
from .texture import string
from .exact_textures import level_size,MAX_BYTES
from .bc1 import decode_bc1
from .texture_bc3 import decode_bc3_rgba
from . import bc7
from .freeze import configuration,mapping
from .snapshot import same

VARIANT='somnium2-unity2020-lossless-bc-rgba32-optin-v1'
RAW={'variant':Somnium2AllRaw.variant,'unity_version':UNITY}


def fail(code,message):raise GameAssetError(code,message)


@dataclass(frozen=True)
class Fields:
    complete:int
    native_format:int
    inline_count:int


def fields(prefix,layout):
    """Named Unity2020.3 fields, with values cross-checked against strict layout."""
    reader=Reader(prefix,0);name=string(reader);reader.take(4);reader.boolean();reader.boolean();reader.align()
    width,height=reader.number('i'),reader.number('i');complete=reader.pos;count=reader.number('i');stripped=reader.number('i');native_format=reader.pos;fmt=reader.number('i');mips=reader.number('i')
    if (name,width,height,count,stripped,fmt,mips)!=(layout.name,layout.width,layout.height,layout.byte_count,0,layout.native_format,layout.mip_count):
        fail('metadata','Unity2020 named texture fields differ from the strict native layout')
    return Fields(complete,native_format,layout.pixel_offset-4)


def promoted_header(prefix,layout,*,field_positions=fields):
    positions=field_positions(prefix,layout)
    count=sum(max(1,layout.width>>m)*max(1,layout.height>>m)*4 for m in range(layout.mip_count))
    if count+len(prefix)>MAX_BYTES:fail('limit','Exact RGBA32 mip-chain carrier exceeds128MiB')
    result=bytearray(prefix)
    pack_into('<i',result,positions.complete,count);pack_into('<i',result,positions.native_format,4);pack_into('<i',result,positions.inline_count,count)
    return bytes(result),count,positions


@dataclass(frozen=True)
class Snapshot:
    original_format:int
    inner:ImageDocument


class Somnium2LosslessRgbaImage:
    api_version,version,can_write,parallel_decode=1,'1.0.0',True,True
    codec_id='vn_unity_container:somnium2-lossless-rgba32'
    variant=VARIANT
    unity_version=UNITY
    layout_type=Somnium2CompleteLayout
    raw_type=Somnium2AllRaw
    field_positions=staticmethod(fields)

    def __init__(self,cancellation=None):self.cancellation=cancellation;self.raw=self.raw_type(cancellation)

    def image_config(self):return {'variant':self.variant,'unity_version':self.unity_version}
    def raw_config(self):return {'variant':self.raw.variant,'unity_version':self.unity_version}

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @classmethod
    def validate_config(cls,config):
        try:safe=configuration(config)
        except ValueError as error:raise GameAssetError('config','Invalid opt-in Somnium2 RGBA32 configuration') from error
        if dict(safe)!={'variant':cls.variant,'unity_version':cls.unity_version}:fail('config','Select the explicit qualified RGBA32 native variant')

    def carrier(self,original):
        if type(original) is not bytes or not 1<=len(original)<=MAX_BYTES:fail('limit','Native texture carrier exceeds its immutable byte budget')
        layout=self.layout_type.describe_texture(original[:73728],self.unity_version,len(original))
        if layout.stream_path:fail('package_required','Streamed textures require the qualified native projection package')
        if layout.native_format not in (1,3,4,5,14,10,12,25):fail('variant','Unknown native LDR texture family')
        tail=original[layout.pixel_offset+layout.byte_count:];self.raw.validate_tail(tail)
        if layout.native_format not in (10,12,25):return original,layout.native_format
        prefix=original[:layout.pixel_offset];header,count,_=promoted_header(prefix,layout,field_positions=self.field_positions);parts=[header];cursor=layout.pixel_offset
        for level in range(layout.mip_count):
            self.check();w,h=max(1,layout.width>>level),max(1,layout.height>>level);size=level_size(w,h,layout.native_format);body=original[cursor:cursor+size]
            if layout.native_format==10:pixels=decode_bc1(body,w,h,cancellation=self.cancellation)
            elif layout.native_format==12:pixels=decode_bc3_rgba(body,w,h,cancellation=self.cancellation)
            else:pixels=bc7.decode(body,w,h)
            if len(pixels)!=w*h*4:fail('image','A decoded native mip has unexpected RGBA dimensions')
            parts.append(pixels);cursor+=size
        parts.append(tail);result=b''.join(parts)
        if len(result)>MAX_BYTES or len(result)!=len(header)+count+len(tail):fail('limit','Complete RGBA32 carrier exceeds its byte budget')
        return result,layout.native_format

    def decode(self,raw,config):
        self.validate_config(config);self.check();carrier,native_format=self.carrier(raw);inner=self.raw.decode(carrier,self.raw_config())
        return ImageDocument(self.codec_id,raw,inner.frames,Snapshot(native_format,inner))

    def encode(self,document,replacements,config):
        if type(document) is not ImageDocument or document.codec_id!=self.codec_id or type(document.raw) is not bytes:fail('snapshot','Expected the original opt-in native texture document')
        original=document.raw;baseline=self.decode(original,self.image_config())
        if not same(document,baseline):fail('snapshot','Opt-in native texture snapshot changed')
        self.validate_config(config)
        try:targets=mapping(replacements,128)
        except ValueError as error:raise GameAssetError('mapping','Invalid opt-in texture frame targets') from error
        if not same(document,baseline):fail('snapshot','Opt-in native texture changed during caller callbacks')
        result=self.raw.encode(baseline.state.inner,targets,self.raw_config())
        if result==baseline.state.inner.raw:return original
        # The raw codec checks every selected/unselected mip/tile pixel. The
        # carrier's public identities must also survive a new format4 parse.
        after=self.decode(result,self.image_config())
        native=self.raw.decode(result,self.raw_config())
        if not same(after.frames,native.frames):fail('image','RGBA32 promotion changed native view identities')
        if not same(document,baseline):fail('snapshot','Opt-in native texture changed during caller callbacks')
        self.check();return result
