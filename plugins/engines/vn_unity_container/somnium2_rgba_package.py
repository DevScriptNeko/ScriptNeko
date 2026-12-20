# SPDX-License-Identifier: GPL-3.0-only
"""Explicit Somnium2 opt-in graphics group with read-only loader/catalog closure.

Only standard RGBA32/BC LDR storage changes. Runtime font/game rendering remains
unverified; this is an opt-in capability, not a claim that a game was launched.
"""
from dataclasses import dataclass
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path
from json import loads
from itertools import groupby
import os
from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,NativePackageContext
from .archive import _size,_aliases,_write
from .freeze import configuration,mapping
from .snapshot import same
from .rgba_promotion_bundle import RgbaTextureBundle
from .rgba_promotion_package import RgbaPhysicalPackage

VARIANT='somnium2-2020-rgba-reviewed-local-loader-optin-v1'
SCOPE_SHA256='6d79cf666086df6d15ae279f75db6712ddb494df234580c65793b01e4dbc2eb4'


def fail(code,message):raise GameAssetError(code,message)


def frozen_config(config):
    try:
        result=configuration(config)
        if not isinstance(result,Mapping):fail('config','Expected an explicit reviewed graphics configuration')
        return result
    except ValueError as error:raise GameAssetError('config','Invalid reviewed graphics configuration') from error


def frozen_mapping(value,maximum=100000):
    try:return mapping(value,maximum)
    except ValueError as error:raise GameAssetError('mapping','Invalid reviewed graphics stream mapping') from error


def identity(stream):
    try:
        state=os.fstat(stream.fileno())
        if state.st_ino:return ('file',state.st_dev,state.st_ino)
    except (AttributeError,OSError,ValueError):pass
    return ('object',id(stream))


@dataclass(frozen=True)
class Binding:
    group:int
    key:str


@dataclass(frozen=True)
class Snapshot:
    children:tuple
    readonly:tuple
    locales:tuple


class Somnium2RgbaPackage:
    api_version,version,can_write,batch_read_api_version=2,'1.0.0',True,1
    codec_id='vn_unity_container:somnium2-rgba-reviewed-graphics'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation
        raw=Path(__file__).with_name('somnium2_rgba_scope.json').read_bytes()
        if len(raw)>256*1024 or sha256(raw).hexdigest()!=SCOPE_SHA256:fail('config','Reviewed Somnium2 graphics scope metadata changed')
        scope=loads(raw)
        self.groups=tuple(scope['groups']);self.readonly=tuple(sorted(scope['readonly'].items()))
        self.required=frozenset(n for g in self.groups for n in g['files'])|frozenset(n for n,_ in self.readonly)
        self.children=tuple((RgbaTextureBundle(cancellation) if g['kind']=='bundle' else RgbaPhysicalPackage(cancellation)) for g in self.groups)
        if len(self.required)!=554 or len(self.groups)!=549:fail('config','Qualified Somnium2 graphics scope metadata changed')

    def check(self):
        if self.cancellation is not None:self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config))!={'variant':VARIANT}:fail('config','Select the explicit reviewed Somnium2 graphics opt-in')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:fail('context','Native source/target language context required')

    def inputs(self,sources,config,context):
        self.validate_context(config,context=context)
        if set(sources)!=self.required:fail('sources','Exact complete graphics, UnityPlayer and catalog closure required')
        identities=set()
        for stream in sources.values():
            key=identity(stream)
            if key in identities:fail('stream','Native closure inputs cannot share a stream/file')
            identities.add(key)
        if sum(_size(s) for s in sources.values())>16*1024**3:fail('limit','Complete reviewed graphics group exceeds16GiB')

    def readonly_facts(self,sources):
        result=[]
        for name,expected in self.readonly:
            source=sources[name];size=_size(source)
            if not 1<=size<=64*1024**2:fail('limit','Read-only loader/catalog exceeds qualified bound')
            digest=sha256()
            for offset in range(0,size,65536):
                self.check();source.seek(offset);raw=source.read(min(65536,size-offset))
                if type(raw) is not bytes or len(raw)!=min(65536,size-offset):fail('stream','Read-only closure source changed')
                digest.update(raw)
            if digest.hexdigest()!=expected or _size(source)!=size:fail('loader','Exact reviewed UnityPlayer/catalog fingerprint required')
            result.append((name,size,digest.digest()))
        return tuple(result)

    def child_inputs(self,sources,ordinal):return {n:sources[n] for n in self.groups[ordinal]['files']}
    def child_config(self,ordinal):
        group=self.groups[ordinal]
        return {'variant':self.children[ordinal].variant} if group['kind']=='bundle' else group['config']

    def unchanged_facts(self,ordinal,index):
        group=self.groups[ordinal]
        if group['kind']=='bundle':
            state=index.state.bundle_index.state
            return {group['name']:(state.size,state.source_sha256)}
        return {name:(size,digest) for name,size,digest in index.state.files}

    def copy_unchanged(self,source,output,size,expected):
        """Bind bytes actually submitted, not merely endpoint source rereads."""
        if _size(source)!=size or type(expected) is not bytes or len(expected)!=32:fail('conflict','Unchanged native source differs from its private witness')
        digest=sha256();submitted=0
        for offset in range(0,size,65536):
            self.check();source.seek(offset);raw=source.read(min(65536,size-offset))
            if type(raw) is not bytes or len(raw)!=min(65536,size-offset):fail('conflict','Unchanged native source changed during copy')
            digest.update(raw);submitted+=len(raw);_write(output,raw)
        if submitted!=size or _size(source)!=size or digest.digest()!=expected:fail('conflict','Copied unchanged native bytes differ from their private source witness')

    def child_inspect(self,sources,ordinal,context):
        native=self.child_inputs(sources,ordinal);child=self.children[ordinal];cfg=self.child_config(ordinal)
        return child.inspect(native[self.groups[ordinal]['name']],cfg) if self.groups[ordinal]['kind']=='bundle' else child.inspect(native,cfg,context=context)

    def assemble(self,indices,readonly,context):
        members=[]
        for ordinal,index in enumerate(indices):
            for member in index.members:members.append(ArchiveMember(f'graphics-{ordinal:04d}-{member.key}',f'graphics-{ordinal:04d}/{member.name}',member.size,Binding(ordinal,member.key)))
        return ArchiveIndex(self.codec_id,tuple(members),Snapshot(tuple(indices),readonly,(context.source_locale,context.target_locale)))

    def inspect(self,sources,config,*,context):
        config=frozen_config(config);sources=frozen_mapping(sources,554);self.inputs(sources,config,context);readonly=self.readonly_facts(sources)
        children=tuple(self.child_inspect(sources,i,context) for i in range(len(self.groups)))
        if self.readonly_facts(sources)!=readonly:fail('conflict','Read-only closure changed during native inspection')
        return self.assemble(children,readonly,context)

    def checked(self,sources,index,config,context):
        self.inputs(sources,config,context)
        if type(index) is not ArchiveIndex or index.codec_id!=self.codec_id or type(index.state) is not Snapshot or len(index.state.children)!=len(self.groups):fail('snapshot','Expected complete original graphics snapshot')
        readonly=self.readonly_facts(sources);children=[]
        for ordinal,original in enumerate(index.state.children):
            child=self.children[ordinal];native=self.child_inputs(sources,ordinal);cfg=self.child_config(ordinal)
            children.append(child.checked(native[self.groups[ordinal]['name']],original,cfg) if self.groups[ordinal]['kind']=='bundle' else child.checked(native,original,cfg,context))
        fresh=self.assemble(children,readonly,context)
        if not same(index.members,fresh.members) or index.state.readonly!=readonly or index.state.locales!=fresh.state.locales or any(index._members_by_key.get(m.key) is not m for m in index.members):fail('snapshot','Native graphics members, read-only closure or context changed')
        return fresh

    def read_member(self,sources,index,key,output,config,*,context):
        self.read_members(sources,index,(key,),lambda _: Borrowed(output),config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        config=frozen_config(config);sources=frozen_mapping(sources,554);fresh=self.checked(sources,index,config,context)
        if type(keys) is not tuple or len(keys)>len(fresh.members) or any(type(k) is not str for k in keys) or len(set(keys))!=len(keys) or not callable(open_output):fail('contract','Unique ordered graphics keys required')
        members=tuple(fresh.member(key) for key in keys)
        for ordinal,items in groupby(members,key=lambda member:member.state.group):
            selected=tuple(items);child=self.children[ordinal];native=self.child_inputs(sources,ordinal);cfg=self.child_config(ordinal);root_keys={m.state.key:m.key for m in selected};native_keys=tuple(m.state.key for m in selected)
            def factory(native_key):return CheckedOutput(open_output(root_keys[native_key]),sources)
            if self.groups[ordinal]['kind']=='bundle':child.read_members(native[self.groups[ordinal]['name']],fresh.state.children[ordinal],native_keys,factory,cfg)
            else:child.read_members(native,fresh.state.children[ordinal],native_keys,factory,cfg,context=context)
        self.checked(sources,index,config,context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        config=frozen_config(config);sources=frozen_mapping(sources,554);outputs=frozen_mapping(outputs,554);replacements=frozen_mapping(replacements);fresh=self.checked(sources,index,config,context)
        if set(outputs)!=set(sources):fail('sources','Exact complete native graphics output group required')
        sinks=list(outputs.values())
        source_ids={identity(s) for s in sources.values()};sink_ids=[identity(s) for s in sinks]
        if any(_size(o) for o in sinks) or len(set(sink_ids))!=len(sink_ids) or source_ids.intersection(sink_ids):fail('stream','Native outputs must be empty and independent')
        changes={}
        for key,stream in replacements.items():
            binding=fresh.member(key).state
            if identity(stream) in source_ids or identity(stream) in set(sink_ids):fail('stream','Replacement aliases a native input/output')
            changes.setdefault(binding.group,{})[binding.key]=stream
        for ordinal,group in enumerate(self.groups):
            native=self.child_inputs(sources,ordinal);sinks={n:outputs[n] for n in group['files']};child=self.children[ordinal];cfg=self.child_config(ordinal);targets=changes.get(ordinal,{})
            if not targets:
                facts=self.unchanged_facts(ordinal,fresh.state.children[ordinal])
                if set(facts)!=set(native):fail('snapshot','Unchanged native child witness has a different file set')
                for name,(size,expected) in facts.items():self.copy_unchanged(native[name],sinks[name],size,expected)
                continue
            if group['kind']=='bundle':child.rebuild(native[group['name']],fresh.state.children[ordinal],targets,sinks[group['name']],cfg)
            else:child.rebuild(native,fresh.state.children[ordinal],targets,sinks,cfg,context=context)
        for name,size,expected in fresh.state.readonly:
            digest=sha256()
            for offset in range(0,size,65536):
                self.check();sources[name].seek(offset);raw=sources[name].read(min(65536,size-offset));digest.update(raw);_write(outputs[name],raw)
            if digest.digest()!=expected:fail('conflict','Copied read-only loader/catalog changed')
        self.checked(sources,index,config,context)


class Borrowed:
    def __init__(self,output):self.output=output
    def __enter__(self):return self.output
    def __exit__(self,*args):return False


class CheckedOutput:
    def __init__(self,manager,sources):self.manager,self.sources=manager,sources
    def __enter__(self):
        self.output=self.manager.__enter__()
        if any(_aliases(s,self.output) for s in self.sources.values()):
            self.manager.__exit__(None,None,None);fail('stream','Graphics output aliases native input')
        return self.output
    def __exit__(self,*args):return self.manager.__exit__(*args)
