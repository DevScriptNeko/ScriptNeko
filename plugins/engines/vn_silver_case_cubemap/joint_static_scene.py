# SPDX-License-Identifier: GPL-3.0-only
"""Read exact Silver Case scenes and canonical mixed Texture2D/cubemap exports."""

from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
from struct import pack, pack_into, unpack_from

from .cubemap_images import MARKER, views
from .cubemap_package import CUBES, STOCK, STOCK_EXTENTS, UNITY, SilverMaterialScenePackage
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.grasshopper_native import GrasshopperScenePackage, fail
from plugins.vn_unity_container.texture import Layout
from plugins.vn_unity_container.texture_package import TextureRecord
from scriptneko.sdk import ArchiveIndex, ArchiveMember


PACKAGE = 'vn_silver_case_cubemap:silver-unity54-mixed-static-scenes'
VARIANT = 'silver-unity54-stock-mixed-static-scenes-v1'
MAX_APPEND = 257 * 1024**2
from .joint_scene_stock import STOCK_TEXTURES


class SilverJointScenePackage(SilverMaterialScenePackage):
    codec_id = PACKAGE
    variant = VARIANT
    stock_hashes = STOCK
    stock_extents = STOCK_EXTENTS
    stock_textures = STOCK_TEXTURES
    stock_cubes = CUBES

    def extra_members(self,sources,base,filename,stock_asset):
        return (),{}

    def descriptor(self, source, table, record):
        return self.serialized.read(source, table.state.data_offset + record.relative_offset, record.size)

    def validate_appends(self, file, start, end, rows, align):
        for offset, length in sorted(rows):
            gap = offset - start
            if not (0 <= gap < align and offset % align == 0) or any(self.serialized.read(file, start, gap)):
                fail('lineage', 'Silver Case export contains an unexpected range or native padding')
            start = offset + length
        if start != end:
            fail('lineage', 'Silver Case export contains unrelated appended data')

    def verify_texture(self, asset, table, previous, native, member, old_side):
        old_at, stock_size = previous
        if stock_size != native.size:
            fail('lineage', 'Silver Case Texture2D changes must retain native object size')
        original = self.serialized.read(asset, table.state.data_offset + old_at, stock_size)
        revised = self.descriptor(asset, table, native)
        layout = member.state.layout
        offset = layout.pixel_offset
        if layout.stream_path:
            if (layout.stream_offset < old_side or original[:offset] != revised[:offset]
                    or original[offset+4:] != revised[offset+4:]):
                fail('lineage', 'Silver Case streamed Texture2D descriptor differs outside its relocated offset')
            return layout.stream_offset, layout.byte_count
        pixel_end = offset + layout.byte_count
        if original[:offset] != revised[:offset] or original[pixel_end:] != revised[pixel_end:]:
            fail('lineage', 'Silver Case inline Texture2D descriptor changed outside its pixel payload')
        return None

    def cube_projection(self, sources, table, member, cube, resource, exact_stock, previous, old_asset, old_side):
        native = member.state
        if native.class_id != 89 or native.size != cube.object_size:
            fail('lineage', 'Silver Case material cubemap identity differs from verified stock')
        resource_name = PurePosixPath(resource).name.encode('ascii')
        descriptor = self.descriptor(sources[0], table, native)
        field = cube.offset_field
        offset, = unpack_from('<I', descriptor, field)
        canonical = descriptor[:field] + pack('<I', cube.offset) + descriptor[field+4:]
        if (sha256(canonical).hexdigest() != cube.descriptor_sha256
                or not descriptor[field+4:].startswith(pack('<II',cube.length,len(resource_name)) + resource_name)):
            fail('lineage', 'Silver Case cubemap descriptor or resource reference differs')
        _, end, count, _ = tuple(views(cube.image_config))[-1]
        if end+count != len(MARKER)+cube.length:
            fail('bounds', 'Silver Case cubemap geometry differs from verified stock')
        if native.relative_offset == previous:
            if offset != cube.offset or self.digest_range(sources[1],offset,cube.length) != cube.payload_sha256:
                fail('lineage', 'Silver Case original cubemap pixels or resource offset differ')
        elif exact_stock or table.state.data_offset+native.relative_offset < old_asset or offset < old_side:
            fail('lineage', 'Silver Case changed cubemap is outside the canonical appended areas')
        layout = Layout(UNITY,cube.member_name,cube.width,cube.width,cube.format,cube.mips,
                        cube.length,field,offset,resource_name.decode('ascii'),member.size,descriptor[:field])
        state = TextureRecord(member.key,layout,resource,offset,MARKER,b'')
        return ArchiveMember(member.key,cube.member_name,len(MARKER)+cube.length,state)

    def inspect(self, sources, config, *, context):
        try:
            config = configuration(config)
            sources = mapping(sources,2)
        except ValueError as error:
            fail('mapping',f'Joint Silver Case scene inputs could not be captured: {error}')
        base = GrasshopperScenePackage.inspect(self,sources,config,context=context)
        asset = config['asset_file']
        resource, = config['resource_files']
        filename = PurePosixPath(asset).name
        files = {path:(size,digest.hex()) for path,size,digest in base.state.files}
        exact_stock = (files[asset][1],files[resource][1]) == self.stock_hashes[filename]
        old_asset,old_side,cube_offsets = self.stock_extents[filename]
        current_asset,current_side = files[asset][0],files[resource][0]
        if (current_asset < old_asset or current_side < old_side
                or current_asset-old_asset+current_side-old_side > MAX_APPEND):
            fail('lineage','Silver Case scene is outside its original and canonical append bounds')
        table = base.state.asset_index
        native = {member.state.path_id:member for member in table.members}
        records = {member.key:member for member in base.members}
        stock_textures = self.stock_textures[filename]
        if {str(member.state.path_id) for member in native.values() if member.key in records} != stock_textures.keys():
            fail('lineage','Silver Case Texture2D registry differs from the verified original scene')
        cubes = []
        appended_assets,appended_resources = [],[]
        normalized_prefix = bytearray(table.state.prefix)
        pack_into('>I',normalized_prefix,4,old_asset)
        extra,offsets = self.extra_members(sources,base,filename,old_asset)
        for cube in self.stock_cubes[filename]:
            if cube.path_id not in native:
                fail('lineage','Verified Silver Case material cubemap is missing')
            member = native[cube.path_id]
            view = self.cube_projection((sources[asset],sources[resource]),table,member,cube,resource,
                                        exact_stock,cube_offsets[cube.path_id],old_asset,old_side)
            if view.state.pixel_offset + cube.length > current_side:
                fail('bounds','Silver Case cubemap exceeds its declared resource sidecar')
            cubes.append(view)
            offsets[cube.path_id] = (cube_offsets[cube.path_id],cube.object_size)
            if member.state.relative_offset != cube_offsets[cube.path_id]:
                appended_resources.append((view.state.pixel_offset,cube.length))
        for path_id,(relative,stock_size) in stock_textures.items():
            member = native[int(path_id)]
            if member.state.relative_offset == relative:
                continue
            if table.state.data_offset+member.state.relative_offset < old_asset:
                fail('lineage','Silver Case changed Texture2D is not a canonical append')
            offset = self.verify_texture(sources[asset],table,(relative,stock_size),member.state,records[member.key],old_side)
            if offset is not None:
                appended_resources.append(offset)
            offsets[int(path_id)] = (relative,stock_size)
        for path_id,(relative,stock_size) in offsets.items():
            record = native[path_id].state
            if (record.relative_offset,record.size)!=(relative,stock_size):
                pack_into('<I',normalized_prefix,record.offset_field,relative)
                pack_into('<I',normalized_prefix,record.size_field,stock_size)
                appended_assets.append((table.state.data_offset+record.relative_offset,record.size))
        if not exact_stock:
            if not appended_assets:
                fail('lineage','Silver Case scene differs from stock without any qualified changes')
            self.validate_appends(sources[asset],old_asset,current_asset,appended_assets,8)
            self.validate_appends(sources[resource],old_side,current_side,appended_resources,4)
            prefix_hash = self.digest_range(sources[asset],table.state.data_offset,
                                           old_asset-table.state.data_offset,sha256(normalized_prefix))
            if (prefix_hash != self.stock_hashes[filename][0]
                    or self.digest_range(sources[resource],0,old_side) != self.stock_hashes[filename][1]):
                fail('lineage','Silver Case export changed data in the verified original scene body')
        return ArchiveIndex(self.codec_id,(*base.members,*cubes,*extra),base.state)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.checked(sources,index,config,context)
        asset,side = config['asset_file'],config['resource_files'][0]
        files = {name:digest.hex() for name,_,digest in fresh.state.files}
        if (files[asset],files[side]) != self.stock_hashes[PurePosixPath(asset).name]:
            fail('lineage','Silver Case scene rebuilding requires exact original stock files')
        return GrasshopperScenePackage.rebuild(self,sources,fresh,replacements,outputs,config,context=context)
