# SPDX-License-Identifier: GPL-3.0-only
"""Immutable archive projection for the 36 authored Sona-Nyl selectable captions."""
from ast import literal_eval
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import struct

from .archive import PY2_VARIANT, RPA3Python2ArchiveCodec, aliases, length
from .compiled import _attributes, _frame, _same
from .compiled_graph import parse_graph
from .loader_package import capture
from .sona_krkr_dialogue import FRAME, LITERAL, exact_class
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from . import choice_local_display as screen

FORMAT = 'vn_renpy_container:sona-screen-local-choice-labels'
ARCHIVE = 'vn_renpy_container:sona-screen-local-choice-archive'
CFG = {'variant':'sona-krkr-7.5.3.22090809-exact-choice-screen-v1'}
RPA = {'variant':PY2_VARIANT}
MAGIC = b'SNSOCAP\x01'
MAX = 256*1024
SOURCE_GUARD = 'ec3f04b835860d2be51da39bdce37ecc519783f451421e9bc2b595c239dc5fc6'
ROWS_PIN = '7e29095697b1f794cc032310cfe5ad58ecca25846fd6c640a8ca46f3aec9a31b'
SOURCE_CODE = {
    '00engine/krkr/01_util.rpyc':'8c0bf5add2b5dbf11905872dfa8fb5ee255854bf5a09bb168bf6f14fe82d8260',
    '00engine/krkr/01_defines.rpyc':'8e0495acc8234aa39c4201006f173c985a50a8e11dbde65ae1739b5135038ada',
    '00engine/krkr/05_text.rpyc':'5e2b600f15b979ad231b76e12b2a49288e7c2b1e06ef2345dc40561f8368c052',
}
POSITIONS = {
    'scenario/krkr/1205.rpyc':(19359,19405,19451),
    'scenario/krkr/1308.rpyc':(13225,13271,13317),
    'scenario/krkr/1405.rpyc':(22678,22724,22770),
    'scenario/krkr/1504.rpyc':(8223,8271,8317),
    'scenario/krkr/1606.rpyc':(6373,6421,6467),
    'scenario/krkr/1704.rpyc':(33119,33165),
    'scenario/krkr/1709.rpyc':(47932,47978,48024),
    'scenario/krkr/macro_door.rpyc':(201,229,257,285,313,341,369,397,425,534,562,590,618,646,674,702),
}


def require(valid):
    if not valid:
        raise FormatError('choice_scope','The exact Sona-Nyl authored choice projection changed')


def stable_json(value):
    return json.dumps(value,ensure_ascii=True,separators=(',',':')).encode('ascii')


def route_fields(graph,position):
    nodes=graph.nodes
    require(position<len(nodes) and exact_class(graph,nodes[position],'UserStatement'))
    record=_attributes(graph,position,{})
    require(record and record[2] and {'line','parsed'}<=record[1].keys())
    dictionary,attrs,_=record
    line_id,line_edge=attrs['line']
    parse_id,parse_edge=attrs['parsed']
    line,parsed=nodes[line_id],nodes[parse_id]
    prefix='_krkr tag seladd text:'
    require(line.kind=='unicode' and line.value.startswith(prefix)
            and graph.incoming[line_id]==[(dictionary,line_edge)] and graph.incoming[parse_id]==[(dictionary,parse_edge)]
            and parsed.kind=='tuple' and len(parsed.children)==2)
    literal=LITERAL.match(line.value,len(prefix))
    require(literal and line.value[literal.end():].startswith(' '))
    command,arguments=(nodes[child] for child in parsed.children)
    require(command.kind=='tuple' and tuple(nodes[child].value for child in command.children)==('_krkr','tag')
            and arguments.kind=='tuple' and len(arguments.children)==2)
    verb,storage=(nodes[child] for child in arguments.children)
    require(verb.value=='seladd' and len(storage.children)==2 and storage.kind=='newobj'
            and nodes[storage.children[0]].value==('store.engine.krkr','KirikiriStorage')
            and storage.items_applied and len(storage.items) in (6,8))
    fields={}
    for key,value in zip(storage.items[::2],storage.items[1::2],strict=True):
        require(nodes[key].kind==nodes[value].kind=='unicode' and nodes[key].value not in fields)
        fields[nodes[key].value]=nodes[value].value
    require({'text','storage'}<=fields.keys()<={'text','storage','target','eval'})
    require(fields['text']==literal_eval(literal.group()))
    for value in (fields['text'],fields['storage'],fields.get('target','')):
        require(not value.startswith(('%','&')) and value not in ('true','false'))
    return line.value,tuple(sorted(fields.items()))


def capture_routes(items):
    witnesses=[]
    rows=[]
    for member,positions in POSITIONS.items():
        graph=parse_graph(_frame(items[member],FRAME).payload,symbolic_items=True)
        for position in positions:
            line,fields=route_fields(graph,position)
            values=dict(fields)
            storage=values['storage'].replace('.ks','')
            target=values.get('target','').lstrip('*')
            label='_refrain_'+storage+('_'+target if target else '')
            witnesses.append([member,position,line,fields])
            rows.append([f'selectable-{len(rows)+1:02d}',values['text'],storage,label])
    return rows,sha256(stable_json(witnesses)).hexdigest()


def choices(rows):
    out={}
    require(type(rows) is list and len(rows)==36)
    for i,row in enumerate(rows,1):
        require(type(row) is list and len(row)==4 and row[0]==f'selectable-{i:02d}')
        key,caption,storage,branch=row
        require(all(screen.safe_text(name,160) for name in (caption,storage,branch)))
        out[key]=(caption,(storage,branch))
    require(len(set(out.values()))==36)
    return out


def pack(rows,native):
    metadata=stable_json(rows)
    return MAGIC+struct.pack('<I',len(metadata))+metadata+native


def split(raw):
    header=len(MAGIC)+4
    require(type(raw) is bytes and header<len(raw)<=MAX and raw.startswith(MAGIC))
    size,=struct.unpack_from('<I',raw,len(MAGIC))
    require(0<size<=64*1024 and header+size<len(raw))
    try:
        rows=json.loads(raw[header:header+size])
    except (UnicodeError,ValueError) as exc:
        raise FormatError('choice_scope','The choice source mapping is malformed') from exc
    require(stable_json(rows)==raw[header:header+size] and sha256(raw[header:header+size]).hexdigest()==ROWS_PIN)
    return rows,raw[header+size:]


class SonaVisibleChoices:
    api_version=1
    version='1.0.0'
    format_id=FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CFG:
            raise FormatError('config','Select the exact Sona-Nyl choice projection')

    def parse(self,raw,config):
        self.validate_config(config)
        rows,native=split(raw)
        sources=choices(rows)
        mapped=screen.inspect_screen(native,{identity:identity[0] for identity in sources.values()})
        units=tuple(Unit(key,mapped.get(identity,identity[0]),order=index)
                    for index,(key,identity) in enumerate(sources.items()))
        return Document(FORMAT,raw,units,sha256(raw).hexdigest())

    def render(self,document,translations,config):
        self.validate_config(config)
        require(type(document) is Document and isinstance(translations,Mapping))
        base=self.parse(document.raw,config)
        require(_same(document,base))
        rows,native=split(base.raw)
        sources=choices(rows)
        edits={}
        for key,target in translations.items():
            require(type(key) is str and key in sources and sources[key] not in edits)
            edits[sources[key]]=target
        require(_same(document,base))
        if not edits:
            return base.raw
        return pack(rows,screen.write_screen(native,{identity:identity[0] for identity in sources.values()},edits))


@dataclass(frozen=True,slots=True)
class Snapshot:
    native: ArchiveIndex
    metadata: bytes


class SonaVisibleChoiceArchive:
    api_version=1
    batch_read_api_version=1
    codec_id=ARCHIVE
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.native=RPA3Python2ArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CFG:
            raise GameAssetError('config','Select the exact Sona-Nyl choice archive')

    def table(self,source,index,edits):
        needed=set(POSITIONS)|set(SOURCE_CODE)|{screen.SCREEN}
        collected={}
        for item in index.members:
            if item.name not in needed:
                continue
            if item.key in edits:
                stream=edits[item.key]
                size=length(stream)
                if size>4*1024**2:
                    raise GameAssetError('limit','A source choice witness exceeds its bound')
                raw=self.native.read(stream,0,size)
            else:
                buffer=BytesIO()
                self.native.read_member(source,index,item.key,buffer,RPA)
                raw=buffer.getvalue()
            collected[item.name]=raw
        require(collected.keys()==needed)
        require(all(sha256(collected[name]).hexdigest()==digest for name,digest in SOURCE_CODE.items()))
        rows,pin=capture_routes(collected)
        require(pin==SOURCE_GUARD)
        eligible={identity:identity[0] for identity in choices(rows).values()}
        screen.inspect_screen(collected[screen.SCREEN],eligible)
        return rows

    def inspect(self,source,config):
        self.validate_config(config)
        native=self.native.inspect(source,RPA)
        try:
            rows=self.table(source,native,{})
        except FormatError as error:
            raise GameAssetError('choice_scope','The exact archive choice witnesses differ') from error
        metadata=stable_json(rows)
        overhead=len(MAGIC)+4+len(metadata)
        members=tuple(ArchiveMember(row.key,row.name,row.size+(overhead if row.name==screen.SCREEN else 0))
                      for row in native.members)
        return ArchiveIndex(ARCHIVE,members,Snapshot(native,metadata))

    def checked(self,source,index,config):
        new=self.inspect(source,config)
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot or index!=new
                or index.state.metadata!=new.state.metadata or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            raise GameAssetError('snapshot','Sona-Nyl choice archive metadata changed')
        self.native.checked(source,index.state.native,RPA)
        return new

    def read_member(self,source,index,key,output,config):
        @contextmanager
        def destination(_):
            yield output
        self.read_members(source,index,(key,),destination,config)

    def read_members(self,source,index,member_keys,open_output,config):
        fresh=self.checked(source,index,config)

        @contextmanager
        def output(key):
            with open_output(key) as destination:
                if fresh.member(key).name!=screen.SCREEN:
                    yield destination
                    return
                self.native.output(source,destination)
                with BytesIO() as body:
                    yield body
                    self.native.write(destination,MAGIC+struct.pack('<I',len(fresh.state.metadata))+fresh.state.metadata)
                    self.native.write(destination,body.getvalue())
        self.native.read_members(source,fresh.state.native,member_keys,output,RPA)
        self.checked(source,index,config)

    def rebuild(self,source,index,replacements,output,config):
        fresh=self.checked(source,index,config)
        edits=capture(replacements,len(fresh.members))
        self.native.output(source,output)
        prepared={}
        for key,stream in edits.items():
            item=fresh.member(key)
            if aliases(stream,source) or aliases(stream,output):
                raise GameAssetError('stream','Choice replacement stream must be independent')
            if item.name==screen.SCREEN:
                size=length(stream)
                if not 0<size<=MAX:
                    raise GameAssetError('limit','Sona-Nyl choice screen replacement exceeds its bound')
                try:
                    rows,native=split(self.native.read(stream,0,size))
                    require(stable_json(rows)==fresh.state.metadata)
                except FormatError as error:
                    raise GameAssetError('choice_scope','The choice projection cannot change at export') from error
                prepared[key]=BytesIO(native)
            else:
                prepared[key]=stream
        try:
            require(stable_json(self.table(source,fresh.state.native,prepared))==fresh.state.metadata)
        except FormatError as error:
            raise GameAssetError('choice_scope','The native choice destinations or history keys changed') from error
        result=self.native.rebuild(source,fresh.state.native,prepared,output,RPA)
        self.checked(source,index,config)
        return result
