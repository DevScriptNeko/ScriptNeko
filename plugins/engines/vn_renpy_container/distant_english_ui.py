# SPDX-License-Identifier: GPL-3.0-only
"""Native SDK projection for the exact English default-language table."""

from collections.abc import Mapping
from dataclasses import dataclass,replace
from hashlib import sha256
from io import BytesIO
from tempfile import SpooledTemporaryFile

from .archive import HEADER_SIZE,MAX_ARCHIVE,RPA3Python2ArchiveCodec,length
from .compiled import _frame
from .compiled_graph import parse_graph
from .data_vm import DataVM
from scriptneko.sdk import ArchiveIndex,ArchiveMember,Cancellation,Document,FormatError,GameAssetError,Unit

from .distant_default_table import (CONFIG,FILENAME,KEYWORDS,NATIVE,SCRIPT_PIN,base_lookup_keys,make_carrier,
                            prepare_values,read_shape,verify_carrier)


FORMAT='vn_renpy_container:distant-en-compiled-default-ui'
ARCHIVE='vn_renpy_container:distant-en-script-default-ui'
ARCHIVE_VARIANT='distant-en-default-ui-rpa-v1'
VIRTUAL='distant-default-ui-table'
LIMIT=30000
WITNESSES={'screens':'screens.rpyc','title':'options.rpyc'}


def validate_keys(pinned):
    if not isinstance(pinned,Mapping) or set(pinned)!=set(KEYWORDS) or any(
            type(value) is not str or len(value)!=64 or any(c not in '0123456789abcdef' for c in value)
            for value in pinned.values()):
        raise FormatError('config','Expected the six exact English UI lookup identities')


def table(raw,pinned,cancellation=None):
    validate_keys(pinned)
    if type(raw) is not bytes or not 0<len(raw)<=LIMIT:
        raise FormatError('limit','The English default-language table exceeds its admitted size')
    try:
        frame=_frame(raw,NATIVE)
        native=parse_graph(frame.payload,cancellation,symbolic_items=True)
        _,_,rows=read_shape(native)
        if len(rows)!=len(KEYWORDS):
            raise ValueError('Expected every exact backed lookup')
        originals={role:row['old'] for role,row in zip(KEYWORDS,rows,strict=True)}
        values={role:row['new'] for role,row in zip(KEYWORDS,rows,strict=True)}
        if any(sha256(old.encode()).hexdigest()!=pinned[role] for role,old in originals.items()):
            raise ValueError('A lookup key differs from its audited source')
        entries={originals[key]:values[key] for key in KEYWORDS}
        verify_carrier(raw,entries)
        if make_carrier(entries)!=raw:
            raise ValueError('Expected the canonical compiled declaration bytes')
        if originals!=values:
            prepare_values(originals,values)
        return originals,values
    except (ValueError,AttributeError,TypeError) as error:
        raise FormatError('control','Expected a declarative default table with all original keys and controls') from error


def capture_targets(values):
    if not isinstance(values,Mapping) or len(values)>len(KEYWORDS):
        raise FormatError('mapping','Expected a bounded mapping of English UI fields')
    captured={}
    expected=len(values)
    for i,(key,value) in enumerate(values.items()):
        if i>=expected or type(key) is not str or key not in KEYWORDS or key in captured:
            raise FormatError('unknown_key','Unexpected English UI field')
        if type(value) is not str or len(value)>1024:
            raise FormatError('text','Expected bounded English UI text')
        captured[key]=value
    if len(captured)!=expected or len(values)!=expected:
        raise FormatError('mapping','English UI edit mapping changed during capture')
    return captured


class DistantEnglishTable:
    api_version=1
    version='1.0.0'
    format_id=FORMAT

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'lookup_sha256'}:
            raise FormatError('config','A script projection needs its exact lookup identities')
        validate_keys(config['lookup_sha256'])

    def parse(self,raw,config):
        self.validate_config(config)
        self.cancellation.check()
        _,values=table(raw,config['lookup_sha256'],self.cancellation)
        return Document(FORMAT,raw,tuple(Unit(key,values[key],order=i) for i,key in enumerate(KEYWORDS)),None)

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=FORMAT:
            raise FormatError('snapshot','Expected the original English default UI projection')
        checked=self.parse(document.raw,config)
        if checked!=document:
            raise FormatError('snapshot','English UI document changed')
        changes=capture_targets(translations)
        if checked!=document:
            raise FormatError('snapshot','English UI document changed during target capture')
        original,values=table(checked.raw,config['lookup_sha256'],self.cancellation)
        updated={**values,**changes}
        if updated==values:
            return checked.raw
        rendered=make_carrier({original[key]:updated[key] for key in KEYWORDS})
        fresh=self.parse(rendered,config)
        if fresh.units!=tuple(replace(unit,source=updated[unit.key]) for unit in checked.units):
            raise FormatError('verification','Native English table differs outside requested units')
        return rendered


@dataclass(frozen=True,slots=True)
class Snapshot:
    native:ArchiveIndex
    virtual:ArchiveMember
    physical:ArchiveMember|None
    baseline:bytes


class DistantEnglishScriptArchive:
    api_version=1
    version='1.0.0'
    codec_id=ARCHIVE
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()
        self.native=RPA3Python2ArchiveCodec(self.cancellation)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','lookup_sha256','source_members'}
                or config['variant']!=ARCHIVE_VARIANT or not isinstance(config['source_members'],Mapping)
                or set(config['source_members'])!=set(WITNESSES.values())
                or any(type(pin) is not str or len(pin)!=64 or any(c not in '0123456789abcdef' for c in pin)
                       for pin in config['source_members'].values())):
            raise GameAssetError('config','Select the exact Distant English script archive projection')
        try:
            validate_keys(config['lookup_sha256'])
        except FormatError as error:
            raise GameAssetError('config','Invalid exact Distant lookup identity declarations') from error

    def carrier(self,source,index,member,pins):
        if member.size>LIMIT:
            raise GameAssetError('limit','Compiled default-language table exceeds its admitted size')
        output=BytesIO()
        self.native.read_member(source,index,member.key,output,CONFIG)
        raw=output.getvalue()
        try:
            table(raw,pins,self.cancellation)
        except FormatError as error:
            raise GameAssetError('native_replacement','Foreign native lookup table') from error
        return raw

    def inspect(self,source,config):
        self.cancellation.check()
        self.validate_config(config)
        index=self.native.inspect(source,CONFIG)
        members={m.name:m for m in index.members}
        witnesses,pins=config['source_members'],config['lookup_sha256']
        if not witnesses.keys()<=members.keys():
            raise GameAssetError('source_fingerprint','Pinned window-title and screen witnesses are missing')
        physical=members.get(FILENAME)
        found={name:self.native.copy(source,members[name].state.offset,members[name].size).hex()
               for name in witnesses}
        if found['options.rpyc']!=witnesses['options.rpyc']:
            raise GameAssetError('source_fingerprint','Pinned English title declaration changed')
        if physical is None and (found!=witnesses or self.native.copy(source,0,length(source)).hex()!=SCRIPT_PIN):
            raise GameAssetError('source_fingerprint','Distant default UI needs the exact original script archive')
        sources={}
        for name in ('screens.rpyc','options.rpyc'):
            part=BytesIO()
            self.native.read_member(source,index,members[name].key,part,CONFIG)
            sources[name]=part.getvalue()
        try:
            keys=base_lookup_keys(sources['screens.rpyc'],sources['options.rpyc'],self.cancellation)
            if {key:sha256(text.encode()).hexdigest() for key,text in keys.items()}!=pins:
                raise ValueError('English keys changed')
        except (ValueError,IndexError,KeyError,TypeError) as error:
            raise GameAssetError('source_fingerprint','Protected English lookup keys changed') from error
        if physical is None:
            baseline=make_carrier({keys[key]:keys[key] for key in KEYWORDS})
        else:
            baseline=self.carrier(source,index,physical,pins)
        projected=ArchiveMember(VIRTUAL,FILENAME,len(baseline))
        native_members=tuple(m for m in index.members if m is not physical)
        return ArchiveIndex(ARCHIVE,(*native_members,projected),Snapshot(index,projected,physical,baseline))

    def check(self,source,index,config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id!=ARCHIVE or type(index.state) is not Snapshot
                or index.member(VIRTUAL) is not index.state.virtual):
            raise GameAssetError('index','Expected the original Distant virtual archive index')
        current=self.inspect(source,config)
        if index.members!=current.members or index.state.baseline!=current.state.baseline:
            raise GameAssetError('source_changed','Distant script archive changed after inspection')
        return current.state

    def read_member(self,source,index,member_key,output,config):
        self.cancellation.check()
        if member_key==VIRTUAL:
            captured=self.check(source,index,config)
            self.native.output(source,output)
            self.native.write(output,captured.baseline)
        else:
            self.validate_config(config)
            if type(index) is not ArchiveIndex or index.codec_id!=ARCHIVE or type(index.state) is not Snapshot:
                raise GameAssetError('index','Expected a Distant archive snapshot')
            self.native.read_member(source,index.state.native,member_key,output,CONFIG)

    def append(self,source,output,raw):
        native=self.native.inspect(source,CONFIG)
        state=native.state
        if any(m.name.casefold()==FILENAME for m in native.members):
            raise GameAssetError('conflict','Compiled default-language table already exists')
        entries=[(m.name,m.state.offset,m.size) for m in native.members]
        entries.append((FILENAME,state.size,len(raw)))
        raw_index=self.native.encode_native_index(entries,state.public_key)
        DataVM(raw_index,self.cancellation,sparse_py2_memo=self.native.sparse_py2_memo).run()
        encoded=self.native.compress_index(raw_index)
        at=state.size+len(raw)
        if at+len(encoded)>MAX_ARCHIVE:
            raise GameAssetError('limit','Distant archive exceeds the native size budget')
        self.native.output(source,output)
        self.native.write(output,f'RPA-3.0 {at:016x} {state.public_key:08x}\n'.encode('ascii'))
        self.native.copy(source,HEADER_SIZE,state.size-HEADER_SIZE,output)
        self.native.write(output,raw)
        self.native.write(output,encoded)
        self.cancellation.check()

    def rebuild(self,source,index,replacements,output,config):
        trusted=self.check(source,index,config)
        self.native.output(source,output)
        changes=dict(replacements)
        extra=changes.pop(VIRTUAL,None)
        if extra is None:
            return self.native.rebuild(source,trusted.native,changes,output,CONFIG)
        extra.seek(0)
        raw=extra.read(LIMIT+1)
        try:
            table(raw,config['lookup_sha256'],self.cancellation)
        except FormatError as error:
            raise GameAssetError('native_replacement','Invalid prepared English default table') from error
        if raw==trusted.baseline:
            return self.native.rebuild(source,trusted.native,changes,output,CONFIG)
        if trusted.physical is not None:
            changes[trusted.physical.key]=BytesIO(raw)
            return self.native.rebuild(source,trusted.native,changes,output,CONFIG)
        with SpooledTemporaryFile(max_size=16*1024**2) as rebuilt:
            self.native.rebuild(source,trusted.native,changes,rebuilt,CONFIG)
            self.append(rebuilt,output,raw)


class HostCancellation:
    def __init__(self, host, error):
        self.host = host
        self.error = error

    def check(self):
        if self.host is not None and self.host.invocation.cancellation.requested:
            raise self.error('cancelled', 'Distant native export cancelled')


def register_default_ui(context):
    context.register_archive_codec(DistantEnglishScriptArchive(HostCancellation(context.host, GameAssetError)))
    context.register_format(DistantEnglishTable(HostCancellation(context.host, FormatError)))
