# SPDX-License-Identifier: GPL-3.0-only
"""Exact Sona encyclopedia text bodies in the inert compiled Python source."""
import ast
from collections.abc import Mapping
from dataclasses import dataclass,replace
from hashlib import sha256
import json
import re
import struct
import zlib
from scriptneko.sdk import Cancellation,Document,FormatError,Unit
from .compiled import MAX_BYTES,_frame,_same
from .compiled_graph import MAX_PICKLE,parse_graph
from .compiled_ui import OUR_LIFE_UI_VARIANT,exclusive_attrs,structural_owner,symbol

FORMAT='vn_renpy_container:sona-encyclopedia-body'
VARIANT='sona-7.5.3-en-encyclopedia-bodies-v1'
NATIVE_TOKENS=re.compile(r'\^[A-Za-z][0-9]*|\^|\n|\r|\t|[<>{}\[\]\\|]')
SIGNATURE=('name','category','text','links')
CODE_LIMIT=192*1024
PRISTINE_PATTERN='7b738dcb7c87536d7d5481646fb01872a24d17f367fa33edfdef1095a09f7ee0'


@dataclass(frozen=True,slots=True)
class Witness:
    native_span: tuple[int,int]
    source: str
    fields: tuple


def fail(code, message):
    raise FormatError(code,message)


def selected(root):
    for item in root.body:
        if not isinstance(item,ast.Expr) or not isinstance(item.value,ast.Call):
            continue
        call=item.value
        if (not isinstance(call.func,ast.Attribute) or call.func.attr!='add'
                or not isinstance(call.func.value,ast.Name) or call.func.value.id!='enc'):
            continue
        if call.args or tuple(item.arg for item in call.keywords)!=SIGNATURE:
            fail('layout','Unexpected Sona encyclopedia record fields')
        name,category,body,links=(x.value for x in call.keywords)
        if (not all(isinstance(v,ast.Constant) and type(v.value) is str and v.value.strip()
                    for v in (name,category,body)) or not isinstance(links,ast.List)
            or any(not isinstance(link,ast.Constant) or type(link.value) is not str for link in links.elts)):
            fail('layout','Expected an inert named encyclopedia body and exact link literals')
        yield body


def locate(source):
    if type(source) is not str or len(source.encode('utf8'))>CODE_LIMIT:
        fail('limit','Sona encyclopedia source exceeds its native byte limit')
    try:
        root=ast.parse(source)
    except SyntaxError as e:
        raise FormatError('layout','Sona encyclopedia source is syntactically invalid') from e
    offsets=[0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1]+len(line.encode('utf8')))
    fields=[]
    for node in selected(root):
        if not 1<=node.lineno<=node.end_lineno<len(offsets):
            fail('layout','Encyclopedia body does not occupy its own literal extent')
        lo=offsets[node.lineno-1]+node.col_offset
        hi=offsets[node.end_lineno-1]+node.end_col_offset
        fields.append((lo,hi,node.value))
    if len(fields)!=84:
        fail('layout','The exact edition has 84 encyclopedia body literals')
    native=source.encode('utf8')
    for lo,hi,value in reversed(fields):
        native=native[:lo]+b'""'+native[hi:]
    if not PRISTINE_PATTERN or sha256(native).hexdigest()!=PRISTINE_PATTERN:
        fail('layout','Sona encyclopedia non-body source metadata differs')
    return tuple(fields)


class SonaEncyclopediaBody:
    api_version=1
    format_id=FORMAT
    version='1.0.0'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            fail('config','Select the exact Sona encyclopedia body variant')

    def parse(self,raw,config):
        self.validate_config(config)
        frame=_frame(raw,OUR_LIFE_UI_VARIANT)
        graph=parse_graph(frame.payload,self.cancellation,symbolic_items=True)
        got=exclusive_attrs(graph,28) if len(graph.nodes)>42 else None
        if not got or symbol(graph,28)!=('renpy.ast','Python') or not structural_owner(graph,28):
            fail('layout','Sona encyclopedia requires its unique compiled Python source owner')
        owner,params=got
        if params.get('code')!=(34,1) or symbol(graph,34)!=('renpy.ast','PyCode'):
            fail('layout','Sona encyclopedia compiled owner does not match')
        state=graph.nodes[42]
        value=graph.nodes[36]
        if (graph.nodes[34].state!=42 or state.kind!='tuple' or tuple(state.children)!=(35,36,39,40,41)
            or value.kind!='unicode' or graph.incoming[34]!=[(owner,1)] or graph.incoming[42]!=[(34,-1)]
            or graph.incoming[36]!=[(42,1)]):
            fail('layout','Sona encyclopedia source is shared or has unsupported metadata')
        fields=locate(value.value)
        return Document(self.format_id,raw,tuple(Unit(f'entry-{i+1:03d}',v,order=i)
                for i,(_,_,v) in enumerate(fields)),Witness((value.start,value.stop),value.value,fields))

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('contract','Sona rendering requires the original document and unit targets')
        fresh=self.parse(document.raw,config)
        if not _same(document,fresh):
            fail('snapshot','The Sona encyclopedia source changed')
        targets=dict(translations)
        if set(targets)-{u.key for u in fresh.units}:
            fail('unknown_key','Sona translation references a hidden or absent field')
        view=fresh.state
        program=view.source.encode('utf8')
        edits,units=[],[]
        for unit,(lo,hi,source) in zip(fresh.units,view.fields,strict=True):
            self.cancellation.check()
            target=targets.get(unit.key,source)
            if (type(target) is not str or not target.strip() or len(target)>12288 or '\x00' in target
                    or NATIVE_TOKENS.findall(target)!=NATIVE_TOKENS.findall(source)):
                fail('control','Sona encyclopedia text must preserve native tags and line breaks')
            units.append(replace(unit,source=target))
            if source!=target:
                edits.append((lo,hi,('u'+json.dumps(target,ensure_ascii=False)).encode('utf8')))
        if not edits:
            return fresh.raw
        for lo,hi,replacement in reversed(edits):
            program=program[:lo]+replacement+program[hi:]
        locate(program.decode('utf8'))
        frame=_frame(fresh.raw,OUR_LIFE_UI_VARIANT)
        a,b=view.native_span
        payload=frame.payload[:a]+b'X'+struct.pack('<I',len(program))+program+frame.payload[b:]
        if len(payload)>MAX_PICKLE:
            fail('limit','Edited encyclopedia exceeds the native active-slot limit')
        block=zlib.compress(payload,9)
        output=(b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))+
                struct.pack('<III',2,46+len(frame.inactive),len(block))+bytes(12)+frame.inactive+block+frame.trailer)
        if len(output)>MAX_BYTES or self.parse(output,config).units!=tuple(units):
            fail('verification','Fresh source did not preserve the exact encyclopedia body edits')
        return output
