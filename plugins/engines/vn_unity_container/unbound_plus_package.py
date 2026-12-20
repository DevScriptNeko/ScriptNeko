# SPDX-License-Identifier: GPL-3.0-only
"""Preserve bounded Alpha8 and exact empty-stream inline textures."""
from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError
from .texture import describe,MAX_BYTES
from .texture_package import TextureRecord
from .unbound_stream_package import StreamPreservingPackage
from .unbound_multi_stream_native import UnboundMultiStreamNative
from .unbound_multi_stream_package import UnboundStreamedRGB
from .freeze import mapping as capture_mapping,configuration as capture_configuration

class PlusMixin:
    batch_read_api_version=1
    read_members=UnboundStreamedRGB.read_members
    def inspect(self,sources,config,*,context):
        try:streams=capture_mapping(sources,17);cfg=capture_configuration(config)
        except ValueError as e:raise GameAssetError('mapping','Unstable source inputs') from e
        previous=super().inspect(streams,cfg,context=context)
        asset=cfg['asset_file'];source=streams[asset];index=previous.state.asset_index
        admitted={m.key for m in previous.members};members=[]
        for member in previous.members:
            name=('alpha-mask/' if member.state.layout.native_format==1 else '')+member.name
            members.append(ArchiveMember(member.key,name,member.size,member.state))
        for member in index.members:
            if member.state.class_id!=28 or member.key in admitted:continue
            start=index.state.data_offset+member.state.relative_offset
            head=self.serialized.read(source,start,min(member.size,65536+8192))
            try:layout=describe(head,cfg['unity_version'],member.size)
            except GameAssetError:continue
            if layout.stream_path or layout.pixel_offset+layout.byte_count+16!=member.size:continue
            tail=self.serialized.read(source,start+layout.pixel_offset+layout.byte_count,16)
            if tail!=bytes(16) or member.size>MAX_BYTES:continue
            record=TextureRecord(member.key,layout,asset,start+layout.pixel_offset,layout.prefix,tail)
            members.append(ArchiveMember(member.key,'inline-tail/'+member.name,member.size,record))
        if (set(sources)!=set(streams) or any(sources[n] is not v for n,v in streams.items())
                or any(self.witness(streams[n])!=(size,digest) for n,size,digest in previous.state.files)):
            raise GameAssetError('conflict','Source changed during extended inspection')
        return ArchiveIndex(self.codec_id,tuple(members),previous.state)

class PrimaryPlus(PlusMixin,StreamPreservingPackage):
    codec_id='vn_unity_container:unbound-primary-extended'
class MultiPlus(PlusMixin,UnboundMultiStreamNative):
    codec_id='vn_unity_container:unbound-streamed-extended-package'
