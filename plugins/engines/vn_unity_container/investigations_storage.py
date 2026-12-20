# SPDX-License-Identifier: GPL-3.0-only
"""Private exact UnityFS8 storage scope for the installed Investigations build."""
from scriptneko.sdk import GameAssetError,ArchiveIndex,ArchiveMember
from hashlib import sha256
from tempfile import SpooledTemporaryFile
import struct
from .rgba_promotion_storage import AppendUnityFSStorage
from .investigations_rgba_image import UNITY
from .investigations_rgba_image import InvestigationsTextureLayout,fields
from .rgba_promotion_package import RgbaPhysicalPackage
from .rgba_promotion_bundle import RgbaTextureBundle
from .bundle_textures import Group,TextureEntry,Snapshot
from .projection import Projection
from .texture_package import VARIANT as PACKAGE
from .extended_bundle import VARIANT as BUNDLE
from .archive import _write
from .freeze import configuration


class InvestigationsStorage(AppendUnityFSStorage):
    codec_id='vn_unity_container:investigations-private-append-storage'
    qualified_unity_version=UNITY
    scope_formats=(8,)
    scope_flags=(0x243,)

    def _decode(self,raw,expected,method,limit):
        if method not in (2,3):return super()._decode(raw,expected,method,limit)
        from .lz4_block import decode
        return decode(raw,expected,limit,self._check)

    def inspect(self,source,config=None):
        result=super().inspect(source,config);state=result.state
        if any(state.metadata[:16]) or any(state.header_padding+state.data_padding):
            raise GameAssetError('variant','Investigations requires its qualified zero digest and alignment padding')
        return result


class InvestigationsPhysical(InvestigationsTextureLayout,RgbaPhysicalPackage):
    codec_id='vn_unity_container:investigations-private-rgba-physical'
    unity_versions=(UNITY,)
    field_positions=staticmethod(fields)

    def inline_tail(self,source,offset,count):
        if count not in (16,19):return None
        tail=self.serialized.read(source,offset,count)
        return None if any(tail) else tail


class InvestigationsTextureBundle(RgbaTextureBundle):
    codec_id='vn_unity_container:investigations-private-rgba-bundle'
    variant='investigations-unity2022-rgba-append-private-v1'
    storage_type=InvestigationsStorage
    writer_type=InvestigationsPhysical

    def inspect(self,source,config):
        config=configuration(config);self.validate_config(config)
        index=self.bundle.inspect(source,{'variant':BUNDLE});private=self.bundle.nodes(index)
        # Each decoded byte is captured once into an operation-owned seekable
        # spool. Fifty CAB groups may independently hash the same eight native
        # resources; they must not repeatedly decompress the physical source.
        with SpooledTemporaryFile(max_size=2*1024**2) as virtual:
            packed=sha256();expanded=0
            for block in index.state.blocks:
                encoded,body=self.bundle.original_block(source,block)
                packed.update(encoded);_write(virtual,body);expanded+=len(body)
            if expanded!=index.state.expanded or packed.digest()!=index.state.packed_sha256:
                raise GameAssetError('conflict','Decoded native node capture differs from its packed-byte witness')
            self.bundle._checked(source,index,{'variant':BUNDLE})
            nodes={node.name:Projection([(virtual,node.state.offset,node.size)]) for node in private}
            resources=tuple(n.name for n in private if n.name.lower().endswith(('.ress','.resource')))
            members=[];groups=[]
            for node in private:
                if node.size<20 or node.state.flags!=4:continue
                stream=nodes[node.name];stream.seek(0);prefix=stream.read(min(64,node.size))
                version=struct.unpack_from('>I',prefix,8)[0]
                if version not in (17,21,22):continue
                start=48 if version==22 else 20;stream.seek(start)
                try:unity=stream.read(min(64,node.size-start)).split(b'\0',1)[0].decode('ascii')
                except UnicodeError:continue
                selected=self.source_resources(node,resources);aliases=self.source_aliases(node,selected,index)
                params={'variant':PACKAGE,'unity_version':unity,'asset_file':node.name,
                        'resource_files':list(selected),'resource_aliases':dict(aliases)}
                texture_index=self.package.inspect({name:nodes[name] for name in (node.name,*selected)},params,context=self._context())
                ordinal=len(groups);groups.append(Group(node.key,unity,selected,aliases,texture_index))
                for texture in texture_index.members:
                    members.append(ArchiveMember(node.key+'-'+texture.key,node.key+'/'+texture.name,texture.size,TextureEntry(ordinal,texture.key)))
            self.bundle._checked(source,index,{'variant':BUNDLE})
            return ArchiveIndex(self.codec_id,tuple(members),Snapshot(index,tuple(groups)))

    def source_aliases(self,member,resources,index):
        # All actual source aliases were proved relative to their own CAB.
        # Do not expand 50 CAB roots × eight resources beyond the native bound.
        return tuple((alias,resource) for resource in resources
                     for alias in (f'archive:/{resource}',f'archive:/{member.name}/{resource}'))
