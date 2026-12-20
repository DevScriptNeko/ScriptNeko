"""Exact native Crunch payloads in WILL's ordinary Unity 2017 bundles.

Original resource bytes remain a prefix. Changed CRN data is appended and only
the native image-size/stream offset/stream size fields change.
SPDX-License-Identifier: GPL-3.0-only
"""
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
import struct
from tempfile import SpooledTemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .native_crunch import inspect as inspect_crunch, MAX_BYTES
from .offset_archive import OffsetArchive
from .serialized import Reader
from .texture import Layout, string
from .texture_package import TextureRecord
from .will_archive import WillPhysical, WillLeafArchive, UNITY

VARIANT = 'will-unity2017-plain-offset-crunch-v1'


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Descriptor:
    layout: Layout
    complete_field: int


def describe(raw, size):
    reader = Reader(raw, 0)
    name = string(reader)
    reader.take(4)
    reader.boolean()
    reader.align()
    width, height, complete = (reader.number('i') for _ in range(3))
    complete_field = reader.pos-4
    native_format, mips = reader.number('i'), reader.number('i')
    reader.boolean()
    reader.align()
    images, dimension = reader.number('i'), reader.number('i')
    reader.take(32)
    inline = reader.count(MAX_BYTES)
    offset_field = reader.pos
    if (native_format not in (28,29) or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or not 1 <= mips <= max(width,height).bit_length() or images != 1 or dimension != 2
            or not 64 <= complete <= MAX_BYTES or inline != 0):
        fail('variant', 'Select the qualified streamed WILL Crunch Texture2D layout')
    offset, count = reader.number('I'), reader.number('I')
    path = string(reader, 4096)
    if count != complete or not path or not 0 <= size-reader.pos <= 7:
        fail('metadata', 'WILL Crunch descriptor does not have exact streamed bounds')
    if size > len(raw) or any(raw[reader.pos:size]):
        fail('metadata', 'Unknown WILL Crunch descriptor suffix')
    layout = Layout(UNITY,name,width,height,native_format,mips,count,offset_field,
                    offset,path,reader.pos,raw[:offset_field])
    return Descriptor(layout,complete_field)


class WillCrunchPhysical(WillPhysical):
    codec_id = 'vn_unity_container:will-crunch-physical-objects'

    @classmethod
    def validate_config(cls,config):
        super().validate_config(config)
        if config['unity_version'] != UNITY:
            fail('config', 'Select the exact WILL Unity 2017.4.5f1 physical layout')

    def inspect(self, sources, config, *, context):
        params = dict(configuration(config))
        sources = mapping(sources,17)
        original = super().inspect(sources,params,context=context)
        asset = sources[params['asset_file']]
        native = original.state.asset_index
        resource_names = {PurePosixPath(name).name:name for name in params['resource_files']}
        members = list(original.members)
        for item in native.members:
            if item.state.class_id != 28 or not 80 <= item.size <= 16384:
                continue
            position = native.state.data_offset+item.state.relative_offset
            raw = self.serialized.read(asset,position,item.size)
            reader = Reader(raw,0)
            string(reader);reader.take(8+12)
            if reader.number('i') not in (28,29):
                continue
            descriptor = describe(raw,item.size)
            layout = descriptor.layout
            aliases = params.get('resource_aliases',{})
            path = PurePosixPath(layout.stream_path)
            if layout.stream_path in aliases:
                resource = aliases[layout.stream_path]
            elif (not path.is_absolute() and '..' not in path.parts and ':' not in layout.stream_path
                    and '\\' not in layout.stream_path and path.name in resource_names):
                resource = resource_names[path.name]
            else:
                fail('sources', 'WILL Crunch stream must select an explicitly supplied native resource')
            if resource not in params['resource_files'] or layout.stream_offset+layout.byte_count > _size(sources[resource]):
                fail('bounds', 'WILL Crunch payload exceeds its native resource bounds')
            payload = self.serialized.read(sources[resource],layout.stream_offset,layout.byte_count)
            info = inspect_crunch(payload)
            if (info.width,info.height,info.levels,info.native_format) != (
                    layout.width,layout.height,layout.mip_count,layout.native_format):
                fail('metadata', 'WILL native Crunch geometry differs from Texture2D metadata')
            record = TextureRecord(item.key,layout,resource,layout.stream_offset,b'',b'')
            members.append(ArchiveMember(item.key,item.name.removesuffix('.texture2d')+'.crn',
                                         layout.byte_count,record))
        return ArchiveIndex(self.codec_id,tuple(members),original.state)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        params = dict(configuration(config))
        sources, outputs, replacements = mapping(sources,17),mapping(outputs,17),mapping(replacements)
        fresh = self.checked(sources,index,params,context)
        if set(outputs) != set(sources):
            fail('sources', 'WILL Crunch outputs must match the exact native group')
        sinks = tuple(outputs.values())
        if (any(_size(s) for s in sinks) or any(_aliases(a,b) for i,a in enumerate(sinks) for b in sinks[i+1:])
                or any(_aliases(a,b) for a in sources.values() for b in sinks)):
            fail('stream', 'WILL Crunch outputs must be empty independent streams')
        normal, crunch = {}, {}
        for key,incoming in replacements.items():
            item = fresh.member(key)
            if any(_aliases(incoming,other) for other in (*sources.values(),*sinks)):
                fail('stream', 'WILL Crunch target aliases a native input or output')
            entry = item.state
            if type(entry) is not TextureRecord or entry.layout.native_format not in (28,29):
                normal[key] = incoming
                continue
            if not 64 <= _size(incoming) <= MAX_BYTES:
                fail('limit', 'WILL Crunch target exceeds its bounded payload size')
            raw = self.serialized.read(incoming,0,_size(incoming))
            original = self.serialized.read(sources[entry.pixel_file],entry.pixel_offset,item.size)
            if inspect_crunch(raw) != inspect_crunch(original):
                fail('metadata', 'WILL Crunch target changed native format, geometry or userdata')
            if raw != self.serialized.read(incoming,0,len(raw)) or _size(incoming) != len(raw):
                fail('conflict', 'WILL Crunch replacement changed during capture')
            if raw != original:
                crunch[key] = raw
        if not crunch:
            return super().rebuild(sources,fresh,normal,outputs,params,context=context)
        with ExitStack() as owned:
            stage = {name:owned.enter_context(SpooledTemporaryFile(max_size=2*1024**2)) for name in sources}
            # Existing raw/BC/text edits are applied first. Crunch offsets then
            # append after that exact intermediate resource prefix.
            super().rebuild(sources,fresh,normal,stage,params,context=context)
            intermediate = self.inspect(stage,params,context=context)
            changes, parts = {}, {name:[] for name in params['resource_files']}
            sizes = {name:_size(stage[name]) for name in parts}
            for key,payload in crunch.items():
                item = intermediate.member(key)
                entry = item.state
                native_item = intermediate.state.asset_index.member(entry.object_key)
                start = intermediate.state.asset_index.state.data_offset+native_item.state.relative_offset
                body = bytearray(self.serialized.read(stage[params['asset_file']],start,native_item.size))
                descriptor = describe(bytes(body),len(body))
                if descriptor.layout != entry.layout:
                    fail('conflict', 'WILL Crunch native descriptor changed during intermediate rebuild')
                resource = entry.pixel_file
                pad = -sizes[resource]%4
                offset = sizes[resource]+pad
                if offset+len(payload) > self.max_source:
                    fail('limit', 'WILL Crunch append exceeds its qualified uint32 resource range')
                struct.pack_into('<I',body,descriptor.complete_field,len(payload))
                struct.pack_into('<II',body,entry.layout.pixel_offset,offset,len(payload))
                changes[entry.object_key] = BytesIO(bytes(body))
                parts[resource].append((pad,payload))
                sizes[resource] = offset+len(payload)
            asset_size = _size(stage[params['asset_file']])
            asset_cursor = asset_size-intermediate.state.asset_index.state.data_offset
            for item in intermediate.state.asset_index.members:
                if item.key in changes:
                    asset_cursor += -asset_cursor%8+_size(changes[item.key])
            asset_output_size = intermediate.state.asset_index.state.data_offset+asset_cursor
            if asset_output_size > self.max_source or asset_output_size+sum(sizes.values()) > self.max_group:
                fail('limit', 'WILL Crunch rebuilt native group exceeds its bounded size')
            self.checked(sources,fresh,params,context)
            self.serialized.rebuild(stage[params['asset_file']],intermediate.state.asset_index,changes,
                                    outputs[params['asset_file']],self.serialized_config(params))
            for name in params['resource_files']:
                for block in self.serialized.blocks(stage[name],0,_size(stage[name])):
                    _write(outputs[name],block)
                for pad,payload in parts[name]:
                    _write(outputs[name],bytes(pad))
                    for position in range(0,len(payload),65536):
                        self.serialized.check()
                        _write(outputs[name],payload[position:position+65536])
            self.checked(sources,fresh,params,context)


class WillCrunchLeafArchive(WillLeafArchive):
    codec_id = 'vn_unity_container:will-inner-crunch-objects'
    variant = 'will-unity2017-inner-crunch-objects-v1'
    writer_type = WillCrunchPhysical
    projection_type = WillCrunchPhysical


class WillCrunchArchive(OffsetArchive):
    codec_id = 'vn_unity_container:will-offset-crunch-objects'
    variant = VARIANT

    def __init__(self,cancellation=None):
        super().__init__(WillCrunchLeafArchive(cancellation),
                         {'variant':WillCrunchLeafArchive.variant},cancellation)
