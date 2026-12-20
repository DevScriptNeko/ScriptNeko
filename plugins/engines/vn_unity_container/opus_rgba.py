# SPDX-License-Identifier: GPL-3.0-only
"""Private scoped Opus 2020.3.35 layout and lossless native colour route.

Crunch remains unchanged on no-op; edited Crunch pixels become ordinary RGBA32.
No CRN quantizer, game code or alternate protection transform is used.
"""
from dataclasses import replace,fields as dataclass_fields
from struct import pack_into
from scriptneko.sdk import GameAssetError
from .serialized import Reader
from .texture import describe,string,MAX_BYTES
from .somnium2_rgba_image import Somnium2LosslessRgbaImage,fields,promoted_header
from .somnium2_large import Somnium2LargeRaw
from .rgba_promotion_package import RgbaPhysicalPackage
from .rgba_promotion_bundle import RgbaTextureBundle
from .rgba_promotion_storage import AppendUnityFSStorage
from .texture_bc3 import decode_bc3_rgba
from .bc1 import decode_bc1 as decode_bc1_rgba
from .investigations_packed16 import rgba_packed16
from .opus_private_serialized import OpusPrivateSerialized,PrivateSnapshot
from .native_crunch import unpack

UNITY='2020.3.35f1'


def fail(code,message):raise GameAssetError(code,message)


class OpusLayout:
    @staticmethod
    def describe_texture(prefix,unity_version,size):
        if unity_version!=UNITY:fail('variant','Select the reviewed Opus Unity2020.3.35 source')
        reader=Reader(prefix,0);string(reader);reader.take(4);reader.boolean();reader.boolean();reader.align()
        width,height=reader.number('i'),reader.number('i');complete_pos=reader.pos;complete=reader.number('i');reader.number('i');format_pos=reader.pos;fmt=reader.number('i');mips=reader.number('i')
        if fmt not in(2,28,29):return describe(prefix,unity_version,size,allow_blocks=True,allow_bc7=True,allow_streaming_mipmaps=True)
        if not 1<=width<=8192 or not 1<=height<=8192 or not 1<=mips<=max(width,height).bit_length() or not 1<=complete<=MAX_BYTES:fail('limit','Bounded native packed/Crunch geometry required')
        reader.boolean();reader.boolean();reader.boolean();reader.boolean();reader.align();reader.take(4+8+32)
        if reader.count(65536):fail('variant','Preprocessed platform data remains outside the Opus Crunch route')
        reader.align();inline_pos=reader.pos;inline=reader.count(MAX_BYTES);pixel_offset=reader.pos
        expanded=sum(max(1,width>>m)*max(1,height>>m)*4 for m in range(mips))
        if fmt==2 and complete!=expanded//2:fail('bounds','Native ARGB4444 mip bytes differ from geometry')
        if expanded+pixel_offset>MAX_BYTES:fail('limit','Expanded Opus Crunch carrier exceeds128MiB')
        normalized=bytearray(prefix);pack_into('<i',normalized,complete_pos,expanded);pack_into('<i',normalized,format_pos,4)
        if inline:
            if inline!=complete or pixel_offset+inline>size:fail('bounds','Native Crunch inline range differs from its descriptor')
            pack_into('<i',normalized,inline_pos,expanded);virtual_size=size-complete+expanded
        else:
            reader.number('Q');count=reader.number('I');path=string(reader,4096)
            if count!=complete or not path or reader.pos>size:fail('bounds','Native Crunch stream has no exact payload range')
            pack_into('<I',normalized,pixel_offset+8,expanded);virtual_size=size
        # Reuse the full known2020 field validation on a temporary metadata
        # projection. Only the returned layout retains ORIGINAL CRN identity,
        # byte count and prefix; this does not relabel the source payload.
        layout=describe(bytes(normalized),unity_version,virtual_size,allow_streaming_mipmaps=True)
        return replace(layout,native_format=fmt,byte_count=complete,prefix=prefix[:pixel_offset])


class OpusRaw(OpusLayout,Somnium2LargeRaw):
    unity_version=UNITY
    variant='opus-unity2020-native-raw-views-v1'

    @staticmethod
    def validate_tail(tail):
        if tail and (len(tail) not in (16,19) or any(tail)):
            fail('metadata','Expected the reviewed zero native inline suffix')


class OpusRgbaImage(Somnium2LosslessRgbaImage):
    codec_id='vn_unity_container:opus-lossless-rgba32'
    unity_version=UNITY
    variant='opus-unity2020-lossless-native-rgba-optin-v1'
    layout_type=OpusLayout
    raw_type=OpusRaw

    def carrier(self,original):
        if type(original) is not bytes or not 1<=len(original)<=MAX_BYTES:fail('limit','Bounded immutable native Opus texture required')
        layout=self.layout_type.describe_texture(original[:73728],UNITY,len(original))
        if layout.native_format not in(2,28,29):return super().carrier(original)
        if layout.stream_path:fail('package_required','Streamed Crunch requires the reviewed native package')
        tail=original[layout.pixel_offset+layout.byte_count:];self.raw.validate_tail(tail)
        payload=original[layout.pixel_offset:layout.pixel_offset+layout.byte_count]
        header,count,_=promoted_header(original[:layout.pixel_offset],layout,field_positions=self.field_positions);parts=[header]
        if layout.native_format==2:
            parts.append(rgba_packed16(payload,2))
        else:
            info,levels=unpack(payload)
            if (info.width,info.height,info.levels,info.native_format)!=(layout.width,layout.height,layout.mip_count,layout.native_format):
                fail('metadata','Native Crunch header differs from Texture2D geometry')
            for level,body in enumerate(levels):
                self.check();width,height=max(1,layout.width>>level),max(1,layout.height>>level)
                block=8 if layout.native_format==28 else 16
                if len(body)!=((width+3)//4)*((height+3)//4)*block:fail('image','Native Crunch mip block extent changed')
                decoder=decode_bc1_rgba if layout.native_format==28 else decode_bc3_rgba
                parts.append(decoder(body,width,height,cancellation=self.cancellation))
        parts.append(tail);result=b''.join(parts)
        if len(result)!=len(header)+count+len(tail) or len(result)>MAX_BYTES:fail('limit','Expanded native Crunch carrier exceeds its exact bound')
        return result,layout.native_format


class OpusPhysical(OpusLayout,RgbaPhysicalPackage):
    codec_id='vn_unity_container:private-opus-rgba-physical'
    unity_versions=(UNITY,)

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.serialized=OpusPrivateSerialized(cancellation)

    def inline_tail(self,source,offset,count):
        if count not in(0,16,19):return None
        tail=self.serialized.read(source,offset,count)
        return None if any(tail) else tail

    def replacement_layout(self,entry,raw,unity):
        if entry.layout.native_format not in(2,28,29):return super().replacement_layout(entry,raw,unity)
        source=entry.layout;target=self.describe_texture(raw[:73728],unity,len(raw))
        if target.stream_path or target.native_format not in(source.native_format,4):fail('variant','Native Crunch edits use the approved RGBA32 carrier')
        if (source.width,source.height,source.mip_count)!=(target.width,target.height,target.mip_count):fail('geometry','Native Crunch dimensions and mip chain cannot change')
        positions=self.field_positions(entry.prefix,source);expected=bytearray(entry.prefix)
        for at,value in ((positions.complete,target.byte_count),(positions.native_format,target.native_format),(positions.inline_count,target.byte_count)):pack_into('<i',expected,at,value)
        if target.pixel_offset!=len(expected) or raw[:target.pixel_offset]!=bytes(expected) or raw[target.pixel_offset+target.byte_count:]!=entry.tail:fail('metadata','Native Crunch descriptor fields outside reviewed counts/format changed')
        return target,positions

    def validate_payload_replacement(self,entry,original,raw,target):
        if entry.layout.native_format in(2,28,29) and target.native_format==entry.layout.native_format and raw!=original:fail('variant','Changed Crunch payloads must use the lossless RGBA32 projection')


class OpusStorage(AppendUnityFSStorage):
    qualified_unity_version=UNITY
    scope_formats=(7,)
    scope_flags=(0x243,)


class OpusBundle(RgbaTextureBundle):
    codec_id='vn_unity_container:private-opus-rgba-bundle'
    variant='opus-unity2020-scoped-rgba-append-v1'
    storage_type=OpusStorage
    writer_type=OpusPhysical

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self._proof_schema[PrivateSnapshot]=(15,tuple(f.name for f in dataclass_fields(PrivateSnapshot)))
