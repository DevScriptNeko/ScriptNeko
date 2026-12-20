# SPDX-License-Identifier: GPL-3.0-only
"""Local authored names and stable RPA document projection for Sound of Drop."""
import ast
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import struct

from .archive import RPA3Python2ArchiveCodec, PY2_VARIANT, aliases, length
from .compiled import CompiledRpycLiterals, _frame, _text_name
from .compiled_editable import EditableCompiledRpycLiterals
from .compiled_graph import parse_graph
from .english_window_title import ACTOR_MARKER, CONFIG as TITLE_CONFIG, SoundDropEnglishWindowTitle
from .compiled_ui import attrs, scalar, symbol
from .fatal_twelve_actor_format import FatalTwelveAuthoredSpeakers
from .fatal_twelve_actor_names import distinguish
from .loader_package import capture
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError


FORMAT='vn_renpy_container:sound-drop-local-character-labels'
CARRIER='vn_renpy_container:sound-drop-local-character-archive'
VARIANT='rpyc-7.1.1.929-unlocked-english-percent-v2'
DECLARATION='script.rpyc'
PIN='cb37bdbad474bf2b198f8ff50283f6cf9984791531c5d65419dceca73a9d8e91'
DECLARATION_SIZE=81374
MAGIC=b'SNSDCH\x01'
RPA={'variant':PY2_VARIANT}
CONFIG={'variant':'sound-drop-local-character-archive-v1'}
MAX_DOC=32*1024**2
PARENTS={codec.format_id:codec for codec in (CompiledRpycLiterals,EditableCompiledRpycLiterals)}


def fail():
    raise FormatError('speaker_metadata','Expected exact Sound of Drop authored character data')


def names(raw,cancellation=None):
    if type(raw) is not bytes or not 0 < len(raw) <= 128 * 1024:
        fail()
    if sha256(raw).hexdigest() != PIN:
        title, = SoundDropEnglishWindowTitle().parse(raw, TITLE_CONFIG).units
        if title.source != ACTOR_MARKER:
            fail()
    g=parse_graph(_frame(raw,VARIANT).payload,cancellation)
    characters={}
    for i in range(len(g.nodes)):
        if symbol(g,i)!=('renpy.ast','Define'):continue
        a=attrs(g,i)
        if not a or not {'code','varname','store'}<=a.keys():continue
        code=a['code'][0]; state=g.nodes[code].state
        if state is None or symbol(g,code)!=('renpy.ast','PyCode'):continue
        state=g.nodes[state]
        if state.kind!='tuple' or len(state.children)!=4:continue
        pos=scalar(g,state.children[1]); source=_text_name(g.nodes[pos]) if pos is not None else None
        if not source or len(source)>4096:continue
        try:expression=ast.parse(source,mode='eval').body
        except (SyntaxError,ValueError,RecursionError):continue
        if not isinstance(expression,ast.Call) or not isinstance(expression.func,ast.Name) or expression.func.id!='Character':continue
        keywords={k.arg:k.value for k in expression.keywords}
        if None in keywords or 'dynamic' in keywords or len(expression.args)>1 or ('name' in keywords and expression.args):fail()
        value=expression.args[0] if expression.args else keywords.get('name')
        if isinstance(value,ast.Constant) and value.value is None:continue
        if not isinstance(value,ast.Call) or not isinstance(value.func,ast.Name) or value.func.id!='_' or value.keywords or len(value.args)!=1:fail()
        label=value.args[0]
        alias=_text_name(g.nodes[a['varname'][0]])
        if (not isinstance(label,ast.Constant) or type(label.value) is not str or not 1<=len(label.value)<=80
                or not alias or not alias.isascii() or not alias.isidentifier() or alias in characters
                or _text_name(g.nodes[a['store'][0]])!='store'):fail()
        characters[alias]=label.value
    if len(characters)!=47:fail()
    return distinguish(characters)


def prefix(declaration):return MAGIC+struct.pack('<I',len(declaration))+declaration


def split(raw):
    first = len(MAGIC) + 4
    if type(raw) is not bytes or not first < len(raw) <= MAX_DOC or not raw.startswith(MAGIC):
        fail()
    size, = struct.unpack_from('<I', raw, len(MAGIC))
    end = first + size
    if not 0 < size <= 128 * 1024 or end >= len(raw):
        fail()
    return raw[first:end],raw[end:]


def projected(name):return name.startswith('tl/english/scenario/') and name.endswith('.rpyc')


class SoundDropActors(FatalTwelveAuthoredSpeakers):
    format_id=FORMAT

    def parent(self,config):
        if not isinstance(config,Mapping) or set(config)!={'parent'} or type(config['parent']) is not str or config['parent'] not in PARENTS:
            raise FormatError('config','Expected a qualified Sound of Drop source format')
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
            raise FormatError('snapshot','Expected the original Sound of Drop projection')
        codec,cfg=self.parent(config); metadata,raw=split(document.raw)
        return prefix(metadata)+codec.render(codec.parse(raw,cfg),translations,cfg)


@dataclass(frozen=True,slots=True)
class Snapshot:
    index:ArchiveIndex
    metadata:bytes


class SoundDropArchive:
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
            raise GameAssetError('config','Expected exact Sound of Drop archive variant')

    def inspect(self,source,config):
        self.validate_config(config); original=self.native.inspect(source,RPA)
        member=next((entry for entry in original.members if entry.name==DECLARATION),None)
        if member is None or member.size!=DECLARATION_SIZE:
            raise GameAssetError('sources','Sound of Drop source actors missing')
        output=BytesIO(); self.native.read_member(source,original,member.key,output,RPA)
        metadata=output.getvalue()
        if sha256(metadata).hexdigest()!=PIN:
            raise GameAssetError('source_fingerprint','Sound of Drop exact actor source changed')
        additional=len(prefix(metadata))
        return ArchiveIndex(self.codec_id,tuple(ArchiveMember(m.key,m.name,m.size+additional if projected(m.name) else m.size)
                         for m in original.members),Snapshot(original,metadata))

    def checked(self,source,index,config):
        current=self.inspect(source,config)
        if type(index) is not ArchiveIndex or type(index.state) is not Snapshot or index!=current or index.state.metadata!=current.state.metadata:
            raise GameAssetError('snapshot','Sound of Drop source archive projection changed')
        self.native.checked(source,index.state.index,RPA)
        return current

    def read_member(self,source,index,key,output,config):
        @contextmanager
        def once(_key):yield output
        self.read_members(source,index,(key,),once,config)

    def read_members(self,source,index,keys,open_output,config):
        current=self.checked(source,index,config)
        if type(keys) is not tuple or not callable(open_output) or len(keys)>len(current.members):
            raise GameAssetError('contract','Expected a bounded Sound of Drop archive selection')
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
                raise GameAssetError('stream','Sound of Drop actor metadata and stream identity are immutable')
            if projected(member.name):
                extent=length(stream)
                if not 0<extent<=MAX_DOC:raise GameAssetError('limit','Sound of Drop projected member exceeds bounds')
                try:metadata,payload=split(self.native.read(stream,0,extent))
                except FormatError as error:raise GameAssetError('speaker_metadata','Invalid projected member') from error
                if metadata!=fresh.state.metadata:raise GameAssetError('speaker_metadata','Sound of Drop actor metadata differs from source')
                stream=BytesIO(payload)
            edits[key]=stream
        self.native.rebuild(source,fresh.state.index,edits,output,RPA)
        self.checked(source,index,config)
