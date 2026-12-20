# SPDX-License-Identifier: GPL-3.0-only
"""Private native message leaf for a later inseparable catalogue package."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from .investigations_metadata import load as load_metadata
from scriptneko.sdk import ArchiveIndex,GameAssetError,FormatError
from .letter_xml_archive import CabSidecarArchive
from .investigations_storage import InvestigationsStorage
from .investigations_qualified_text import InvestigationsQualifiedText,VARIANT as TEXT,native
from .investigations_rgba_image import UNITY,fail
from .extended_bundle import VARIANT as BUNDLE
from .archive import _aliases,_size
from .freeze import configuration,mapping
from .snapshot import same


class MessageArchive(CabSidecarArchive):
    unity_version=UNITY
    codec_id='vn_unity_container:investigations-private-native-message'
    variant='investigations-unity2022-native-message-leaf-v1'


@dataclass(frozen=True)
class MessageSnapshot:
    bundle_index:ArchiveIndex
    legacy_index:ArchiveIndex
    game:str


class InvestigationsMessageBundle:
    api_version,version,can_write,batch_read_api_version=1,'1.0.0',True,1
    codec_id='vn_unity_container:investigations-private-message-bundle'

    def __init__(self,game,cancellation=None):
        if game not in ('gk1','gk2'):fail('config','Exact native Investigations game required')
        self.game=game;self.variant='investigations-'+game+'-native-message-bundle-v1'
        self.legacy=MessageArchive(cancellation);self.bundle=InvestigationsStorage(cancellation)
        self.format=InvestigationsQualifiedText();self.text_config={'variant':TEXT,'game':game}
        self.empty=load_metadata('investigations_legacy_empty.json')

    def validate_config(self,config):
        if dict(configuration(config))!={'variant':self.variant}:fail('config','Select exact native message bundle variant')

    def _digest(self,source):
        index=self.bundle.inspect(source,{'variant':BUNDLE});return index.state.size,index.state.source_sha256

    def inspect(self,source,config):
        self.validate_config(config);outer=self.bundle.inspect(source,{'variant':BUNDLE})
        raw=self.legacy._capture(source)
        if (len(raw),sha256(raw).digest())!=(outer.state.size,outer.state.source_sha256):fail('conflict','Message capture differs from complete native source witness')
        index,stream,_captured,_outer=self.legacy._open(raw);members=[]
        for member in index.members:
            original=index.state.inner_index.member(member.key)
            body=self.legacy.inner.read(stream,index.state.inner_index.state.data_offset+original.state.relative_offset,original.size)
            try:self.format.parse(body,self.text_config)
            except FormatError:
                asset=native(body);name=body[4:4+int.from_bytes(body[:4],'little')].decode('utf8')
                if self.game!='gk2' or self.empty.get(name)!=sha256(asset.body).hexdigest():
                    fail('variant','Unknown noncanonical message object cannot be silently omitted')
                continue
            members.append(member)
        if self._digest(source)!=(outer.state.size,outer.state.source_sha256):fail('conflict','Message source changed during native selection')
        return ArchiveIndex(self.codec_id,tuple(members),MessageSnapshot(outer,index,self.game))

    def checked(self,source,index,config):
        fresh=self.inspect(source,config)
        if (type(index) is not ArchiveIndex or not same(index,fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail('snapshot','Native message source or full typed snapshot changed')
        return fresh

    def read_members(self,source,index,keys,open_output,config):
        fresh=self.checked(source,index,config)
        if type(keys) is not tuple or len(set(keys))!=len(keys) or not callable(open_output):fail('contract','Ordered unique native message keys required')
        for key in keys:fresh.member(key)
        self.legacy.read_members(source,fresh.state.legacy_index,keys,open_output,{'variant':self.legacy.variant})
        self.checked(source,index,config)

    def read_member(self,source,index,key,output,config):
        from .somnium2_rgba_package import Borrowed
        self.read_members(source,index,(key,),lambda _:Borrowed(output),config)

    def rebuild(self,source,index,replacements,output,config):
        fresh=self.checked(source,index,config);changes=mapping(replacements,len(fresh.members))
        if _aliases(source,output) or _size(output):fail('stream','Native message output must be empty and independent')
        from .somnium2_rgba_package import Borrowed
        originals={key:BytesIO() for key in changes}
        for key in changes:fresh.member(key)
        self.legacy.read_members(source,fresh.state.legacy_index,tuple(changes),lambda key:Borrowed(originals[key]),{'variant':self.legacy.variant})
        frozen={}
        for key,incoming in changes.items():
            fresh.member(key)
            if _aliases(incoming,source) or _aliases(incoming,output):fail('stream','Native message replacement aliases source/output')
            size=_size(incoming)
            if not 1<=size<=8*1024**2:fail('limit','Native message object exceeds its explicit byte budget')
            raw=self.legacy.inner.read(incoming,0,size)
            if self.legacy.inner.read(incoming,0,size)!=raw or _size(incoming)!=size:fail('conflict','Native message replacement changed during capture')
            before=self.format.parse(originals[key].getvalue(),self.text_config);after=self.format.parse(raw,self.text_config)
            if [unit.key for unit in before.units]!=[unit.key for unit in after.units]:fail('metadata','Native message unit identity cannot change')
            targets={unit.key:unit.source for unit in after.units}
            if self.format.render(before,targets,self.text_config)!=raw:fail('metadata','Native message changed outside editable dialogue fields')
            frozen[key]=BytesIO(raw)
        self.legacy.rebuild(source,fresh.state.legacy_index,frozen,output,{'variant':self.legacy.variant})
        self.checked(source,index,config)
