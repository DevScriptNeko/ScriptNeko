# SPDX-License-Identifier: GPL-3.0-only
"""Local authored names and stable RPA document projection for SHINRAI."""
import ast
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import struct
import json

from .archive import RPA3Python2ArchiveCodec, PY2_VARIANT, aliases, length
from .compiled import CompiledRpycLiterals
from .compiled_editable import EditableCompiledRpycLiterals
from .compiled_ui import CompiledDisplayText
from .fatal_twelve_actor_format import FatalTwelveAuthoredSpeakers
from .fatal_twelve_actor_names import distinguish
from .loader_package import capture
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError


FORMAT='vn_renpy_container:shinrai-local-character-labels'
CARRIER='vn_renpy_container:shinrai-local-character-archive'
VARIANT='rpyc-7.1.0.882-unlocked-literals-v1'
DECLARATION='script.rpy'
PIN='85967e85ca31d798bfefc0a60a89127300f34bf7e0e3bacd11c8a0d6bccaf700'
DECLARATION_SIZE=112119
MAGIC=b'SNSHCH\x01'
RPA={'variant':PY2_VARIANT}
CONFIG={'variant':'shinrai-local-character-archive-v1'}
MAX_DOC=32*1024**2
PARENTS={codec.format_id:codec for codec in (CompiledRpycLiterals,EditableCompiledRpycLiterals)}


def fail():
    raise FormatError('speaker_metadata','Expected exact SHINRAI authored character data')


def names(raw,cancellation=None):
    if type(raw) is not bytes or len(raw)!=DECLARATION_SIZE or sha256(raw).hexdigest()!=PIN:fail()
    lines=raw.decode('utf-8-sig').splitlines()
    if lines[1250]!='init:':fail()
    characters={}
    for line in lines[1291:1326]:
        if not line.strip():continue
        if cancellation is not None:cancellation.check()
        if not line.startswith('    $ '):fail()
        try:trees=ast.parse(line[6:]).body
        except (SyntaxError,ValueError,RecursionError):fail()
        if len(trees)!=1 or not isinstance(trees[0],ast.Assign):fail()
        statement=trees[0]; call=statement.value
        if (len(statement.targets)!=1 or not isinstance(statement.targets[0],ast.Name)
                or not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name) or call.func.id!='Character'
                or len(call.args)!=1 or not isinstance(call.args[0],ast.Constant)
                or any(kw.arg in ('name','dynamic',None) for kw in call.keywords)):fail()
        alias=statement.targets[0].id; label=call.args[0].value
        if alias in characters or not alias.isascii() or not alias.isidentifier():fail()
        if label is not None and (type(label) is not str or not 1<=len(label)<=80):fail()
        characters[alias]=label
    rows=sorted((alias,text) for alias,text in characters.items() if text is not None)
    raw=json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()
    if (len(characters)!=34 or len(rows)!=33 or sha256(raw).hexdigest()!=
            '4407e231153e474e1bd4a886562ab647b9af6732caea4cf183306acca6f8c362'):fail()
    return distinguish(dict(rows))


def prefix(declaration):return MAGIC+struct.pack('<I',len(declaration))+declaration


def split(raw):
    first=len(MAGIC)+4; end=first+DECLARATION_SIZE
    if type(raw) is not bytes or not end<len(raw)<=MAX_DOC or not raw.startswith(MAGIC+struct.pack('<I',DECLARATION_SIZE)):fail()
    return raw[first:end],raw[end:]


def projected(name):return name in ('chapter1.rpyc', 'chapter2.rpyc', 'chapter3.rpyc', 'chapter4.rpyc', 'chapter5.rpyc', 'endings.rpyc', 'epilogue.rpyc', 'extras.rpyc', 'investigation.rpyc', 'notebook-evidence.rpyc', 'script.rpyc')


class ShinraiActors(FatalTwelveAuthoredSpeakers):
    format_id=FORMAT

    def parent(self,config):
        if (isinstance(config, Mapping) and set(config)=={'parent','include_init_window_title'}
                and config['include_init_window_title'] is True
                and config['parent']=='vn_renpy_container:rpyc'):
            return CompiledDisplayText(self.cancellation),{'variant':VARIANT,'projection':'all','shinrai_display':'init-window-title'}
        if not isinstance(config,Mapping) or set(config)!={'parent'} or type(config['parent']) is not str or config['parent'] not in PARENTS:
            raise FormatError('config','Expected a qualified SHINRAI source format')
        return PARENTS[config['parent']](self.cancellation),{'variant':VARIANT}

    def project(self,declaration,native,codec,config):
        labels=names(declaration,self.cancellation); doc=codec.parse(native,config)
        return tuple(replace(unit,speaker=labels.get(unit.speaker,unit.speaker)) for unit in doc.units),doc

    def parse(self,raw,config):
        codec,cfg=self.parent(config); metadata,native=split(raw)
        units,doc=self.project(metadata,native,codec,cfg)
        return Document(self.format_id,raw,units,None,doc.diagnostics)

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=self.format_id or document!=self.parse(document.raw,config):
            raise FormatError('snapshot','Expected the original SHINRAI projection')
        codec,cfg=self.parent(config); metadata,raw=split(document.raw)
        return prefix(metadata)+codec.render(codec.parse(raw,cfg),translations,cfg)


@dataclass(frozen=True,slots=True)
class Snapshot:
    index:ArchiveIndex
    metadata:bytes


class ShinraiArchive:
    api_version=1
    version='1.0.0'
    codec_id=CARRIER
    can_write=True
    batch_read_api_version=1

    def __init__(self,cancellation=None):
        self.cancel=cancellation if cancellation is not None else Cancellation()
        self.native=RPA3Python2ArchiveCodec(self.cancel)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Expected exact SHINRAI archive variant')

    def inspect(self,source,config):
        self.validate_config(config); original=self.native.inspect(source,RPA)
        member=next((entry for entry in original.members if entry.name==DECLARATION),None)
        if member is None or member.size!=DECLARATION_SIZE:
            raise GameAssetError('sources','SHINRAI source actors missing')
        output=BytesIO(); self.native.read_member(source,original,member.key,output,RPA)
        metadata=output.getvalue()
        if sha256(metadata).hexdigest()!=PIN:
            raise GameAssetError('source_fingerprint','SHINRAI exact actor source changed')
        additional=len(prefix(metadata))
        return ArchiveIndex(self.codec_id,tuple(ArchiveMember(m.key,m.name,m.size+additional if projected(m.name) else m.size)
                         for m in original.members),Snapshot(original,metadata))

    def checked(self,source,index,config):
        current=self.inspect(source,config)
        if type(index) is not ArchiveIndex or type(index.state) is not Snapshot or index!=current or index.state.metadata!=current.state.metadata:
            raise GameAssetError('snapshot','SHINRAI source archive projection changed')
        self.native.checked(source,index.state.index,RPA)
        return current

    def read_member(self,source,index,key,output,config):
        @contextmanager
        def once(_key):yield output
        self.read_members(source,index,(key,),once,config)

    def read_members(self,source,index,keys,open_output,config):
        current=self.checked(source,index,config)
        if type(keys) is not tuple or not callable(open_output) or len(keys)>len(current.members):
            raise GameAssetError('contract','Expected a bounded SHINRAI archive selection')
        metadata=prefix(current.state.metadata)

        @contextmanager
        def sink(key):
            with open_output(key) as out:
                if not projected(current.member(key).name):
                    yield out
                    return
                self.native.output(source,out);self.native.write(out,metadata)
                with BytesIO() as body:
                    yield body
                    body.seek(0)
                    while block:=body.read(65536):self.native.write(out,block)

        self.native.read_members(source,current.state.index,keys,sink,RPA)
        self.checked(source,index,config)

    def rebuild(self,source,index,replacements,output,config):
        fresh=self.checked(source,index,config); edits={}
        for key,stream in capture(replacements,len(fresh.members)).items():
            self.cancel.check(); member=fresh.member(key)
            if member.name==DECLARATION or aliases(stream,source) or aliases(stream,output):
                raise GameAssetError('stream','SHINRAI actor metadata and stream identity are immutable')
            if projected(member.name):
                extent=length(stream)
                if not 0<extent<=MAX_DOC:raise GameAssetError('limit','SHINRAI projected member exceeds bounds')
                try:metadata,payload=split(self.native.read(stream,0,extent))
                except FormatError as error:raise GameAssetError('speaker_metadata','Invalid projected member') from error
                if metadata!=fresh.state.metadata:raise GameAssetError('speaker_metadata','SHINRAI actor metadata differs from source')
                stream=BytesIO(payload)
            edits[key]=stream
        self.native.rebuild(source,fresh.state.index,edits,output,RPA)
        self.checked(source,index,config)
