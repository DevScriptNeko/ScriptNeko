# SPDX-License-Identifier: GPL-3.0-only
"""Independent exact Windows 2022.3.17 packed16 metadata/pixel projection.

This module does not widen the shared Texture2D format registry. Native Windows
little-endian channel packing follows the public format definitions, checked
against AssetStudio d158e864 (MIT); no upstream implementation is copied.
"""
from struct import iter_unpack
from .serialized import Reader
from .texture import Layout,string
from .exact_textures import MAX_BYTES,MAX_PIXELS
from .investigations_rgba_image import UNITY,fail,InvestigationsLosslessImage,promoted_header,InvestigationsTextureLayout
from .freeze import configuration

VARIANT='investigations-unity2022-packed16-lossless-rgba32-v1'


def describe_packed16(prefix,unity_version,object_size):
    if unity_version!=UNITY:fail('variant','Exact Investigations Unity2022 version required')
    reader=Reader(prefix,0);name=string(reader);reader.take(4)
    reader.boolean();reader.boolean();reader.align()
    width,height,complete=(reader.number('i') for _ in range(3))
    stripped=reader.number('i');native_format=reader.number('i');mips=reader.number('i')
    reader.boolean()
    if reader.boolean():fail('variant','Preprocessed packed16 pixels remain opaque')
    reader.boolean();reader.align()
    if string(reader):fail('variant','Packed16 mip-limit groups remain opaque')
    reader.boolean();reader.align();reader.take(4)
    images,dimension=reader.number('i'),reader.number('i');reader.take(32)
    if reader.count(65536):fail('variant','Platform-specific packed16 data remains opaque')
    reader.align();inline=reader.count(MAX_BYTES);pixel_offset=reader.pos
    if (native_format not in (2,7) or not 1<=width<=8192 or not 1<=height<=8192
            or images!=1 or dimension!=2 or stripped or not 1<=mips<=max(width,height).bit_length()):
        fail('variant','Only exact single-image Windows ARGB4444/RGB565 layouts are admitted')
    pixels=sum(max(1,width>>level)*max(1,height>>level) for level in range(mips))
    expected=pixels*2
    if pixels>MAX_PIXELS or expected>MAX_BYTES or complete!=expected:fail('bounds','Packed16 mip extent differs from metadata')
    offset,path=0,''
    if inline:
        if inline!=expected or pixel_offset+inline>object_size:fail('bounds','Packed16 inline extent exceeds its native object')
    else:
        offset=reader.number('Q');count=reader.number('I');path=string(reader,4096)
        if count!=expected or not path or offset>16*1024**3 or reader.pos>object_size:
            fail('bounds','Packed16 resource extent differs from its bounded metadata')
    return Layout(UNITY,name,width,height,native_format,mips,expected,pixel_offset,offset,path,reader.pos,prefix[:pixel_offset])


def rgba_packed16(raw,native_format):
    if type(raw) is not bytes or len(raw)%2 or native_format not in (2,7):fail('image','Expected whole little-endian packed16 pixels')
    out=bytearray(len(raw)*2)
    for index,(word,) in enumerate(iter_unpack('<H',raw)):
        if native_format==2:
            channels=tuple(((word>>shift)&15)*17 for shift in (8,4,0,12))
        else:
            red=(word>>11)&31;green=(word>>5)&63;blue=word&31
            channels=((red<<3)|(red>>2),(green<<2)|(green>>4),(blue<<3)|(blue>>2),255)
        out[index*4:index*4+4]=bytes(channels)
    return bytes(out)


class InvestigationsPacked16Image(InvestigationsLosslessImage):
    codec_id='vn_unity_container:investigations-packed16-rgba32'

    @staticmethod
    def validate_config(config):
        from scriptneko.sdk import GameAssetError
        try:safe=configuration(config)
        except ValueError as error:raise GameAssetError('config','Invalid exact packed16 configuration') from error
        if dict(safe)!={'variant':VARIANT,'unity_version':UNITY}:fail('config','Select the exact Investigations packed16 variant')

    def carrier(self,original):
        if type(original) is not bytes or not 1<=len(original)<=MAX_BYTES:fail('limit','Packed16 carrier exceeds its immutable bound')
        reader=Reader(original[:73728],0);string(reader);reader.take(4);reader.boolean();reader.boolean();reader.align();reader.take(16)
        native_format=reader.number('i')
        if native_format==4:return super().carrier(original)
        layout=describe_packed16(original[:73728],UNITY,len(original))
        if layout.stream_path:fail('package_required','Packed16 streaming requires the qualified native package')
        tail=original[layout.pixel_offset+layout.byte_count:];InvestigationsTextureLayout.validate_tail(tail)
        header,count,_=promoted_header(original[:layout.pixel_offset],layout)
        pixels=rgba_packed16(original[layout.pixel_offset:layout.pixel_offset+layout.byte_count],layout.native_format)
        if len(pixels)!=count:fail('bounds','Expanded packed16 pixels differ from their geometry')
        return header+pixels+tail,layout.native_format
