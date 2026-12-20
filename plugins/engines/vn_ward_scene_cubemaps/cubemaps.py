# SPDX-License-Identifier: GPL-3.0-only
"""Detached Ward Unity 5.6 cubemap projections for two stock material assets."""

from collections.abc import Mapping
from hashlib import sha256
from pathlib import PurePosixPath
from struct import unpack_from

from plugins.vn_unity_container.bc1 import decode_bc1, encode_bc1
from plugins.vn_unity_container.exact_textures import level_size
from plugins.vn_unity_container.freeze import configuration as capture_configuration, mapping as capture_mapping
from plugins.vn_unity_container.grasshopper_native import GrasshopperWardScenePackage, fail
from plugins.vn_unity_container.texture import Layout, native as pack_raw, rgba as unpack_raw
from plugins.vn_unity_container.texture_package import TextureRecord
from scriptneko.sdk import ArchiveIndex, ArchiveMember, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


PACKAGE = 'vn_ward_scene_cubemaps:ward-static-art-cubemaps'
IMAGE = 'vn_ward_scene_cubemaps:ward-static-art-cubemap-image'
VARIANT = 'grasshopper-unity56-ward-stock-material-cubemaps-v1'
UNITY = '5.6.4p4'
STREAM_OFFSET_FIELD = 72
SLOTS = {
    'sharedassets51.assets': (48, 'sky_cube', 1024, 10, '4af8c322339b38d86aa44381e5c39477330b099bb568076cc679b9461934cb25'),
    'sharedassets102.assets': (39, 'ToonLit', 64, 3, 'e09e678b617a5f8ccbb82d543448cf5b5e2a173f41122bba261811ea9cb0c927'),
}
MARKER = b'ScriptNeko-Ward-cubemap-v1\x00'


def fail_geometry(detail):
    fail('geometry', detail)


def levels(width, fmt):
    for level in range(width.bit_length()):
        edge = width >> level
        yield edge,level_size(edge,edge,fmt)


def surfaces(width, fmt):
    offset = len(MARKER)
    for face in range(6):
        for level,(edge,size) in enumerate(levels(width,fmt)):
            yield f'face-{face}-mip-{level:02d}',edge,offset,size
            offset += size


def pixel_bytes(width,fmt):
    return 6 * sum(size for _,size in levels(width,fmt))


class WardCubemapImage:
    codec_id = IMAGE
    api_version = 1
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config)!={'variant','asset'} or config['variant']!=VARIANT:
            fail('config','Select an exact Ward material cubemap')
        if type(config['asset']) is not str or config['asset'] not in SLOTS:
            fail('config','Unknown Ward material cubemap')

    def decode(self, raw, config):
        self.validate_config(config)
        _,_,width,fmt,_ = SLOTS[config['asset']]
        if type(raw) is not bytes or not raw.startswith(MARKER) or len(raw)!=len(MARKER)+pixel_bytes(width,fmt):
            fail_geometry('Projected Ward cubemap has an incorrect extent')
        frames = []
        for key,edge,offset,size in surfaces(width,fmt):
            block = raw[offset:offset+size]
            pixels = decode_bc1(block,edge,edge) if fmt==10 else unpack_raw(block,fmt)
            frames.append(ImageFrame(key,encode_rgba_png(edge,edge,pixels),edge,edge))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self, document, replacements, config):
        if (type(document) is not ImageDocument or not isinstance(replacements, Mapping)
                or self.decode(document.raw,config)!=document):
            fail('snapshot','Expected the original projected Ward cubemap')
        _,_,width,fmt,_ = SLOTS[config['asset']]
        known = {key:(edge,offset,size) for key,edge,offset,size in surfaces(width,fmt)}
        if set(replacements)-known.keys():
            fail('unknown_frame','Unknown Ward cubemap face or mip')
        output = bytearray(document.raw)
        for key,png in replacements.items():
            edge,offset,size = known[key]
            w,h,pixels = decode_png_rgba(png)
            if (w,h)!=(edge,edge):
                fail_geometry('Ward cubemap faces must keep their exact dimensions')
            old = document.raw[offset:offset+size]
            new = encode_bc1(old,edge,edge,pixels) if fmt==10 else pack_raw(pixels,fmt)
            if len(new)!=size:
                fail_geometry('Ward cubemap replacement changes the encoded mip footprint')
            output[offset:offset+size] = new
        return bytes(output)


class WardSceneWithCubemap(GrasshopperWardScenePackage):
    codec_id = PACKAGE
    variant = VARIANT

    @classmethod
    def validate_config(cls, config):
        super().validate_config(config)
        if config['asset_file'] not in {f'The25thWard_Data/{name}' for name in SLOTS}:
            fail('config','Select one of the two qualified Ward scene material carriers')

    def inspect(self, sources, config, *, context):
        try:
            config = capture_configuration(config)
            sources = capture_mapping(sources,17)
        except ValueError as error:
            fail('mapping',f'Ward cubemap streams could not be captured: {error}')
        base = super().inspect(sources,config,context=context)
        asset = config['asset_file']
        identity,name,width,fmt,digest = SLOTS[PurePosixPath(asset).name]
        resource, = config['resource_files']
        matches = [member for member in base.state.asset_index.members if member.state.path_id==identity]
        if len(matches)!=1 or matches[0].state.class_id!=89 or matches[0].size!=188:
            fail('lineage','Ward material cubemap native identity does not match the confirmed edition')
        member = matches[0]
        start = base.state.asset_index.state.data_offset + member.state.relative_offset
        raw = self.serialized.read(sources[asset],start,member.size)
        if sha256(raw[:STREAM_OFFSET_FIELD]+raw[STREAM_OFFSET_FIELD+4:]).hexdigest()!=digest:
            fail('lineage','Ward cubemap native descriptor changed outside its relocatable field')
        offset,count = unpack_from('<II',raw,STREAM_OFFSET_FIELD)
        resource_extent, = (size for file,size,_ in base.state.files if file==resource)
        if count!=pixel_bytes(width,fmt) or offset>resource_extent-count:
            fail('bounds','Ward cubemap extends beyond its declared sidecar')
        layout = Layout(UNITY,name,width,width,fmt,width.bit_length(),count,STREAM_OFFSET_FIELD,offset,
                        PurePosixPath(resource).name,len(raw),raw[:STREAM_OFFSET_FIELD])
        entry = TextureRecord(member.key,layout,resource,offset,MARKER,b'')
        cube = ArchiveMember(member.key,f'class-89/path-p{identity}.ward-cubemap',len(MARKER)+count,entry)
        return ArchiveIndex(self.codec_id,(*base.members,cube),base.state)
