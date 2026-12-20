# SPDX-License-Identifier: GPL-3.0-only
"""Private scoped native Texture2D append projection, including large nodes."""
from contextlib import ExitStack
from dataclasses import fields
import struct
import tempfile

from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError
from .archive import _aliases,_size,_write
from .bundle_textures import UnityTextureBundleCodec,RangeReader,NodeStream,Group,TextureEntry,Snapshot,BUNDLE
from .freeze import configuration,mapping
from .rgba_promotion_package import RgbaPhysicalPackage
from .rgba_promotion_storage import AppendUnityFSStorage,StorageSnapshot
from .somnium2_assets import UNITY
from .texture_package import VARIANT as PACKAGE


def fail(code,message):raise GameAssetError(code,message)


class SomniumRgbaStorage(AppendUnityFSStorage):qualified_unity_version=UNITY


class RgbaTextureBundle(UnityTextureBundleCodec):
    """Private leaf. Public package must additionally bind reviewed loader files."""
    codec_id='vn_unity_container:private-somnium2-rgba-bundle'
    variant='somnium2-unity2020-rgba-append-private-v1'
    storage_type=SomniumRgbaStorage
    writer_type=RgbaPhysicalPackage
    batch_read_api_version=1
    serialized_versions=(17,21,22)

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.bundle=self.storage_type(cancellation);self.package=self.writer_type(cancellation);self.writer=self.package
        self._proof_schema[StorageSnapshot]=(14,tuple(f.name for f in fields(StorageSnapshot)))

    @classmethod
    def validate_config(cls,config):
        if dict(config)!={'variant':cls.variant}:fail('config','Select the exact scoped RGBA native bundle variant')

    def _digest(self,source):
        gate=self.bundle.inspect(source,{'variant':BUNDLE})
        return gate.state.size,gate.state.source_sha256

    def streams(self,reader,index):return {n.name:NodeStream(reader,n.state) for n in self.bundle.nodes(index)}

    def group_config(self,group,index):
        return {'variant':PACKAGE,'unity_version':group.unity_version,'asset_file':self.bundle.node(index,group.asset_key).name,'resource_files':list(group.resources),'resource_aliases':dict(group.aliases)}

    def source_aliases(self,member,resources,index):
        roots=[n.name for n in self.bundle.nodes(index) if n.state.flags==4]
        return tuple(dict.fromkeys((alias,resource) for resource in resources for alias in [f'archive:/{resource}',*(f'archive:/{root}/{resource}' for root in roots)]))

    def inspect(self,source,config):
        try:config=configuration(config)
        except ValueError as error:raise GameAssetError('config','Invalid scoped native bundle configuration') from error
        self.validate_config(config);index=self.bundle.inspect(source,{'variant':BUNDLE});nodes=self.streams(RangeReader(source,self.bundle,index),index);private=self.bundle.nodes(index)
        resources=tuple(n.name for n in private if n.name.lower().endswith(('.ress','.resource')));members=[];groups=[]
        for node in private:
            if node.size<20 or node.state.flags!=4:continue
            stream=nodes[node.name];stream.seek(0);prefix=stream.read(min(64,node.size));version=struct.unpack_from('>I',prefix,8)[0]
            if version not in self.serialized_versions:continue
            start=48 if version==22 else 20
            stream.seek(start)
            try:unity=stream.read(min(64,node.size-start)).split(b'\0',1)[0].decode('ascii')
            except UnicodeError:continue
            selected=self.source_resources(node,resources);aliases=self.source_aliases(node,selected,index)
            params={'variant':PACKAGE,'unity_version':unity,'asset_file':node.name,'resource_files':list(selected),'resource_aliases':dict(aliases)}
            supplied={name:nodes[name] for name in (node.name,*selected)}
            texture_index=self.package.inspect(supplied,params,context=self._context())
            ordinal=len(groups);groups.append(Group(node.key,unity,selected,aliases,texture_index))
            for texture in texture_index.members:members.append(ArchiveMember(node.key+'-'+texture.key,node.key+'/'+texture.name,texture.size,TextureEntry(ordinal,texture.key)))
        return ArchiveIndex(self.codec_id,tuple(members),Snapshot(index,tuple(groups)))

    def read_members(self,source,index,keys,open_output,config):
        config=configuration(config);fresh=self.checked(source,index,config)
        if type(keys) is not tuple or len(keys)>len(fresh.members) or any(type(k) is not str for k in keys) or len(set(keys))!=len(keys) or not callable(open_output):fail('contract','Native image batch requires bounded unique ordered keys')
        members=tuple(fresh.member(k) for k in keys);nodes=self.streams(RangeReader(source,self.bundle,fresh.state.bundle_index),fresh.state.bundle_index)
        for member in members:
            entry=member.state;native=fresh.state.groups[entry.group].texture_index.member(entry.member_key)
            with open_output(member.key) as output:
                if _aliases(source,output):fail('stream','Image projection output aliases source')
                self.package.project(nodes,native,output)
        self.checked(source,index,config)

    def rebuild(self,source,index,replacements,output,config):
        try:config=configuration(config);replacements=mapping(replacements)
        except ValueError as error:raise GameAssetError('mapping','Unstable scoped native bundle inputs') from error
        fresh=self.checked(source,index,config)
        if _aliases(source,output) or _size(output):fail('stream','Native output must be empty and independent')
        grouped={}
        for key,incoming in replacements.items():
            entry=fresh.member(key).state
            if _aliases(incoming,source) or _aliases(incoming,output):fail('stream','Native replacement aliases source/output')
            grouped.setdefault(entry.group,{})[entry.member_key]=incoming
        nodes=self.streams(RangeReader(source,self.bundle,fresh.state.bundle_index),fresh.state.bundle_index);by_name={n.name:n.key for n in self.bundle.nodes(fresh.state.bundle_index)}
        with ExitStack() as owned:
            def spool():return owned.enter_context(tempfile.SpooledTemporaryFile(max_size=2*1024**2))
            needed=set()
            for ordinal in grouped:
                group=fresh.state.groups[ordinal];params=self.group_config(group,fresh.state.bundle_index);needed.update((params['asset_file'],*group.resources))
            for name in sorted(needed):
                original=nodes[name];size=_size(original);sink=spool()
                for body in self.writer.serialized.blocks(original,0,size):_write(sink,body)
                if _size(sink)!=size:fail('conflict','Captured native node changed size')
                nodes[name]=sink
            self.checked(source,index,config);changes={}
            for ordinal,targets in grouped.items():
                group=fresh.state.groups[ordinal];params=self.group_config(group,fresh.state.bundle_index);names=(params['asset_file'],*group.resources);native={n:nodes[n] for n in names};outputs={n:spool() for n in names}
                checked=self.writer.inspect(native,params,context=self._context())
                if checked.members!=group.texture_index.members:fail('conflict','Native projection changed before write')
                self.writer.rebuild(native,checked,targets,outputs,params,context=self._context())
                for name,sink in outputs.items():
                    if _size(sink)>self.bundle.max_node:fail('limit','Changed private native node exceeds scoped budget')
                    if self.writer.witness(sink)!=self.writer.witness(native[name]):
                        # Subsequent groups sharing a sidecar append to this
                        # cumulative output, never overwrite an earlier edit.
                        previous=nodes[name];nodes[name]=sink;changes[by_name[name]]=sink
                        previous.close()
                    else:sink.close()
            self.checked(source,index,config);self.bundle.rebuild(source,fresh.state.bundle_index,changes,output,{'variant':BUNDLE})
        self.checked(source,index,config)
