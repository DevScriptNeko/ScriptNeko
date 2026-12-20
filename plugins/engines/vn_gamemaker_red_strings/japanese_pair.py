# SPDX-License-Identifier: GPL-3.0-only
"""Exact EN or JA loose text pairs, with explicit language admission.

No game behavior is executed. Output names remain the original game slots.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import io
import os
from types import MappingProxyType

from scriptneko.sdk import (ArchiveIndex,ArchiveMember,Cancellation,FormatError,
                            GameAssetError,NativePackageContext,native_context_to_dict)
from .table import LocalizedTable,VARIANT as TABLE,MAX_BYTES

CID='vn_gamemaker_red_strings:japanese-pair'
VARIANT='ja-percent-key-table-pair-v1'
NAMES=('lang_jp.ini','lang_extra_jp.ini')
EN_CID='vn_gamemaker_red_strings:english-pair'
EN_VARIANT='en-percent-key-table-pair-v1'
EN_NAMES=('lang_en.ini','lang_extra_en.ini')
KEYS=('main','extra')
CHUNK=65536

def fail(code,message):raise GameAssetError(code,message)

def mapping(value,maximum):
    if not isinstance(value,Mapping):fail('mapping','Expected a bounded mapping')
    try:
        count=len(value)
        if not 0<=count<=maximum:fail('mapping','Mapping exceeds its bound')
        result={}
        for key,item in value.items():
            if type(key) is not str or key in result or len(result)>=maximum:
                fail('mapping','Mapping keys are not unique bounded strings')
            result[key]=item
        if len(result)!=count:fail('mapping','Mapping changed during capture')
        return result
    except (AttributeError,OSError,TypeError,ValueError) as error:
        if isinstance(error,GameAssetError):raise
        raise GameAssetError('mapping','Mapping could not be captured') from error

def aliases(a,b):
    if a is b:return True
    try: left,right=a.fileno(),b.fileno()
    except (AttributeError,io.UnsupportedOperation):return False
    except (OSError,TypeError,ValueError) as error:raise GameAssetError('stream','Cannot check stream identity') from error
    if type(left) is not int or type(right) is not int or min(left,right)<0:fail('stream','Invalid stream identity')
    x,y=os.fstat(left),os.fstat(right)
    return left==right or bool(x.st_ino and y.st_ino and (x.st_dev,x.st_ino)==(y.st_dev,y.st_ino))

@dataclass(frozen=True,slots=True)
class Snapshot:
    sizes:tuple
    digests:tuple
    locale_pair:tuple

def _shape(index,codec_id,names,source_locale):
    if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id!=codec_id
            or type(index.api_version) is not int or index.api_version!=1):
        fail('index','Foreign language-pair snapshot')
    state=index.state
    if type(state) is not Snapshot or type(index.members) is not tuple or len(index.members)!=2:
        fail('index','Invalid language-pair snapshot')
    if (type(state.sizes) is not tuple or len(state.sizes)!=2 or
        any(type(n) is not int or not 0<n<=MAX_BYTES for n in state.sizes) or
        type(state.digests) is not tuple or len(state.digests)!=2 or
        any(type(d) is not bytes or len(d)!=32 for d in state.digests) or
        type(state.locale_pair) is not tuple or len(state.locale_pair)!=2 or
        any(type(value) is not str for value in state.locale_pair) or state.locale_pair[0]!=source_locale):
        fail('index','Invalid language-pair proof')
    native_context_to_dict(NativePackageContext(*state.locale_pair))
    rows=[]
    for member,key,name,size in zip(index.members,KEYS,names,state.sizes,strict=True):
        if (type(member) is not ArchiveMember or type(member.key) is not str or type(member.name) is not str
                or type(member.size) is not int or member.state is not None
                or (member.key,member.name,member.size)!=(key,name,size)):
            fail('index','Language-pair member identity changed')
        rows.append((member.key,member.name,member.size))
    lookup=object.__getattribute__(index,'_members_by_key')
    if type(lookup) is not MappingProxyType or set(lookup)!=set(KEYS) or any(lookup[k] is not m for k,m in zip(KEYS,index.members)):
        fail('index','Language-pair lookup changed')
    return (state.sizes,state.digests,tuple(rows),state.locale_pair,lookup)

def shape(index,codec_id,names,source_locale):
    try:return _shape(index,codec_id,names,source_locale)
    except (AttributeError,TypeError,ValueError) as error:
        if isinstance(error,GameAssetError):raise
        raise GameAssetError('index','Malformed language-pair snapshot') from error

def unchanged(index,seal,codec_id,names,source_locale):
    current=shape(index,codec_id,names,source_locale)
    if current[:4]!=seal[:4] or current[4] is not seal[4]:fail('index','Language-pair snapshot changed')

class JapanesePair:
    api_version=2
    codec_id=CID
    version='1.0.0'
    can_write=True
    variant=VARIANT
    names=NAMES
    source_locale='ja'

    def __init__(self,cancellation=None):self.cancellation=cancellation or Cancellation()
    def check(self):self.cancellation.check()

    def validate_config(self,config):
        if mapping(config,1)!={'variant':self.variant}:fail('config','Select the exact language table-pair variant')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:fail('context','Language tables require an explicit language context')
        try:value=native_context_to_dict(context)
        except AttributeError as error:raise GameAssetError('context','Language context is missing a field') from error
        if value['source_locale']!=self.source_locale:fail('context','Project source language must match the selected game language slot')

    def inputs(self,sources,config,context):
        self.validate_context(config,context=context);streams=mapping(sources,2)
        if set(streams)!=set(self.names) or aliases(streams[self.names[0]],streams[self.names[1]]):
            fail('sources','Provide the two distinct selected language files')
        return streams

    def read(self,stream):
        try:
            saved=stream.tell();stream.seek(0,2);size=stream.tell()
            if type(saved) is not int or type(size) is not int or not 0<=saved<=size<=MAX_BYTES:
                fail('limit','Native text exceeds the bounded stream size')
            stream.seek(0)
            if stream.tell()!=0:fail('stream','Text seek was redirected')
            out=bytearray()
            while len(out)<size:
                self.check()
                if stream.tell()!=len(out):fail('stream','Text position changed')
                count=min(CHUNK,size-len(out));part=stream.read(count)
                if type(part) is not bytes or not part or len(part)>count:fail('stream','Short or redirected text read')
                out.extend(part)
                if stream.tell()!=len(out):fail('stream','Text read was redirected')
            if stream.tell()!=size or stream.read(1)!=b'':fail('stream','Text extent changed during read')
            stream.seek(saved)
            return bytes(out)
        except InterruptedError:raise
        except (AttributeError,OSError,TypeError,ValueError) as error:
            if isinstance(error,GameAssetError):raise
            raise GameAssetError('stream','Native text stream is not seekable') from error

    def fresh(self,streams,context):
        initial=native_context_to_dict(context)
        raw=tuple(self.read(streams[name]) for name in self.names)
        if any(not value for value in raw):fail('source','Native language tables cannot be empty')
        # Qualify both complete physical files before admitting the package.
        adapter=LocalizedTable(self.cancellation)
        try:
            for value in raw:adapter.parse(value,{'variant':TABLE})
        except FormatError as error:raise GameAssetError(error.diagnostic.code,'Unsupported language table') from error
        if native_context_to_dict(context)!=initial:fail('context','Language context changed during capture')
        state=Snapshot(tuple(map(len,raw)),tuple(sha256(value).digest() for value in raw),
                       (initial['source_locale'],initial['target_locale']))
        index=ArchiveIndex(self.codec_id,tuple(ArchiveMember(key,name,len(value)) for key,name,value in zip(KEYS,self.names,raw)),state)
        self.stable(streams,raw)
        if native_context_to_dict(context)!=initial:fail('context','Language context changed during capture')
        return index,raw

    def stable(self,streams,raw):
        if tuple(self.read(streams[name]) for name in self.names)!=raw:fail('conflict','Native language source changed')

    def shape(self,index):return shape(index,self.codec_id,self.names,self.source_locale)
    def unchanged(self,index,seal):unchanged(index,seal,self.codec_id,self.names,self.source_locale)

    def inspect(self,sources,config,*,context):
        streams=self.inputs(sources,config,context)
        result=self.fresh(streams,context)[0];self.validate_context(config,context=context)
        pair=native_context_to_dict(context)
        if (pair['source_locale'],pair['target_locale'])!=result.state.locale_pair:fail('context','Language context changed')
        return result

    def checked(self,streams,index,context):
        original=self.shape(index);fresh,raw=self.fresh(streams,context)
        if self.shape(fresh)[:4]!=original[:4]:fail('conflict','Language-pair source or context changed')
        self.unchanged(index,original)
        return original,raw

    def empty(self,stream):
        try:
            if type(stream.tell()) is not int or stream.tell()!=0:fail('stream','Output must start at position zero')
            stream.seek(0,2)
            if type(stream.tell()) is not int or stream.tell()!=0:fail('stream','Output must be empty')
            stream.seek(0)
        except (AttributeError,OSError,TypeError,ValueError) as error:
            if isinstance(error,GameAssetError):raise
            raise GameAssetError('stream','Output must be seekable and writable') from error

    def output(self,stream,raw):
        self.empty(stream)
        for i in range(0,len(raw),CHUNK):
            self.check();part=raw[i:i+CHUNK]
            written=stream.write(part)
            if type(written) is not int or written!=len(part) or stream.tell()!=i+len(part):fail('stream','Short language output write')
        if stream.tell()!=len(raw):fail('stream','Language output position changed')
        stream.seek(0,2)
        if stream.tell()!=len(raw):fail('stream','Language output extent changed')

    def read_member(self,sources,index,member_key,output,config,*,context):
        streams=self.inputs(sources,config,context);seal,raw=self.checked(streams,index,context)
        if member_key not in KEYS or type(member_key) is not str:fail('unknown_member','Unknown language member')
        if any(aliases(output,s) for s in streams.values()):fail('stream','Output aliases a native source')
        self.output(output,raw[KEYS.index(member_key)]);self.stable(streams,raw);self.validate_context(config,context=context)
        pair=native_context_to_dict(context)
        if (pair['source_locale'],pair['target_locale'])!=seal[3]:fail('context','Language context changed')
        self.unchanged(index,seal)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        streams=self.inputs(sources,config,context);changes=mapping(replacements,2);outputs=mapping(outputs,2)
        if set(changes)-set(KEYS) or set(outputs)!=set(self.names):fail('sources','Unexpected language replacements or outputs')
        all_streams=[*streams.values(),*outputs.values(),*changes.values()]
        if any(aliases(a,b) for i,a in enumerate(all_streams) for b in all_streams[i+1:]):fail('stream','Language streams must not alias')
        for output in outputs.values():self.empty(output)
        seal,raw=self.checked(streams,index,context);adapter=LocalizedTable(self.cancellation);result=list(raw)
        for key,stream in changes.items():
            ordinal=KEYS.index(key);candidate=self.read(stream)
            if self.read(stream)!=candidate:fail('conflict','Language replacement changed')
            try:
                baseline=adapter.parse(raw[ordinal],{'variant':TABLE});edited=adapter.parse(candidate,{'variant':TABLE})
                if [u.key for u in baseline.units]!=[u.key for u in edited.units]:fail('identity','Language table keys changed')
                diff={a.key:b.source for a,b in zip(baseline.units,edited.units,strict=True) if a.source!=b.source}
                if adapter.render(baseline,diff,{'variant':TABLE})!=candidate:fail('integrity','Language replacement changes opaque data')
            except FormatError as error:raise GameAssetError(error.diagnostic.code,'Unsafe language replacement') from error
            result[ordinal]=candidate
        self.stable(streams,raw)
        for name,value in zip(self.names,result):self.output(outputs[name],value)
        self.stable(streams,raw);self.validate_context(config,context=context)
        pair=native_context_to_dict(context)
        if (pair['source_locale'],pair['target_locale'])!=seal[3]:fail('context','Language context changed')
        self.unchanged(index,seal)

class EnglishPair(JapanesePair):
    codec_id=EN_CID
    variant=EN_VARIANT
    names=EN_NAMES
    source_locale='en'
