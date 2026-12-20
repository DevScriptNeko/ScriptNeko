# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in, scoped Texture2D descriptor/resource growth; no shared codec changes.

The selected package owns loader qualification. Subclasses must pin a reviewed
Unity layout and field positions; native mask formats retain their semantics.
"""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import struct
import tempfile

from scriptneko.sdk import GameAssetError
from .archive import _aliases, _size, _write
from .freeze import mapping, configuration
from .somnium2_complete import Somnium2AllWriter
from .somnium2_rgba_image import fields
from .texture import MAX_BYTES


def fail(code,message):raise GameAssetError(code,message)


class RgbaPhysicalPackage(Somnium2AllWriter):
    """Private reusable writer; public release must supply a loader closure."""
    codec_id='vn_unity_container:private-somnium2-rgba-physical'
    max_source=8*1024**3
    max_group=16*1024**3
    field_positions=staticmethod(fields)
    stream_fields=struct.Struct('<QI')

    @staticmethod
    def member_name(name,layout):return name

    def validate_payload_replacement(self,entry,original,raw,target):
        """Scoped subclasses may strengthen an individual payload's contract."""
        return None

    def replacement_layout(self,entry,raw,unity):
        target=self.describe_texture(raw[:73728],unity,len(raw))
        if target.stream_path:fail('metadata','Replacement must be the bounded inline projection')
        source=entry.layout
        if (target.width,target.height,target.mip_count)!=(source.width,source.height,source.mip_count):fail('geometry','Native mip geometry cannot change')
        if target.native_format!=source.native_format and not(source.native_format in(10,12,25) and target.native_format==4):fail('variant','Only qualified BC-to-RGBA32 promotion is permitted')
        positions=self.field_positions(entry.prefix,source)
        expected=bytearray(entry.prefix)
        struct.pack_into('<i',expected,positions.complete,target.byte_count)
        struct.pack_into('<i',expected,positions.native_format,target.native_format)
        struct.pack_into('<i',expected,positions.inline_count,target.byte_count)
        if target.pixel_offset!=len(expected) or raw[:target.pixel_offset]!=bytes(expected) or raw[target.pixel_offset+target.byte_count:]!=entry.tail:fail('metadata','Native descriptor fields outside format and payload counts changed')
        return target,positions

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        try:
            config=configuration(config);sources=mapping(sources,17);outputs=mapping(outputs,17);replacements=mapping(replacements)
        except ValueError as error:raise GameAssetError('mapping','Unstable native RGBA promotion inputs') from error
        fresh=self.checked(sources,index,config,context)
        if set(outputs)!=set(sources) or len(replacements)>len(fresh.members):fail('sources','Exact native output group required')
        sinks=list(outputs.values())
        if any(_aliases(s,o) for s in sources.values() for o in sinks) or any(_aliases(a,b) for i,a in enumerate(sinks) for b in sinks[i+1:]):fail('stream','Outputs must be independent from all sources and each other')
        if any(_size(o) for o in sinks):fail('stream','Native outputs must initially be empty')
        asset=config['asset_file'];resources=config['resource_files'];sizes={n:_size(sources[n]) for n in resources};parts={n:[] for n in resources};changes={}
        captured_amount=0
        with ExitStack() as owned:
            def spool():return owned.enter_context(tempfile.SpooledTemporaryFile(max_size=1024**2))
            for key,incoming in replacements.items():
                member=fresh.member(key);entry=member.state
                if any(_aliases(incoming,s) for s in [*sources.values(),*sinks]):fail('stream','Replacement aliases a native source or output')
                size=_size(incoming)
                if not 1<=size<=MAX_BYTES:fail('limit','Promoted native image exceeds128MiB')
                captured_amount+=size
                if captured_amount>self.max_group:fail('limit','Captured image replacements exceed native group budget')
                raw=self.serialized.read(incoming,0,size)
                if self.serialized.read(incoming,0,size)!=raw or _size(incoming)!=size:fail('conflict','Replacement changed during capture')
                target,positions=self.replacement_layout(entry,raw,config['unity_version'])
                baseline=BytesIO();self.project(sources,member,baseline);original=baseline.getvalue()
                self.validate_payload_replacement(entry,original,raw,target)
                if raw==original:continue
                if not entry.layout.stream_path:
                    frozen=spool();_write(frozen,raw);changes[entry.object_key]=frozen
                    continue
                resource=entry.pixel_file
                if resource not in parts:fail('sources','Native resource is not declared')
                cursor=sizes[resource];padding=(-cursor)%4;offset=cursor+padding;count=target.byte_count
                if offset+count>self.max_source or count>0xffffffff:fail('limit','Appended image resource exceeds qualified extents')
                original=fresh.state.asset_index.member(entry.object_key)
                native=bytearray(self.serialized.read(sources[asset],fresh.state.asset_index.state.data_offset+original.state.relative_offset,original.size))
                layout=entry.layout
                if native[:layout.pixel_offset]!=layout.prefix or self.stream_fields.unpack_from(native,layout.pixel_offset)!=(layout.stream_offset,layout.byte_count):fail('conflict','Native streaming descriptor changed')
                # Keep the descriptor streamed: the inline array stays zero,
                # while only reviewed format/count and StreamingInfo change.
                struct.pack_into('<i',native,positions.complete,count);struct.pack_into('<i',native,positions.native_format,target.native_format)
                self.stream_fields.pack_into(native,layout.pixel_offset,offset,count)
                body=spool();_write(body,raw[target.pixel_offset:target.pixel_offset+count]);parts[resource].append((padding,body,count));sizes[resource]=offset+count
                frozen=spool();_write(frozen,bytes(native));changes[entry.object_key]=frozen
            cursor=_size(sources[asset])-fresh.state.asset_index.state.data_offset
            for original in fresh.state.asset_index.members:
                if original.key in changes:cursor+=(-cursor)%8+_size(changes[original.key])
            expected_asset=fresh.state.asset_index.state.data_offset+cursor
            if expected_asset>self.max_source or expected_asset+sum(sizes.values())>self.max_group:fail('limit','Native RGBA promotion exceeds package byte budget')
            self.checked(sources,index,config,context)
            self.serialized.rebuild(sources[asset],fresh.state.asset_index,changes,outputs[asset],self.serialized_config(config))
            witnesses={n:(size,digest) for n,size,digest in fresh.state.files}
            for name in resources:
                digest=sha256();submitted=0;length,expected=witnesses[name]
                for body in self.serialized.blocks(sources[name],0,length):digest.update(body);submitted+=len(body);_write(outputs[name],body)
                if (submitted,digest.digest())!=(length,expected):fail('conflict','Copied original resource prefix changed')
                for padding,frozen,count in parts[name]:
                    if padding:_write(outputs[name],bytes(padding))
                    for body in self.serialized.blocks(frozen,0,count):_write(outputs[name],body)
            self.checked(sources,index,config,context)
