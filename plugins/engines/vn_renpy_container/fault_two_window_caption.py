# SPDX-License-Identifier: GPL-3.0-only
"""Private Fault Two display-caption codec for the exact stock source pair."""

import ast
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import struct
import unicodedata
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from .archive import aliases, length
from .compiled import CANDIDATE_RPC2_VARIANT as VARIANT, _frame
from .compiled_graph import parse_graph
from .compiled_ui import symbol
from .fault_two_actor_package import CONFIG as BASE, FaultTwoActorPackage
from .loader_package import capture


PACKAGE = 'vn_renpy_container:fault-two-en-window-caption-package'
FORMAT = 'vn_renpy_container:fault-two-en-window-caption'
CONFIG = {'variant':'fault-two-en-window-caption-v1'}
UNIT = 'window-title'
OPTIONS = 'options.rpyc'
MEMBER = '9i/9i.rpyc'
OPTIONS_PIN = 'e5fd95f662bdbf26d81168055471c96fbbbecefec9c550de06f4f8f89564563a'
PAYLOAD = '520972f989191ad620285d99e0b4dcef91b795f3e9a4094de5ae0fdfa49c0c2c'
INACTIVE = 'c7a544d754ff200bd296461b53c81930414280acc6d1dbfc36a3944782ccd57c'
TRAILER = '59d625de56cf5d88cdc4e52a1d6a7b30ab20950450b2df96649cab04da3c05c1'
MAGIC = b'SNFT2W\x01'
MAX_OPTIONS = 32 * 1024
MAX_DOCUMENT = 256 * 1024


def digest(data):
    return sha256(data).hexdigest()


def check(condition):
    if not condition:
        raise FormatError('source_fingerprint','Expected the verified Fault Two window-caption nodes')


def valid(value):
    if (type(value) is not str or not 1<=len(value)<=256 or value!=value.strip()
            or any(unicodedata.category(char).startswith('C') or char in '\u2028\u2029' for char in value)):
        raise FormatError('caption','Use a single visible window title of at most 256 characters')
    return value


def title_from_options(raw):
    check(type(raw) is bytes and digest(raw)==OPTIONS_PIN)
    graph=parse_graph(_frame(raw,VARIANT).payload,symbolic_items=True)
    node=graph.nodes[16]
    check(symbol(graph,14)==('renpy.ast','PyCode') and graph.incoming[16]==[(22,1)] and graph.incoming[22]==[(14,-1)])
    tree=ast.parse(node.value)
    candidates=[statement.value for statement in tree.body if isinstance(statement,ast.Assign)
                and len(statement.targets)==1 and ast.unparse(statement.targets[0])=='config.name']
    check(len(candidates)==1 and isinstance(candidates[0],ast.Constant))
    return valid(candidates[0].value)


def encoded_leaf(text):
    raw=text.encode('ascii')
    return b'X'+struct.pack('<I',len(raw))+raw


def parse_caption(raw,default):
    check(type(raw) is bytes and 0<len(raw)<=MAX_DOCUMENT)
    frame=_frame(raw,VARIANT)
    check(digest(frame.inactive)==INACTIVE and digest(frame.trailer)==TRAILER)
    graph=parse_graph(frame.payload,symbolic_items=True)
    check(len(graph.nodes)>22)
    leaf=graph.nodes[16]
    check(leaf.kind=='unicode' and leaf.value.isascii() and graph.incoming[16]==[(22,1)]
          and graph.incoming[22]==[(14,-1)] and symbol(graph,14)==('renpy.ast','PyCode')
          and frame.payload[leaf.start:leaf.start+1]==b'X')
    try:
        tree=ast.parse(leaf.value)
    except (SyntaxError, ValueError, RecursionError) as error:
        raise FormatError('source_fingerprint','Malformed original Fault Two caption source') from error
    getter=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='get_window_title']
    check(len(getter)==1 and len(getter[0].body)==2)
    branch=getter[0].body[-1]
    check(isinstance(branch,ast.If) and len(branch.orelse)==1 and isinstance(branch.orelse[0],ast.Return))
    operand=branch.orelse[0].value
    check(isinstance(operand,(ast.Attribute,ast.Constant)) and operand.lineno==operand.end_lineno)
    if isinstance(operand,ast.Attribute):
        check(ast.unparse(operand)=='config.name')
        title=default
    else:
        check(operand.kind=='u' and type(operand.value) is str)
        title=valid(operand.value)
    line=sum(len(row) for row in leaf.value.splitlines(keepends=True)[:operand.lineno-1])
    start,end=line+operand.col_offset,line+operand.end_col_offset
    fixed=leaf.value[:start]+'config.name'+leaf.value[end:]
    normalized=frame.payload[:leaf.start]+encoded_leaf(fixed)+frame.payload[leaf.stop:]
    check(digest(normalized)==PAYLOAD)
    return title,frame,leaf,start,end


def prefix(options):
    return MAGIC+struct.pack('<I',len(options))+options


def split(raw):
    head=len(MAGIC)+4
    check(type(raw) is bytes and head<len(raw)<=MAX_DOCUMENT and raw.startswith(MAGIC))
    size,=struct.unpack_from('<I',raw,len(MAGIC))
    check(0<size<=MAX_OPTIONS and head+size<len(raw))
    return raw[head:head+size],raw[head+size:]


class FaultTwoWindowCaption:
    api_version=1
    version='1.0.0'
    format_id=FORMAT
    can_write=True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact Fault Two window-caption recipe')

    def parse(self,raw,config):
        self.validate_config(config)
        options,shell=split(raw)
        title,*_=parse_caption(shell,title_from_options(options))
        return Document(FORMAT,raw,(Unit(UNIT,title,order=0),),None)

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping) or set(translations)-{UNIT}:
            raise FormatError('snapshot','Expected the exact local window-caption document')
        if self.parse(document.raw,config)!=document:
            raise FormatError('snapshot','The original window-caption snapshot changed')
        options,shell=split(document.raw)
        default=title_from_options(options)
        title,frame,leaf,start,end=parse_caption(shell,default)
        value=valid(translations.get(UNIT,title))
        if value==title:
            return document.raw
        expression='u'+ascii(value)
        patch=encoded_leaf(leaf.value[:start]+expression+leaf.value[end:])
        changed=zlib.compress(frame.payload[:leaf.start]+patch+frame.payload[leaf.stop:],9)
        output=(b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
                +struct.pack('<III',2,46+len(frame.inactive),len(changed))+bytes(12)+frame.inactive+changed+frame.trailer)
        check(parse_caption(output,default)[0]==value)
        return prefix(options)+output


@dataclass(frozen=True,slots=True)
class Snapshot:
    base: ArchiveIndex
    options: bytes


class FaultTwoCaptionPackage:
    api_version=2
    batch_read_api_version=1
    version='1.0.0'
    codec_id=PACKAGE
    can_write=True

    def __init__(self,cancellation=None):
        self.base=FaultTwoActorPackage(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Select the exact Fault Two paired caption sources')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        self.base.validate_context(BASE,context=context)
        if context.source_locale!='en':
            raise GameAssetError('source_locale','This caption option uses the exact English profile')

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        current=self.base.inspect(sources,BASE,context=context)
        members={member.name:member for member in current.members if member.name in (OPTIONS,MEMBER)}
        if set(members)!={OPTIONS,MEMBER} or not 0<members[OPTIONS].size<=MAX_OPTIONS:
            raise GameAssetError('source_fingerprint','The original window-caption source pair is required')
        with BytesIO() as raw:
            self.base.read_member(sources,current,members[OPTIONS].key,raw,BASE,context=context)
            options=raw.getvalue()
        if digest(options)!=OPTIONS_PIN:
            raise GameAssetError('source_fingerprint','The canonical Fault Two options are immutable')
        head=len(prefix(options))
        if members[MEMBER].size+head>MAX_DOCUMENT:
            raise GameAssetError('limit','The paired Fault Two caption exceeds its extent')
        return ArchiveIndex(PACKAGE,tuple(ArchiveMember(m.key,m.name,m.size+head) if m.name==MEMBER else m
                          for m in current.members),Snapshot(current,options))

    def checked(self,sources,index,config,context):
        current=self.inspect(sources,config,context=context)
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot or current!=index
                or current.state!=index.state
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            raise GameAssetError('snapshot','The paired caption package changed during the operation')
        return current.state

    def read_member(self,sources,index,key,output,config,*,context):
        @contextmanager
        def single(_key):
            yield output

        self.read_members(sources,index,(key,),single,config,context=context)

    def read_members(self,sources,index,keys,factory,config,*,context):
        state=self.checked(sources,index,config,context)

        @contextmanager
        def route(key):
            with factory(key) as output:
                if index.member(key).name!=MEMBER:
                    yield output
                    return
                if length(output) or output.tell() or any(aliases(output,stream) for stream in sources.values()):
                    raise GameAssetError('stream','Expected a separate empty projected caption output')
                with BytesIO() as body:
                    yield body
                    self.base.native.write(output,prefix(state.options))
                    self.base.native.write(output,body.getvalue())

        self.base.read_members(sources,state.base,keys,route,BASE,context=context)
        self.checked(sources,index,config,context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        state=self.checked(sources,index,config,context)
        edits=capture(replacements,len(index.members))
        for key,stream in edits.items():
            member=index.member(key)
            if member.name==OPTIONS:
                raise GameAssetError('source_fingerprint','The canonical options and save identities are immutable')
            if member.name!=MEMBER:
                continue
            if (not 0<length(stream)<=MAX_DOCUMENT or any(aliases(stream,io) for io in (*sources.values(),*outputs.values()))):
                raise GameAssetError('stream','Invalid paired caption replacement extent')
            try:
                options,shell=split(self.base.native.read(stream,0,length(stream)))
                check(options==state.options)
                parse_caption(shell,title_from_options(options))
            except FormatError as error:
                raise GameAssetError('source_fingerprint','Window-title output must preserve its original source pair') from error
            edits[key]=BytesIO(shell)
        self.base.rebuild(sources,state.base,edits,outputs,BASE,context=context)
        self.checked(sources,index,config,context)
