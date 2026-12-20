# SPDX-License-Identifier: GPL-3.0-only
"""Separate packed16-to-RGBA32 native writer; legacy format policy unchanged."""
from struct import pack_into
from .serialized import Reader
from .texture import string
from .investigations_storage import InvestigationsPhysical,InvestigationsTextureBundle
from .investigations_rgba_image import InvestigationsTextureLayout,UNITY,fail
from .investigations_packed16 import describe_packed16


class InvestigationsExtendedPhysical(InvestigationsPhysical):
    codec_id='vn_unity_container:investigations-private-packed16-physical'

    @staticmethod
    def describe_texture(prefix,unity_version,size):
        if unity_version!=UNITY:fail('variant','Exact Investigations player required')
        reader=Reader(prefix,0);string(reader);reader.take(4);reader.boolean();reader.boolean();reader.align();reader.take(16)
        native_format=reader.number('i')
        return (describe_packed16(prefix,unity_version,size) if native_format in (2,7)
                else InvestigationsTextureLayout.describe_texture(prefix,unity_version,size))

    def replacement_layout(self,entry,raw,unity):
        source=entry.layout
        if source.native_format not in (2,7):return super().replacement_layout(entry,raw,unity)
        target=self.describe_texture(raw[:73728],unity,len(raw))
        if target.stream_path:fail('metadata','Replacement must be the inline packed16 projection')
        if (target.width,target.height,target.mip_count)!=(source.width,source.height,source.mip_count):
            fail('geometry','Packed16 native mip geometry cannot change')
        if target.native_format not in (source.native_format,4):fail('variant','Only packed16-to-RGBA32 storage changes are qualified')
        positions=self.field_positions(entry.prefix,source);expected=bytearray(entry.prefix)
        for offset,value in ((positions.complete,target.byte_count),(positions.native_format,target.native_format),(positions.inline_count,target.byte_count)):
            pack_into('<i',expected,offset,value)
        if (target.pixel_offset!=len(expected) or raw[:target.pixel_offset]!=bytes(expected)
                or raw[target.pixel_offset+target.byte_count:]!=entry.tail):
            fail('metadata','Native packed16 descriptor changed outside qualified format/count fields')
        return target,positions


class InvestigationsExtendedBundle(InvestigationsTextureBundle):
    codec_id='vn_unity_container:investigations-private-packed16-bundle'
    variant='investigations-unity2022-packed16-rgba-append-private-v1'
    writer_type=InvestigationsExtendedPhysical
