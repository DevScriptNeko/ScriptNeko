# SPDX-License-Identifier: GPL-3.0-only
"""English-context gate and canonical edit checks over one unprotected XP3."""
from collections.abc import Mapping
from contextlib import ExitStack,contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from tempfile import TemporaryFile
from types import MappingProxyType

from scriptneko.sdk import (ArchiveIndex,ArchiveMember,GameAssetError,NativeFile,NativePackageContext,
                            RasterImageCodec,decode_png_rgba,native_context_to_dict)
from .archive import XP3ArchiveCodec,CHAIN_VARIANT,MAX_MEMBER,MAX_MEMBERS,_aliases,_empty_output,_size,_write
from .kunado_dictionary import StaticDictionary,VARIANT as DICTIONARY,MAX_BYTES as MAX_DICTIONARY
from . import kunado_language_picker as picker
from . import kunado_revision as revision

CID='vn_kirikiri:kunado-en-package'
VARIANT='kunado-en-unprotected-xp3-v1'
NATIVE=MappingProxyType({'variant':CHAIN_VARIANT})
TEXT=MappingProxyType({'variant':DICTIONARY})
IMAGE=MappingProxyType({'format':'png'})
MAX_TOTAL=16*1024**3
MAX_MARKER=8*1024**2

def fail(code,message):raise GameAssetError(code,message)

def mapping(value,limit):
    if not isinstance(value,Mapping):fail('mapping','Expected a bounded mapping')
    try:
        count=len(value);result={}
        if not 0<=count<=limit:fail('limit','Mapping exceeds its bound')
        for key in value:
            if type(key) is not str or key in result or len(result)>=limit:fail('mapping','Invalid mapping key')
            result[key]=value[key]
        if len(result)!=count or len(value)!=count:fail('mapping','Mapping changed during capture')
        return result
    except (KeyError,TypeError,RuntimeError) as error:raise GameAssetError('mapping','Mapping changed during capture') from error

def unchanged_mapping(value,captured,limit):
    current=mapping(value,limit)
    if set(current)!=set(captured) or any(current[key] is not item for key,item in captured.items()):
        fail('conflict','Package stream mapping changed')

def kind(name):
    parts=PurePosixPath(name).parts
    if len(parts)==3 and parts[:2]==('lang','lang_en') and name.endswith('.tjs'):return 'text'
    if name.endswith('.png'):return 'image'
    return None

@dataclass(frozen=True,slots=True)
class Snapshot:
    native:ArchiveIndex
    source_name:str
    marker_name:str
    marker_size:int
    marker_digest:bytes
    locale_pair:tuple
    variant:str=VARIANT
    revision:str=''

class KunadoEnglishPackage:
    api_version=2
    batch_read_api_version=1
    codec_id=CID
    version='1.0.0'
    can_write=True
    dictionary_type=StaticDictionary
    text_config=TEXT
    supports_picker=False
    def __init__(self,cancellation=None):
        self.native=XP3ArchiveCodec(cancellation);self.text=self.dictionary_type()
        self.image=RasterImageCodec('vn_kirikiri:png')
    @classmethod
    def config(cls,value):
        config=mapping(value,4)
        if 'revision' in config:
            revision.validate_config(cls.supports_picker,config)
        allowed=(VARIANT,picker.VARIANT) if cls.supports_picker else (VARIANT,)
        if (set(config)-{'revision'}!={'variant','archive_file','marker_file'} or type(config['variant']) is not str or config['variant'] not in allowed
                or type(config['archive_file']) is not str or type(config['marker_file']) is not str
                or config['archive_file'].casefold()==config['marker_file'].casefold()):
            fail('config','Select the exact Kunado English archive and marker')
        if config['variant']==picker.VARIANT and (config['archive_file'],config['marker_file'])!=('data.xp3','plugin/addFont.dll'):
            fail('config','The shared picker requires the exact stock Kunado archive and edition marker')
        NativeFile(config['archive_file']);NativeFile(config['marker_file'])
        return config
    @classmethod
    def validate_config(cls,config):cls.config(config)
    @classmethod
    def validate_context(cls,config,*,context):
        cls.config(config)
        if type(context) is not NativePackageContext:fail('context','Package requires a language context')
        data=native_context_to_dict(context)
        if data['source_locale'] not in ('en','en-US'):fail('context','This profile requires English source language')
    def inputs(self,sources,config,context):
        self.validate_context(config,context=context);items=mapping(sources,2)
        if set(items)!={config['archive_file'],config['marker_file']}:fail('sources','Provide the pinned XP3 and edition marker')
        if _aliases(items[config['archive_file']],items[config['marker_file']]):fail('stream','Package inputs must be distinct')
        return items
    @staticmethod
    def pair(context):
        data=native_context_to_dict(context)
        return data['source_locale'],data['target_locale']
    def shape(self,index,config,context):
        self.validate_context(config,context=context)
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id!=CID
                or type(index.api_version) is not int or index.api_version!=1 or type(index.members) is not tuple
                or type(index.state) is not Snapshot or type(index.state.native) is not ArchiveIndex
                or type(index.state.variant) is not str or index.state.variant!=config['variant']
                or type(index.state.revision) is not str or index.state.revision!=config.get('revision','')
                or type(index.state.source_name) is not str or index.state.source_name!=config['archive_file']
                or type(index.state.marker_name) is not str or index.state.marker_name!=config['marker_file']
                or type(index.state.marker_size) is not int or not 0<index.state.marker_size<=MAX_MARKER
                or type(index.state.marker_digest) is not bytes or len(index.state.marker_digest)!=32
                or type(index.state.locale_pair) is not tuple or len(index.state.locale_pair)!=2
                or any(type(v) is not str for v in index.state.locale_pair) or index.state.locale_pair!=self.pair(context)
                or index.members is not index.state.native.members):fail('index','Invalid Kunado package snapshot')
        lookup=object.__getattribute__(index,'_members_by_key')
        if type(lookup) is not MappingProxyType or len(lookup)!=len(index.members):fail('index','Invalid package lookup')
        for member in index.members:
            if type(member) is not ArchiveMember or type(member.key) is not str or lookup.get(member.key) is not member:
                fail('index','Package lookup changed')
        return (index.state,index.members,lookup,index.state.native)
    def marker(self,stream):
        length=_size(stream)
        if not 0<length<=MAX_MARKER:fail('limit','Edition marker exceeds its bound')
        digest=sha256()
        for block in self.native._blocks(stream,0,length):digest.update(block)
        if _size(stream)!=length:fail('conflict','Edition marker changed during hashing')
        return length,digest.digest()
    def checked(self,source,marker,index,config,context):
        seal=self.shape(index,config,context)
        if self.marker(marker)!=(index.state.marker_size,index.state.marker_digest):fail('conflict','Edition marker changed')
        self.native._checked(source,seal[3],NATIVE)
        return seal
    def unchanged(self,index,config,context,seal):
        now=self.shape(index,config,context)
        if any(a is not b for a,b in zip(now,seal,strict=True)):fail('index','Package snapshot changed')
    def inspect(self,sources,config,*,context):
        original_config=config;config=self.config(config);items=self.inputs(sources,config,context);initial=self.pair(context)
        marker=items[config['marker_file']];marker_proof=self.marker(marker)
        native=self.native.inspect(items[config['archive_file']],NATIVE)
        if 'revision' in config:
            revision.verify(self,items[config['archive_file']],native,marker_proof)
        if not any(kind(m.name)=='text' for m in native.members):fail('variant','English dictionary members are absent')
        if config['variant']==picker.VARIANT:
            from .kunado_display_tables import DisplayTable
            from scriptneko.sdk import FormatError
            matches=[m for m in native.members if m.name.casefold()==picker.PATH.casefold()]
            if len(matches)!=1 or matches[0].name!=picker.PATH or matches[0].size>96*1024:
                fail('variant','Expected one bounded Kunado picker')
            raw=self.original(items[config['archive_file']],native,matches[0].key)
            try:
                DisplayTable().parse(raw,{'table':picker.TABLE})
            except FormatError as error:
                raise GameAssetError('variant','The selected Kunado language picker differs') from error
        if self.marker(marker)!=marker_proof:fail('conflict','Edition marker changed during inspection')
        unchanged_mapping(sources,items,2)
        if self.config(original_config)!=config:fail('conflict','Package configuration changed')
        self.validate_context(config,context=context)
        if self.pair(context)!=initial:fail('context','Language context changed')
        return ArchiveIndex(CID,native.members,Snapshot(native,config['archive_file'],config['marker_file'],*marker_proof,initial,config['variant'],config.get('revision','')))
    def read_member(self,sources,index,member_key,output,config,*,context):
        original_config=config;config=self.config(config);items=self.inputs(sources,config,context);source=items[config['archive_file']];marker=items[config['marker_file']]
        seal=self.shape(index,config,context)
        if self.marker(marker)!=(index.state.marker_size,index.state.marker_digest):fail('conflict','Edition marker changed')
        if type(member_key) is not str:fail('unknown_member','Member key must be a string')
        index.member(member_key)  # Unchanged members are needed for host verification.
        if _aliases(source,output) or _aliases(marker,output):fail('stream','Output aliases source')
        self.native.read_member(source,seal[3],member_key,output,NATIVE)
        if self.marker(marker)!=(index.state.marker_size,index.state.marker_digest):fail('conflict','Edition marker changed')
        unchanged_mapping(sources,items,2)
        if self.config(original_config)!=config:fail('conflict','Package configuration changed')
        self.unchanged(index,config,context,seal)
    def read_members(self,sources,index,member_keys,open_output,config,*,context):
        """Provisional batch, with all archive bodies and edition marker pinned."""
        original_config=config;config=self.config(config);items=self.inputs(sources,config,context)
        source,marker=items[config['archive_file']],items[config['marker_file']]
        seal=self.checked(source,marker,index,config,context)
        if not callable(open_output):fail('contract','Batch output factory is required')
        @contextmanager
        def output(key):
            with open_output(key) as writer:
                if _aliases(marker,writer):fail('stream','Batch output aliases edition marker')
                yield writer
        primary=None
        try:self.native.read_members(source,seal[3],member_keys,output,NATIVE)
        except BaseException as error:
            primary=error
            raise
        finally:
            try:
                unchanged_mapping(sources,items,2)
                if self.config(original_config)!=config:fail('conflict','Package configuration changed')
                self.unchanged(index,config,context,seal)
                if self.marker(marker)!=(index.state.marker_size,index.state.marker_digest):fail('conflict','Edition marker changed')
            except BaseException as error:
                if primary is None:raise
                primary.add_note('Kunado package batch closure also failed: '+type(error).__name__)
    def stable_bytes(self,stream,limit):
        length=_size(stream)
        if length>limit:fail('limit','Replacement exceeds its native bound')
        raw=self.native._read(stream,0,length)
        if _size(stream)!=length or self.native._read(stream,0,length)!=raw:fail('conflict','Replacement changed during capture')
        return raw
    def original(self,source,native,key):
        sink=BytesIO();self.native.read_member(source,native,key,sink,NATIVE)
        return sink.getvalue()
    def text_format(self,name):
        return (self.text,self.text_config) if kind(name)=='text' else None

    def text_edit(self,original,candidate,formatter,cfg):
        try:
            before=formatter.parse(original,cfg);after=formatter.parse(candidate,cfg)
            if tuple(u.key for u in before.units)!=tuple(u.key for u in after.units):fail('integrity','Dictionary unit identities changed')
            changes={a.key:b.source for a,b in zip(before.units,after.units,strict=True) if a.source!=b.source}
            if formatter.render(before,changes,cfg)!=candidate:fail('integrity','Dictionary opaque data changed')
        except GameAssetError:raise
        except Exception as error:raise GameAssetError('integrity','Dictionary replacement is not canonical') from error
    def image_format(self,name):
        return (self.image,IMAGE) if kind(name)=='image' else None
    def image_edit(self,original,candidate,image,config):
        before=image.decode(original,config);after=image.decode(candidate,config)
        if ([(f.frame_id,f.width,f.height) for f in before.frames]
                !=[(f.frame_id,f.width,f.height) for f in after.frames]):fail('integrity','Image frame identities changed')
        changes={}
        for a,b in zip(before.frames,after.frames,strict=True):
            if decode_png_rgba(a.png)!=decode_png_rgba(b.png):changes[a.frame_id]=b.png
        if image.encode(before,changes,config)!=candidate:fail('integrity','Image opaque data changed')
    def verify_inputs(self,proofs):
        for incoming,length,digest in proofs:
            if _size(incoming)!=length:fail('conflict','Replacement length changed')
            current=sha256()
            for chunk in self.native._blocks(incoming,0,length):current.update(chunk)
            if current.digest()!=digest or _size(incoming)!=length:fail('conflict','Replacement changed during rebuild')
    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        original_config=config;config=self.config(config);items=self.inputs(sources,config,context)
        changes=mapping(replacements,MAX_MEMBERS);outs=mapping(outputs,2);name=config['archive_file'];marker_name=config['marker_file']
        if set(outs)!={name,marker_name}:fail('sources','Provide outputs for XP3 and marker')
        source,marker,output,marker_out=items[name],items[marker_name],outs[name],outs[marker_name]
        _empty_output(source,output);_empty_output(marker,marker_out)
        if _aliases(source,marker_out) or _aliases(marker,output) or _aliases(output,marker_out):fail('stream','Package streams must be distinct')
        seal=self.checked(source,marker,index,config,context);total=0
        replay = revision.verify(self,source,seal[3],self.marker(marker)) if 'revision' in config else None
        with ExitStack() as stack:
            pinned={};proofs=[]
            for key,incoming in changes.items():
                if any(_aliases(incoming,s) for s in (source,marker,output,marker_out)):fail('stream','Replacement aliases native input or output')
                member=index.member(key);text=self.text_format(member.name)
                if config['variant']==picker.VARIANT and member.name==picker.PATH:
                    from .kunado_display_tables import DisplayTable
                    text=DisplayTable(),{'table':picker.TABLE}
                image=self.image_format(member.name)
                if text is None and image is None:fail('unknown_member','Replacement is outside this profile')
                limit=MAX_DICTIONARY if text is not None else MAX_MEMBER
                candidate=self.stable_bytes(incoming,limit);total+=len(candidate)
                if total>MAX_TOTAL:fail('limit','Replacement data exceeds the package bound')
                # The canonical stock spelling may differ from equivalent
                # user bytes. The stability proof always binds the latter.
                proof = (incoming,len(candidate),sha256(candidate).digest())
                if replay is not None:
                    candidate = revision.canonical(self,replay,key,candidate,text,image)
                else:
                    original=self.original(source,seal[3],key)
                    if text is not None:self.text_edit(original,candidate,*text)
                    else:self.image_edit(original,candidate,*image)
                try:
                    temp=stack.enter_context(TemporaryFile())
                    if temp.write(candidate)!=len(candidate) or temp.tell()!=len(candidate):fail('stream','Short staged replacement write')
                    temp.seek(0)
                    if temp.read()!=candidate:fail('integrity','Staged replacement differs')
                    temp.seek(0)
                except OSError as error:raise GameAssetError('storage','Cannot stage verified replacement') from error
                pinned[key]=temp;proofs.append(proof)
            self.unchanged(index,config,context,seal)
            self.verify_inputs(proofs)
            if replay is not None:
                revision.rebuild(self,source,seal[3],pinned,output,replay)
            else:
                self.native.rebuild(source,seal[3],pinned,output,NATIVE)
            written=0;copied=sha256()
            for block in self.native._blocks(marker,0,index.state.marker_size):
                copied.update(block);written=_write(marker_out,block,written)
            if written!=index.state.marker_size or copied.digest()!=index.state.marker_digest:
                fail('integrity','Edition marker copy differs')
            self.verify_inputs(proofs)
            unchanged_mapping(sources,items,2);unchanged_mapping(replacements,changes,MAX_MEMBERS);unchanged_mapping(outputs,outs,2)
            if self.config(original_config)!=config:fail('conflict','Package configuration changed')
            self.unchanged(index,config,context,seal)
            if self.marker(marker)!=(index.state.marker_size,index.state.marker_digest):fail('conflict','Edition marker changed')
            self.native._checked(source,seal[3],NATIVE)
