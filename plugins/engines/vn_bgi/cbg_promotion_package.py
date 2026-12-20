# SPDX-License-Identifier: GPL-3.0-only
"""Exact-loader closure for two native Making*Lovers CBG2 archives.

The executable is fingerprinted, copied unchanged and never executed/modified.
Only the reviewed content-dispatch loader admits lossless CBG1 promotion.
"""
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from tempfile import SpooledTemporaryFile
from scriptneko.sdk import ArchiveIndex,ArchiveMember,NativePackageContext
from .archive import _canonical_equal,_size,_same_file,_write,_fail
from .cbg_archive import BgiArc20Cbg1Codec
from .cbg1 import Cbg1ImageCodec,MAGIC

VARIANT='making-lovers-two-cbg-archives-reviewed-loader-v1'
ARCHIVES=('Archive/data02400.arc','Archive/data02401.arc')
LOADER='MakingLovers.exe'
LOADER_SHA='1944dbe0f4e321fd39ecd6377f9b88eafb995dcbea93bfce27a037f73089d008'
PRIMARY=ARCHIVES[0]
CONFIG={'variant':'arc20-cbg1-native-v1','name_encoding':'cp932'}


def mapping(value,maximum):
    if not isinstance(value,Mapping):_fail('mapping','Expected bounded native source/output mappings')
    out={}
    for key,item in value.items():
        if type(key) is not str or key in out or len(out)>=maximum:_fail('mapping','Invalid native source/output mapping')
        out[key]=item
    return out


class NativeCbgArchive(BgiArc20Cbg1Codec):
    codec_id='vn_bgi:private-arc20-cbg-promotion'

    def _plain(self,source,offset,size):
        header=self._read(source,offset,min(48,size))
        if len(header)!=48 or header[:16]!=MAGIC or header[46:48] not in (b'\x01\0',b'\x02\0'):
            _fail('inner_format','The promotion package edits only native CBG1/CBG2 members')


@dataclass(frozen=True)
class Binding:
    ordinal:int
    native_key:str


@dataclass(frozen=True)
class Snapshot:
    indices:tuple
    loader_size:int
    loader_sha256:str


class MakingCbgPromotionPackage:
    api_version,version,can_write,batch_read_api_version=2,'1.0.0',True,1
    codec_id='vn_bgi:making-cbg-reviewed-loader-package'
    archives=ARCHIVES
    loader=LOADER
    loader_sha256=LOADER_SHA

    def __init__(self,cancellation=None):
        self.cancellation=cancellation;self.archive=NativeCbgArchive(cancellation)
        self.cbg1=Cbg1ImageCodec(cancellation)

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping):_fail('config','An explicit reviewed-loader package configuration is required')
        seen=False
        for number,key in enumerate(config):
            if number or type(key) is not str or key!='variant':_fail('config','Select the exact Making*Lovers native archives and reviewed loader closure')
            value=config[key]
            if type(value) is not str or value!=VARIANT:_fail('config','Unknown reviewed-loader package variant')
            seen=True
        if not seen:_fail('config','Select the explicit reviewed-loader package variant')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:_fail('context','Native package context is required')

    def inputs(self,sources,config,context):
        self.validate_context(config,context=context);sources=mapping(sources,3)
        if set(sources)!={*self.archives,self.loader}:_fail('sources','Both native CBG archives and the exact reviewed executable are required')
        values=tuple(sources.values())
        if any(_same_file(a,b) for i,a in enumerate(values) for b in values[i+1:]):_fail('stream','Native package inputs must be independent')
        return sources

    def loader_facts(self,source):
        size=_size(source)
        if not 64<=size<=16*1024**2:_fail('limit','Reviewed loader exceeds its fingerprint byte budget')
        digest=sha256()
        for offset in range(0,size,65536):
            self.check();source.seek(offset);raw=source.read(min(65536,size-offset))
            if type(raw) is not bytes or len(raw)!=min(65536,size-offset):_fail('stream','Reviewed loader changed during hashing')
            digest.update(raw)
        if _size(source)!=size or digest.hexdigest()!=self.loader_sha256:
            _fail('source_fingerprint','This native representation change requires the exact statically reviewed game loader')
        return size,digest.hexdigest()

    def inspect(self,sources,config,*,context):
        sources=self.inputs(sources,config,context);facts=self.loader_facts(sources[self.loader]);indices=[];members=[]
        for ordinal,name in enumerate(self.archives):
            index=self.archive.inspect(sources[name],CONFIG);indices.append(index)
            for member in index.members:
                members.append(ArchiveMember(f'part-{ordinal}/{member.key}',f'{name.rsplit("/",1)[-1]}/{member.name}.cbg',member.size,Binding(ordinal,member.key)))
        if self.loader_facts(sources[self.loader])!=facts:_fail('conflict','Reviewed native loader changed during archive inspection')
        return ArchiveIndex(self.codec_id,tuple(members),Snapshot(tuple(indices),*facts))

    def checked(self,sources,index,config,context):
        fresh=self.inspect(sources,config,context=context)
        if (type(index) is not ArchiveIndex or not _canonical_equal(index,fresh)
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            _fail('snapshot','Native reviewed-loader package snapshot changed')
        return fresh

    def read_member(self,sources,index,key,output,config,*,context):
        self.read_members(sources,index,(key,),lambda _: _Output(output),config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        sources=self.inputs(sources,config,context);fresh=self.checked(sources,index,config,context)
        if type(keys) is not tuple or len(keys)>100000 or any(type(k) is not str for k in keys) or len(set(keys))!=len(keys) or not callable(open_output):
            _fail('member','Invalid native package batch member selection')
        selected=[fresh.member(k) for k in keys]
        for member in selected:
            self.check();binding=member.state
            with open_output(member.key) as output:
                if any(_same_file(s,output) for s in sources.values()):_fail('stream','Native package read output aliases an input')
                self.archive.read_member(sources[self.archives[binding.ordinal]],fresh.state.indices[binding.ordinal],binding.native_key,output,CONFIG)
        self.checked(sources,index,config,context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        sources=self.inputs(sources,config,context);fresh=self.checked(sources,index,config,context)
        replacements=mapping(replacements,100000);outputs=mapping(outputs,3)
        if set(outputs)!=set(sources):_fail('sources','All physical native files require independent output streams')
        sinks=tuple(outputs.values())
        if (any(_size(s) for s in sinks) or any(_same_file(a,b) for i,a in enumerate(sinks) for b in sinks[i+1:])
                or any(_same_file(a,b) for a in sinks for b in sources.values())):
            _fail('stream','Native package rebuild requires empty independent outputs')
        groups=[{},{}]
        with ExitStack() as stack:
            for key,incoming in replacements.items():
                member=fresh.member(key);binding=member.state
                if any(_same_file(incoming,other) for other in (*sources.values(),*sinks)):_fail('stream','Native CBG replacement aliases a physical file')
                size=_size(incoming)
                if not 48<=size<=128*1024**2:_fail('limit','Native CBG replacement exceeds its byte budget')
                frozen=stack.enter_context(SpooledTemporaryFile(max_size=2*1024**2));digest=sha256()
                for raw in self.archive._blocks(incoming,0,size):_write(frozen,raw);digest.update(raw)
                repeated=sha256()
                for raw in self.archive._blocks(incoming,0,size):repeated.update(raw)
                if _size(incoming)!=size or repeated.digest()!=digest.digest():_fail('conflict','Native CBG replacement changed during freezing')
                native_index=fresh.state.indices[binding.ordinal];native_member=native_index.member(binding.native_key);source=sources[self.archives[binding.ordinal]]
                original=self.archive._read(source,native_member.state.offset,48);frozen.seek(0);header=frozen.read(48)
                if header[:32]!=original[:32] or header[36:40]!=original[36:40]:_fail('image','Native promotion cannot change geometry, opaque header fields or representation seed')
                if header[46:48]==b'\x02\0':
                    self.check_cbg2(source, native_member, frozen, size)
                elif header[46:48]==b'\x01\0':
                    frozen.seek(0);self.cbg1.native(frozen.read())
                else:_fail('image','Only qualified CBG2 and native CBG1 output are admitted')
                groups[binding.ordinal][binding.native_key]=frozen
            self.checked(sources,index,config,context)
            for ordinal,name in enumerate(self.archives):
                self.archive.rebuild(sources[name],fresh.state.indices[ordinal],groups[ordinal],outputs[name],CONFIG)
            for raw in self.archive._blocks(sources[self.loader],0,fresh.state.loader_size):_write(outputs[self.loader],raw)
            self.checked(sources,index,config,context)


    def check_cbg2(self, source, member, replacement, size):
        if size != member.size:
            _fail('image','Changed CBG2 coefficient output is not supported')
        position = 0
        for raw in self.archive._blocks(replacement, 0, size):
            if raw != self.archive._read(source, member.state.offset + position, len(raw)):
                _fail('image','CBG2 may remain only as exact original bytes')
            position += len(raw)


class MakingCbgStockColorAlphaPackage(MakingCbgPromotionPackage):
    """Allow the exact stock color body plus the canonical edited alpha stream."""

    codec_id = 'vn_bgi:making-cbg-stock-color-alpha-package'

    def check_cbg2(self, source, member, replacement, size):
        from .cbg2_alpha import verify_same_format

        original = self.archive._read(source, member.state.offset, member.size)
        replacement.seek(0)
        verify_same_format(original, replacement.read(size), self.check)


class _Output:
    def __init__(self,stream):self.stream=stream
    def __enter__(self):return self.stream
    def __exit__(self,*args):return False
