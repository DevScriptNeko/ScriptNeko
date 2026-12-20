# SPDX-License-Identifier: GPL-3.0-only
"""Bounded in-place raw texture edits for the exact WILL retail gallery layout."""
from contextlib import ExitStack
from dataclasses import replace
from io import BytesIO
import struct
from tempfile import SpooledTemporaryFile

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.bundle_textures import NodeStream, RangeReader
from plugins.vn_unity_container.circus_storage import BLOCK, CONFIG, CircusBundle
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.native_crunch import MAX_BYTES, inspect as inspect_crunch
from plugins.vn_unity_container.projection import Projection
from plugins.vn_unity_container.offset_archive import OffsetArchive
from plugins.vn_unity_container.will_crunch_archive import UNITY, WillCrunchLeafArchive, WillCrunchPhysical, describe


ARCHIVE = 'vn_will_gallery:compact-retail-gallery'
VARIANT = 'will-unity2017-compact-retail-gallery-v1'
CAB = 'CAB-277314a444221bf91bfbbdfff658633f'
RESOURCE = CAB+'.resS'
ORIGINAL_SIZE = 187659956
CAB_SIZE = 30868
RESOURCE_LIMIT = 189*1024**2
CLASSES = {28:83,213:3,142:1}


class WillCompactGalleryPhysical(WillCrunchPhysical):
    """Reuse certified non-overlapping raw extents and leave Crunch writing intact."""

    def inspect(self,sources,config,*,context):
        native = super().inspect(sources,config,context=context)
        if set(sources)!={CAB,RESOURCE} or config['asset_file']!=CAB or _size(sources[CAB])!=CAB_SIZE:
            raise GameAssetError('scope','WILL compact gallery requires the exact native retail pair')
        counts = {}
        for record in native.state.asset_index.state.records:
            counts[record.class_id] = 1+counts.get(record.class_id,0)
        if counts!=CLASSES or len(native.members)!=83:
            raise GameAssetError('scope','WILL compact gallery native object set differs')
        size = _size(sources[RESOURCE])
        spans = []
        for member in native.members:
            entry = member.state
            if (not entry.layout.stream_path or entry.pixel_file!=RESOURCE
                    or entry.layout.native_format not in (10,25,28)):
                raise GameAssetError('scope','WILL compact gallery requires the qualified streamed texture set')
            spans.append((entry.pixel_offset,entry.pixel_offset+entry.layout.byte_count))
        spans.sort()
        if (not ORIGINAL_SIZE<=size<=RESOURCE_LIMIT or spans[0][0]!=0 or spans[-1][1]>size
                or any(right[0]<left[1] for left,right in zip(spans,spans[1:]))):
            raise GameAssetError('scope','WILL compact gallery native image extents are not independent')
        return native

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        params = dict(configuration(config))
        sources, outputs, replacements = mapping(sources,2),mapping(outputs,2),mapping(replacements,83)
        fresh = self.checked(sources,index,params,context)
        if set(outputs)!=set(sources):
            raise GameAssetError('sources','WILL compact outputs must match the admitted retail pair')
        sinks = tuple(outputs.values())
        if (any(_size(sink) for sink in sinks) or _aliases(*sinks)
                or any(_aliases(sink,source) for sink in sinks for source in sources.values())
                or any(_aliases(incoming,stream) for incoming in replacements.values()
                       for stream in (*sinks,*sources.values()))):
            raise GameAssetError('stream','WILL compact outputs and replacement bodies must use independent streams')
        edits, appended = [], BytesIO()
        asset = bytearray(self.serialized.read(sources[CAB],0,CAB_SIZE))
        for key,incoming in replacements.items():
            member = fresh.member(key)
            entry = member.state
            length = _size(incoming)
            if entry.layout.native_format==28:
                if not 64<=length<=MAX_BYTES:
                    raise GameAssetError('limit','WILL compact CRN exceeds its admitted image budget')
            elif length!=member.size:
                raise GameAssetError('geometry','WILL compact raw edit must keep its exact native texture length')
            raw = self.serialized.read(incoming,0,length)
            if raw!=self.serialized.read(incoming,0,length) or _size(incoming)!=length:
                raise GameAssetError('conflict','WILL compact replacement changed during capture')
            if entry.layout.native_format==28:
                info = inspect_crunch(raw)
                if (info.width,info.height,info.levels,info.native_format)!=(
                        entry.layout.width,entry.layout.height,entry.layout.mip_count,entry.layout.native_format):
                    raise GameAssetError('geometry','WILL compact CRN cannot change native texture geometry')
                original = self.serialized.read(sources[RESOURCE],entry.pixel_offset,entry.layout.byte_count)
                if raw==original:
                    continue
                total = _size(sources[RESOURCE])
                offset = total+(-total)%4
                if _size(appended)!=0 or offset+length>RESOURCE_LIMIT:
                    raise GameAssetError('limit','WILL compact gallery permits only one bounded CRN append')
                _write(appended,bytes(offset-total)+raw)
                native = fresh.state.asset_index.member(entry.object_key)
                start = fresh.state.asset_index.state.data_offset+native.state.relative_offset
                descriptor = describe(bytes(asset[start:start+native.size]),native.size)
                if descriptor.layout!=entry.layout:
                    raise GameAssetError('metadata','WILL compact native CRN placement changed')
                struct.pack_into('<I',asset,start+descriptor.complete_field,length)
                struct.pack_into('<II',asset,start+entry.layout.pixel_offset,offset,length)
                continue
            if not raw.startswith(entry.prefix) or not raw.endswith(entry.tail):
                raise GameAssetError('metadata','WILL compact raw edit changed its native metadata')
            payload = raw[len(entry.prefix):len(raw)-len(entry.tail) if entry.tail else len(raw)]
            if len(payload)!=entry.layout.byte_count:
                raise GameAssetError('geometry','WILL compact raw payload length differs from its stored extent')
            original = self.serialized.read(sources[RESOURCE],entry.pixel_offset,len(payload))
            if payload!=original:
                edits.append((entry.pixel_offset,payload))
        if not edits and not _size(appended):
            return super().rebuild(sources,fresh,{},outputs,params,context=context)
        edits.sort()
        with ExitStack() as stack:
            staged = stack.enter_context(SpooledTemporaryFile(max_size=2*1024**2))
            cursor = 0
            for offset,payload in edits:
                for block in self.serialized.blocks(sources[RESOURCE],cursor,offset-cursor):
                    _write(staged,block)
                for pos in range(0,len(payload),65536):
                    self.serialized.check()
                    _write(staged,payload[pos:pos+65536])
                cursor = offset+len(payload)
            total = _size(sources[RESOURCE])
            for block in self.serialized.blocks(sources[RESOURCE],cursor,total-cursor):
                _write(staged,block)
            _write(staged,appended.getvalue())
            if _size(staged)!=total+_size(appended):
                raise GameAssetError('stream','WILL compact staging length differs from its planned bound')
            intermediate = {CAB:BytesIO(asset),RESOURCE:staged}
            actual = self.inspect(intermediate,params,context=context)
            if [(m.key,m.name) for m in actual.members]!=[(m.key,m.name) for m in fresh.members]:
                raise GameAssetError('metadata','WILL compact rebuild changed the native texture roster')
            self.checked(sources,fresh,params,context)
            _write(outputs[CAB],asset)
            for block in self.serialized.blocks(staged,0,_size(staged)):
                _write(outputs[RESOURCE],block)
            self.checked(sources,fresh,params,context)


class WillCompactGalleryBundle(CircusBundle):
    """Reuse unchanged native LZ4HC blocks for the exact two-node package."""

    def inspect(self, source, config=CONFIG):
        native = self._inspect(source,config,private_node_limit=RESOURCE_LIMIT)
        state = native.state
        player, position = self._string(source,12)
        engine, _ = self._string(source,position)
        if (state.format!=6 or state.flags!=0x43 or any(state.metadata[:16])
                or state.header_padding or state.data_padding or len(state.nodes)!=2
                or player!=b'5.x.x' or engine!=UNITY.encode('ascii') or not state.blocks):
            raise GameAssetError('variant','WILL compact gallery requires the original UnityFS6 retail layout')
        first, second = state.nodes
        if (first.name!=CAB.encode() or first.offset!=0 or first.size!=CAB_SIZE or first.flags!=4
                or second.name!=RESOURCE.encode() or second.offset!=CAB_SIZE or second.flags!=0
                or not ORIGINAL_SIZE<=second.size<=RESOURCE_LIMIT or second.offset+second.size!=state.expanded
                or any(block.flags!=3 or not 0<block.expanded<=BLOCK for block in state.blocks)):
            raise GameAssetError('layout','WILL compact gallery node or storage layout differs')
        return native

    @staticmethod
    def rebuilt_nodes(state,total):
        first, second = state.nodes
        return first,replace(second,size=total-CAB_SIZE)

    def rebuild(self,source,index,replacements,output,config):
        fresh = self._checked(source,index,config)
        self._output(source,output)
        changes = mapping(replacements,2)
        if not changes:
            self.rebuild_blocks(source,fresh.state,(),output)
            return
        if changes.keys()-{member.key for member in fresh.members}:
            raise GameAssetError('key','WILL compact gallery cannot rebuild an unknown node')
        views = RangeReader(source,self,fresh)
        parts = []
        for native,member in zip(fresh.state.nodes,fresh.members,strict=True):
            stream = changes.get(member.key)
            if stream is None:
                stream = NodeStream(views,native)
            elif _aliases(source,stream) or _aliases(output,stream):
                raise GameAssetError('stream','WILL compact gallery node cannot alias source or output')
            length = _size(stream)
            if (native.offset==0 and length!=CAB_SIZE) or (native.offset and not native.size<=length<=RESOURCE_LIMIT):
                raise GameAssetError('bounds','WILL compact gallery node changed its qualified extent')
            parts.append((stream,0,length))
        self.rebuild_blocks(source,fresh.state,(),output,new_node=Projection(parts))
        self._checked(source,index,config)


class WillCompactGalleryLeaf(WillCrunchLeafArchive):
    codec_id = 'vn_will_gallery:compact-retail-gallery-objects'
    variant = 'will-unity2017-compact-retail-gallery-objects-v1'
    writer_type = WillCompactGalleryPhysical
    projection_type = WillCompactGalleryPhysical

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.bundle = WillCompactGalleryBundle(cancellation=cancellation)


class WillCompactGalleryArchive(OffsetArchive):
    codec_id = ARCHIVE
    variant = VARIANT

    def __init__(self,cancellation=None):
        super().__init__(WillCompactGalleryLeaf(cancellation),{'variant':WillCompactGalleryLeaf.variant},cancellation)
