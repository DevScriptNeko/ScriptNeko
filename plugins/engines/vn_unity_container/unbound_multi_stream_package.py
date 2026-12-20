# SPDX-License-Identifier: GPL-3.0-only
"""Research: bounded streamed RGB/RGBA source groups for exact Unity 2020.3."""
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex,GameAssetError
from scriptneko.sdk import native_context_to_dict
from .archive import _aliases,_size
from .freeze import mapping as capture_mapping,configuration as capture_configuration
from .unbound_multi_stream_native import UnboundMultiStreamNative

ID='vn_unity_container:unbound-streamed-rgb'


class DigestSink:
    def __init__(self,output=None):self.output=output;self.hash=sha256();self.length=0
    def write(self,raw):
        if type(raw) is not bytes:raise GameAssetError('stream','Expected immutable bytes')
        written=len(raw) if self.output is None else self.output.write(raw)
        if type(written) is not int or written<0 or written>len(raw):
            raise GameAssetError('stream','Invalid native output write')
        self.hash.update(raw[:written]);self.length+=written
        return written


class UnboundStreamedRGB(UnboundMultiStreamNative):
    codec_id=ID
    batch_read_api_version=1

    def inspect(self,sources,config,*,context):
        index=super().inspect(sources,config,context=context)
        return ArchiveIndex(ID,tuple(m for m in index.members if m.state.layout.native_format in (3,4)),index.state)

    def read_members(self,sources,index,member_keys,open_output,config,*,context):
        original_sources,original_config,original_keys=sources,config,member_keys
        try:
            sources=capture_mapping(sources,17);config=capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('mapping','Unstable batch inputs') from error
        if type(member_keys) not in (list,tuple):
            raise GameAssetError('contract','Expected bounded batch keys')
        keys=tuple(member_keys)
        language=native_context_to_dict(context)
        if len(keys)>100000 or any(type(k) is not str for k in keys) or len(set(keys))!=len(keys) or not callable(open_output):
            raise GameAssetError('contract','Batch keys must be distinct and bounded')
        fresh=self.checked(sources,index,config,context)
        members=tuple(fresh.member(key) for key in keys)
        expected=[]
        for member in members:
            sink=DigestSink();self.project(sources,member,sink)
            expected.append((sink.length,sink.hash.digest()))
        self.checked(sources,index,config,context)
        for key,member,want in zip(keys,members,expected,strict=True):
            with open_output(key) as output:
                if any(_aliases(stream,output) for stream in sources.values()) or _size(output)!=0:
                    raise GameAssetError('stream','Output must be empty and distinct from every source')
                sink=DigestSink(output);self.project(sources,member,sink)
                if (sink.length,sink.hash.digest())!=want:
                    raise GameAssetError('conflict','Projected pixels changed during callbacks')
        if (tuple(original_keys)!=keys or set(original_sources)!=set(sources)
                or any(original_sources[name] is not stream for name,stream in sources.items())
                or capture_configuration(original_config)!=config or native_context_to_dict(context)!=language):
            raise GameAssetError('conflict','Batch inputs changed during callbacks')
        self.checked(sources,index,config,context)
