# SPDX-License-Identifier: GPL-3.0-only
"""Edit exact compiled Katawa English UI constants as inert string data."""

import ast
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import md5, sha256
import json
from struct import pack
from typing import NamedTuple
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit
from plugins.vn_renpy_container.compiled import LEGACY_VARIANT, MAX_BYTES, _controls, _frame
from plugins.vn_renpy_container.compiled_editable import targets
from plugins.vn_renpy_container.compiled_graph import parse_graph
from plugins.vn_renpy_container.compiled_ui import symbol


FORMAT = 'resource_katawa_ui:english-ui-table'
CONFIG = {'locale':'en','build':'22296932'}
SOURCE_NAME = 'game/ui-strings.rpy'
SOURCE_LOCATION = (SOURCE_NAME,1,1767461189)
PLACEHOLDER = b'SCRIPTNEKO_EN_UI_CONSTANT'


def fail(condition,message='The exact Katawa English UI table changed'):
    if not condition:
        raise FormatError('source_fingerprint',message)


def digest(value):
    return sha256(value).hexdigest()


def protected(value):
    parsed=_controls(value,english_percent=True,python_percent=True)
    if not parsed or not parsed[1]:
        raise FormatError('control','Use the native Katawa UI formatting controls')
    return parsed[0],tuple(mark for mark in value if ord(mark)<32)


class Table(NamedTuple):
    frame: object
    node: object
    program: bytes
    spans: tuple
    graph: object


def capture(raw,cancellation=None):
    frame=_frame(raw,LEGACY_VARIANT)
    graph=parse_graph(frame.payload,cancellation,symbolic_items=True)
    fail(len(graph.nodes)==53 and graph.root==52 and symbol(graph,34)==('renpy.ast','PyCode')
         and graph.incoming[34]==[(30,1)])
    code=graph.nodes[34]
    fail(code.state==41 and graph.incoming[41]==[(34,-1)] and graph.nodes[41].children==[35,36,39,40])
    fail(graph.nodes[35].value==1 and graph.nodes[40].value==b'exec')
    location=tuple(graph.nodes[i].value for i in graph.nodes[39].children)
    fail(location==SOURCE_LOCATION and graph.nodes[23].kind=='unicode')
    node=graph.nodes[36]
    fail(node.kind=='unicode' and graph.incoming[36]==[(41,1)] and frame.payload[node.start]==ord('X'))
    data=node.value.encode('utf-8','strict')
    fail(frame.payload[node.start:node.stop]==b'X'+pack('<I',len(data))+data)
    try:
        module=ast.parse(data,mode='exec')
    except (SyntaxError,ValueError,RecursionError) as error:
        raise FormatError('source_fingerprint','Expected native static UI declaration syntax') from error
    offsets=[0]
    for line in data.splitlines(keepends=True):
        offsets.append(offsets[-1]+len(line))
    selected=[]
    writes=Counter()
    for row in ast.walk(module):
        if isinstance(row,ast.Assign):
            assigned=row.targets
        elif isinstance(row,ast.AugAssign):
            assigned=[row.target]
        else:
            continue
        for field in assigned:
            if not (isinstance(field,ast.Attribute) and isinstance(lookup:=field.value,ast.Subscript)
                    and isinstance(lookup.value,ast.Name) and lookup.value.id=='displayDict'
                    and isinstance(lookup.slice,ast.Constant) and lookup.slice.value=='en'):
                continue
            writes[field.attr]+=1
            value=row.value
            if field.attr.startswith('name_') or not isinstance(value,ast.Constant) or type(value.value) is not str:
                continue
            fail(isinstance(row,ast.Assign) and len(assigned)==1)
            begin=offsets[value.lineno-1]+value.col_offset
            stop=offsets[value.end_lineno-1]+value.end_col_offset
            fail(0<=begin<stop<=len(data))
            selected.append((begin,stop,field.attr,value.value))
    selected.sort()
    fail(len(selected)==97 and all(writes[name]==1 for _,_,name,_ in selected)
         and all(left[1]<=right[0] for left,right in zip(selected,selected[1:])))
    return Table(frame,node,data,tuple(selected),graph)


def locked_parts(table):
    attempt,start=[],0
    for begin,stop,_,_ in table.spans:
        attempt.extend((table.program[start:begin],PLACEHOLDER))
        start=stop
    attempt.append(table.program[start:])
    return {'prefix':digest(table.frame.payload[:table.node.start]),
            'suffix':digest(table.frame.payload[table.node.stop:]),'trailer':table.frame.trailer.hex(),
            'code_outside_values':digest(b''.join(attempt))}


def runtime_key(table):
    """Reproduce the observed Python 2 unicode location and PyCode hash inputs."""
    location=b"(u'game/ui-strings.rpy', 1, 1767461189)"
    return bytes((1,))+md5(location+table.program,usedforsecurity=False).digest()


@dataclass(frozen=True,slots=True)
class State:
    file: str


class KatawaEnglishUi:
    api_version=1
    version='1.0.0'
    format_id=FORMAT

    def __init__(self,cancellation=None):
        self.cancel=cancellation if cancellation is not None else Cancellation()

    def validate_config(self,options):
        if options!=CONFIG:
            raise FormatError('config','Select the exact local Katawa English UI build')

    def snapshot(self,raw,options):
        from .katawa_english_ui_pins import BINDINGS, GUARD
        self.validate_config(options)
        table=capture(raw,self.cancel)
        identities=tuple((key,*protected(value)) for _,_,key,value in table.spans)
        fail(locked_parts(table)==GUARD and identities==BINDINGS)
        units=tuple(Unit(key,value,order=i) for i,(_,_,key,value) in enumerate(table.spans))
        return Document(self.format_id,raw,units,State(digest(raw))),table

    def parse(self,raw,options):
        return self.snapshot(raw,options)[0]

    def render(self,document,translations,options):
        if type(document) is not Document or document.format_id!=self.format_id:
            raise FormatError('snapshot','Expected the original Katawa English UI document')
        original,table=self.snapshot(document.raw,options)
        if type(document.state) is not State or document.state!=original.state or document!=original:
            raise FormatError('snapshot','Katawa UI snapshot changed')
        admitted=targets(translations,{unit.key for unit in original.units})
        if type(document.state) is not State or document.state!=original.state or document!=original:
            raise FormatError('snapshot','Katawa UI snapshot changed during capture')
        parts,start=[],0
        expected=[]
        for (begin,stop,key,old),unit in zip(table.spans,original.units,strict=True):
            self.cancel.check()
            value=admitted.get(key,old)
            expected.append(replace(unit,source=value))
            if value==old:
                continue
            if protected(value)!=protected(old):
                raise FormatError('control','Preserve exact Katawa UI placeholders and line breaks')
            literal=('u'+json.dumps(value,ensure_ascii=False)).encode('utf-8','strict')
            parts.extend((table.program[start:begin],literal))
            start=stop
        if not parts:
            return original.raw
        parts.append(table.program[start:])
        program=b''.join(parts)
        fail(len(program)<=MAX_BYTES,'The Katawa UI edit exceeds its native byte budget')
        payload=table.frame.payload[:table.node.start]+b'X'+pack('<I',len(program))+program+table.frame.payload[table.node.stop:]
        output=zlib.compress(payload,9)+table.frame.trailer
        parsed,checked=self.snapshot(output,options)
        fail(parsed.units==tuple(expected) and runtime_key(checked)!=runtime_key(table))
        return output

    def parse_with_cancellation(self,raw,options,cancellation):
        return type(self)(cancellation).parse(raw,options)

    def render_with_cancellation(self,document,translations,options,cancellation):
        return type(self)(cancellation).render(document,translations,options)
