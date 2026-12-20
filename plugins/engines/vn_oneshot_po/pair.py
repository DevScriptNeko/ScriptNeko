# SPDX-License-Identifier: GPL-3.0-only
"""Bounded English-slot PO projection; never executes Ruby or game scripts."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import io
import os
from types import MappingProxyType

from scriptneko.sdk import (ArchiveIndex,ArchiveMember,Cancellation,FormatError,
                            GameAssetError,NativePackageContext,native_context_to_dict)
from .po import LIMIT,parse,plain,split_source,quote_parts
from .projection import EnglishProjection,VARIANT as FORMAT,encode

CID='vn_oneshot_po:english-slot'
VARIANT='referenced-source-po-to-english-slot-v1'
NAMES=('Languages/es.po','Languages/en.po')
MEMBER='scriptneko-english-view.json'
CHUNK=65536

def fail(code,message):raise GameAssetError(code,message)

def mapping(value,maximum):
    if not isinstance(value,Mapping):fail('mapping','Expected a bounded mapping')
    try:
        count=len(value)
        if not 0<=count<=maximum:fail('mapping','Mapping exceeds its bound')
        result={}
        for key,item in value.items():
            if type(key) is not str or key in result or len(result)>=maximum:fail('mapping','Invalid mapping key')
            result[key]=item
        if len(result)!=count:fail('mapping','Mapping changed during capture')
        return result
    except (AttributeError,OSError,TypeError,ValueError) as error:
        if isinstance(error,GameAssetError):raise
        raise GameAssetError('mapping','Mapping cannot be captured') from error

def aliases(a,b):
    if a is b:return True
    try:x,y=a.fileno(),b.fileno()
    except (AttributeError,io.UnsupportedOperation):return False
    except (OSError,TypeError,ValueError) as error:raise GameAssetError('stream','Cannot check stream identity') from error
    if type(x) is not int or type(y) is not int or min(x,y)<0:fail('stream','Invalid file descriptor')
    a,b=os.fstat(x),os.fstat(y)
    return x==y or bool(a.st_ino and b.st_ino and (a.st_dev,a.st_ino)==(b.st_dev,b.st_ino))

@dataclass(frozen=True,slots=True)
class Snapshot:
    sizes:tuple
    digests:tuple
    locale_pair:tuple
    view_size:int
    view_hash:bytes

def shape(index):
    try:
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id!=CID
                or type(index.api_version) is not int or index.api_version!=1 or type(index.state) is not Snapshot
                or type(index.members) is not tuple or len(index.members)!=1):fail('index','Invalid PO package snapshot')
        s=index.state
        if (type(s.sizes) is not tuple or len(s.sizes)!=2 or any(type(x) is not int or not 0<x<=LIMIT for x in s.sizes)
                or type(s.digests) is not tuple or len(s.digests)!=2 or any(type(x) is not bytes or len(x)!=32 for x in s.digests)
                or type(s.locale_pair) is not tuple or len(s.locale_pair)!=2 or any(type(x) is not str for x in s.locale_pair)
                or s.locale_pair[0]!='en' or type(s.view_size) is not int or not 0<s.view_size<=16*1024*1024
                or type(s.view_hash) is not bytes or len(s.view_hash)!=32):fail('index','Invalid PO snapshot proof')
        native_context_to_dict(NativePackageContext(*s.locale_pair))
        m=index.members[0]
        if (type(m) is not ArchiveMember or type(m.key) is not str or type(m.name) is not str or type(m.size) is not int
                or (m.key,m.name,m.size,m.state)!=('view',MEMBER,s.view_size,None)):fail('index','Invalid PO view identity')
        lookup=object.__getattribute__(index,'_members_by_key')
        if type(lookup) is not MappingProxyType or set(lookup)!={'view'} or lookup['view'] is not m:fail('index','Invalid PO lookup')
        return (s.sizes,s.digests,s.locale_pair,s.view_size,s.view_hash,lookup)
    except (AttributeError,TypeError,ValueError) as error:
        if isinstance(error,GameAssetError):raise
        raise GameAssetError('index','Malformed PO package snapshot') from error

def unchanged(index,seal):
    now=shape(index)
    if now[:5]!=seal[:5] or now[5] is not seal[5]:fail('index','PO snapshot changed')

def project(source_raw,english_raw):
    try:source=parse(source_raw);english=parse(english_raw,require_hash_free=True)
    except (ValueError,UnicodeError) as error:raise GameAssetError('format','Unsupported or unsafe PO input') from error
    rows=[]
    for key,row in source.items():
        if not row.referenced or not row.source_literal_safe:continue
        parts=split_source(row.source)
        if parts is None:continue
        prefix,body=parts
        existing=english.get(key)
        if existing is not None and existing.source!=row.source:fail('collision','English slot has a conflicting CRC key')
        if existing is not None and (not existing.source_literal_safe or not existing.target_literal_safe or not existing.target.startswith(prefix)
                                     or not plain(existing.target[len(prefix):])):continue
        rows.append([f'{key:08x}',prefix,body,existing.target[len(prefix):] if existing is not None else None])
    try:return encode(rows)
    except FormatError as error:raise GameAssetError(error.diagnostic.code,'Invalid safe PO projection') from error

class EnglishSlot:
    api_version=2
    codec_id=CID
    version='1.0.0'
    can_write=True
    def __init__(self,cancellation=None):self.cancellation=cancellation or Cancellation()
    def check(self):self.cancellation.check()
    @staticmethod
    def validate_config(config):
        if mapping(config,1)!={'variant':VARIANT}:fail('config','Select the exact English PO slot')
    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:fail('context','PO package requires a language context')
        try:value=native_context_to_dict(context)
        except AttributeError as error:raise GameAssetError('context','Language context is incomplete') from error
        if value['source_locale']!='en':fail('context','PO source locale must be English')
    def inputs(self,sources,config,context):
        self.validate_context(config,context=context);streams=mapping(sources,2)
        if set(streams)!=set(NAMES) or aliases(streams[NAMES[0]],streams[NAMES[1]]):fail('sources','Provide both distinct PO files')
        return streams
    def read(self,stream,maximum=LIMIT):
        try:
            saved=stream.tell();stream.seek(0,2);size=stream.tell()
            if type(saved) is not int or type(size) is not int or not 0<=saved<=size<=maximum:fail('limit','PO stream exceeds its size bound')
            stream.seek(0);out=bytearray()
            while len(out)<size:
                self.check();count=min(CHUNK,size-len(out))
                if stream.tell()!=len(out):fail('stream','PO stream position changed')
                part=stream.read(count)
                if type(part) is not bytes or not part or len(part)>count:fail('stream','Invalid PO read')
                out.extend(part)
                if stream.tell()!=len(out):fail('stream','PO read was redirected')
            if stream.read(1)!=b'':fail('stream','PO extent changed')
            stream.seek(saved);return bytes(out)
        except InterruptedError:raise
        except (AttributeError,OSError,TypeError,ValueError) as error:
            if isinstance(error,GameAssetError):raise
            raise GameAssetError('stream','PO stream is not seekable') from error
    def stable(self,streams,raw):
        if tuple(self.read(streams[n]) for n in NAMES)!=raw:fail('conflict','Original PO data changed')
    def fresh(self,streams,context):
        initial=native_context_to_dict(context);raw=tuple(self.read(streams[n]) for n in NAMES)
        if any(not x for x in raw):fail('source','Both original PO files must be nonempty')
        if not raw[1].endswith((b'\n',b'\r')):fail('format','English PO must end at a line boundary')
        view=project(*raw);state=Snapshot(tuple(map(len,raw)),tuple(sha256(x).digest() for x in raw),
            (initial['source_locale'],initial['target_locale']),len(view),sha256(view).digest())
        index=ArchiveIndex(CID,(ArchiveMember('view',MEMBER,len(view)),),state)
        self.stable(streams,raw)
        if native_context_to_dict(context)!=initial:fail('context','Language context changed')
        return index,raw,view
    def inspect(self,sources,config,*,context):
        streams=self.inputs(sources,config,context);index,_,_=self.fresh(streams,context);self.validate_context(config,context=context)
        if tuple(native_context_to_dict(context).values())!=index.state.locale_pair:fail('context','Language context changed')
        return index
    def checked(self,streams,index,context):
        seal=shape(index);fresh,raw,view=self.fresh(streams,context)
        if shape(fresh)[:5]!=seal[:5]:fail('conflict','PO source or language context changed')
        unchanged(index,seal);return seal,raw,view
    def empty(self,out):
        try:
            if type(out.tell()) is not int or out.tell()!=0:fail('stream','PO output position is invalid')
            out.seek(0,2)
            if out.tell()!=0:fail('stream','PO output must be empty')
            out.seek(0)
        except (AttributeError,OSError,TypeError,ValueError) as error:
            if isinstance(error,GameAssetError):raise
            raise GameAssetError('stream','PO output is not seekable') from error
    def write(self,out,raw):
        self.empty(out)
        for start in range(0,len(raw),CHUNK):
            self.check();part=raw[start:start+CHUNK];written=out.write(part)
            if type(written) is not int or written!=len(part) or out.tell()!=start+len(part):fail('stream','Invalid PO output write')
        out.seek(0,2)
        if out.tell()!=len(raw):fail('stream','Invalid PO output extent')
    def final(self,streams,raw,index,seal,config,context):
        self.stable(streams,raw);self.validate_context(config,context=context)
        v=native_context_to_dict(context)
        if (v['source_locale'],v['target_locale'])!=seal[2]:fail('context','PO language context changed')
        unchanged(index,seal)
    def read_member(self,sources,index,member_key,output,config,*,context):
        streams=self.inputs(sources,config,context);seal,raw,view=self.checked(streams,index,context)
        if type(member_key) is not str or member_key!='view':fail('unknown_member','Unknown PO view')
        if any(aliases(output,s) for s in streams.values()):fail('stream','PO output aliases original')
        self.write(output,view);self.final(streams,raw,index,seal,config,context)
    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        streams=self.inputs(sources,config,context);changes=mapping(replacements,1);outputs=mapping(outputs,2)
        if set(changes)-{'view'} or set(outputs)!=set(NAMES):fail('sources','Unexpected PO replacements or outputs')
        all_streams=[*streams.values(),*outputs.values(),*changes.values()]
        if any(aliases(a,b) for i,a in enumerate(all_streams) for b in all_streams[i+1:]):fail('stream','PO streams must be distinct')
        for output in outputs.values():self.empty(output)
        seal,raw,view=self.checked(streams,index,context);result=raw[1]
        if changes:
            candidate=self.read(changes['view'],16*1024*1024)
            if self.read(changes['view'],16*1024*1024)!=candidate:fail('conflict','PO replacement changed')
            adapter=EnglishProjection(self.cancellation);cfg={'variant':FORMAT}
            try:before=adapter.parse(view,cfg);after=adapter.parse(candidate,cfg)
            except FormatError as error:raise GameAssetError(error.diagnostic.code,'Invalid PO projection replacement') from error
            if len(before.units)!=len(after.units):fail('identity','PO source row count changed')
            diff={new.key:new.target for old,new in zip(before.units,after.units,strict=True) if old.target!=new.target}
            try:expected=adapter.render(before,diff,cfg)
            except FormatError as error:raise GameAssetError(error.diagnostic.code,'Invalid PO changes') from error
            if expected!=candidate:fail('identity','PO source rows or opaque prefixes changed')
            patches=[]
            for old,new,record in zip(before.units,after.units,before.state.rows,strict=True):
                self.check()
                if old.target==new.target:continue
                if old.target is not None or new.target is None:fail('read_only','Existing English slot entries cannot be replaced or deleted')
                try:patches.append(b'\nmsgid '+quote_parts(record[1],old.source)+b'\nmsgstr '+quote_parts(record[1],new.target)+b'\n')
                except ValueError as error:raise GameAssetError('unsafe_text','Unsupported PO target') from error
            result+=b''.join(patches)
            if len(result)>LIMIT:fail('limit','English PO output exceeds its size bound')
            if project(raw[0],result)!=candidate:fail('integrity','PO output does not reproduce the requested projection')
        self.stable(streams,raw)
        self.write(outputs[NAMES[0]],raw[0]);self.write(outputs[NAMES[1]],result)
        self.final(streams,raw,index,seal,config,context)
