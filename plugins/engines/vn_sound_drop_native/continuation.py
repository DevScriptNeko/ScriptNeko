# SPDX-License-Identifier: GPL-3.0-only
"""Apply proven named predecessor links to exact Sound of Drop scene carriers."""
import ast
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re
import struct

from scriptneko.sdk import Cancellation, Document, FormatError
from .compiled import CompiledRpycLiterals, _frame, _text_name
from .compiled_graph import parse_graph
from .projection_graph import attrs, scalar, symbol

ID='vn_sound_drop_native:authored-continuation'
NATIVE={'variant':'rpyc-7.1.1.929-unlocked-english-percent-v2'}
VARIANT='sound-drop-en-fixed-named-continuations-v1'
PREDECESSORS='sound-drop-en-fixed-continuation-predecessors-v2'
ENVELOPE=b'SNSDCH\x01'
PIN='cb37bdbad474bf2b198f8ff50283f6cf9984791531c5d65419dceca73a9d8e91'


def fail(message,code='speaker_metadata'):
    raise FormatError(code,message)


def field(graph,index,key):
    row=(attrs(graph,index) or {}).get(key)
    return row[0] if row is not None else None


def text(graph,index,key):
    node=field(graph,index,key)
    return _text_name(graph.nodes[node]) if node is not None else None


def title_map(declaration,cancel):
    graph=parse_graph(_frame(declaration,NATIVE['variant']).payload,cancel)
    output={}
    for index in range(len(graph.nodes)):
        if symbol(graph,index)!=('renpy.ast','Define'):
            continue
        code=field(graph,index,'code')
        state=graph.nodes[code].state if code is not None else None
        if state is None or symbol(graph,code)!=('renpy.ast','PyCode'):
            continue
        body=graph.nodes[state]
        if body.kind!='tuple' or len(body.children)!=4:
            continue
        at=scalar(graph,body.children[1])
        source=_text_name(graph.nodes[at]) if at is not None else None
        if not source or len(source)>4096:
            continue
        try:
            constructor=ast.parse(source,mode='eval').body
        except (SyntaxError,ValueError,RecursionError):
            continue
        if not isinstance(constructor,ast.Call) or not isinstance(constructor.func,ast.Name) or constructor.func.id!='Character':
            continue
        options={key.arg:key.value for key in constructor.keywords}
        label=constructor.args[0] if constructor.args else options.get('name')
        if isinstance(label,ast.Constant) and label.value is None:
            continue
        alias=text(graph,index,'varname')
        if (not isinstance(label,ast.Call) or not isinstance(label.func,ast.Name) or label.func.id!='_'
                or label.keywords or len(label.args)!=1 or not isinstance(label.args[0],ast.Constant)
                or type(label.args[0].value) is not str or not alias or alias in output):
            fail('Expected the source-pinned Character label declaration')
        output[alias]=label.args[0].value
    if len(output)!=47:
        fail('Expected the exact source-pinned Character roster')
    copies=Counter(label.casefold() for label in output.values())
    return {alias:f'{label} [{alias}]' if copies[label.casefold()]>1 else label for alias,label in output.items()}


def english_says(raw,cancel,wanted):
    graph=parse_graph(_frame(raw,NATIVE['variant']).payload,cancel,symbolic_items=True)
    found={}
    for index in range(len(graph.nodes)):
        if symbol(graph,index)!=('renpy.ast','Translate') or text(graph,index,'language')!='english':
            continue
        block=field(graph,index,'block')
        if block is None or graph.nodes[block].kind!='list' or len(graph.nodes[block].children)!=1:
            continue
        say,=graph.nodes[block].children
        literal=field(graph,say,'what')
        identifier=text(graph,index,'identifier')
        if symbol(graph,say)!=('renpy.ast','Say') or literal not in wanted or not identifier:
            continue
        if literal in found:
            fail('Native continuation text has a shared translation route')
        found[literal]=(sha256(identifier.encode()).hexdigest(),text(graph,say,'who'))
    return found


class SoundDropContinuation:
    api_version=1
    format_id=ID
    version='1.0.0'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()
        self.parent=CompiledRpycLiterals(self.cancellation)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','parent','inactive_sha256','trailer','links'}
                or config['variant'] not in (VARIANT,PREDECESSORS) or config['parent'] not in (
                    'vn_renpy_container:rpyc','vn_renpy_container:rpyc-editable')
                or type(config['inactive_sha256']) is not str or not re.fullmatch('[0-9a-f]{64}',config['inactive_sha256'])
                or type(config['trailer']) is not str or not re.fullmatch('[0-9a-f]{32}',config['trailer'])
                or not isinstance(config['links'],(list,tuple)) or not 1<=len(config['links'])<=21):
            fail('Expected the scoped source-pinned continuation configuration','config')
        seen=set()
        for row in config['links']:
            if (not isinstance(row,(list,tuple)) or len(row)!=4 or type(row[0]) is not int
                    or not 0<row[0]<510000 or row[0] in seen or type(row[1]) is not str or not re.fullmatch('[0-9a-f]{64}',row[1])
                    or type(row[2]) is not int or not 0<row[2]<510000
                    or not (row[3] is None and config['variant']==PREDECESSORS
                        or type(row[3]) is str and row[3].isascii() and row[3].isidentifier())):
                fail('Invalid source-pinned continuation target','config')
            seen.add(row[0])

    def projection(self,raw,config):
        self.validate_config(config)
        first = len(ENVELOPE) + 4
        if type(raw) is not bytes or not first < len(raw) <= 32 * 1024**2 or not raw.startswith(ENVELOPE):
            fail('Expected native actor carrier envelope')
        size, = struct.unpack_from('<I', raw, len(ENVELOPE))
        split = first + size
        if not 0 < size <= 128 * 1024 or split >= len(raw):
            fail('Expected a bounded native actor carrier declaration')
        declaration, native = raw[first:split], raw[split:]
        if sha256(declaration).hexdigest() != PIN:
            actor = _frame(declaration, NATIVE['variant'])
            given = tuple(sha256(channel).hexdigest() for channel in (actor.payload, actor.inactive, actor.trailer))
            normalized = ('e04d6bc4909d5e2db1d224a5ce16d4e7f444be84676295dcfd2f3deee66eaae5',
                          '5236b70dc1c5c4d624a8594493e04d398228e9d699db2ef4a855940bb0f29673',
                          'cccfdd278b24800c2d50a9c098d6aa8658d242d8c980660f98f0f2e06a0bb25c')
            if given != normalized:
                fail('The original Sound of Drop declaration changed')
        frame=_frame(native,NATIVE['variant'])
        if sha256(frame.inactive).hexdigest()!=config['inactive_sha256'] or frame.trailer.hex()!=config['trailer']:
            fail('English scene identity changed')
        labels=title_map(declaration,self.cancellation)
        wanted={node for link in config['links'] for node in (link[0],link[2])}
        active_says=english_says(native,self.cancellation,wanted)
        additions={}
        for node,identifier,parent,alias in config['links']:
            if (active_says.get(node)!=(identifier,'extend') or parent not in active_says
                    or active_says[parent][1]!=alias or (alias is not None and alias not in labels)):
                fail('Native English continuation anchors changed')
            additions[node]=labels.get(alias)
        before=self.parent.parse(native,NATIVE)
        units=tuple(replace(unit,speaker=additions.get(span.node,labels.get(unit.speaker,unit.speaker)))
                    for unit,span in zip(before.units,before.state.spans,strict=True)
                    if span.editable or config['parent']=='vn_renpy_container:rpyc')
        if not set(additions)<={unit.order for unit in units}:
            fail('A proven continuation was absent from the source')
        return Document(ID,raw,units,None,before.diagnostics),before,raw[:split]

    def parse(self,raw,config):
        return self.projection(raw,config)[0]

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('Expected the original Sound of Drop continuation document','snapshot')
        scoped,before,context=self.projection(document.raw,config)
        if scoped!=document:
            fail('Sound of Drop continuation document changed','snapshot')
        if not translations.keys()<={unit.key for unit in scoped.units}:
            fail('A target is outside the visible Sound of Drop scene','unknown_key')
        result=context+self.parent.render(before,translations,NATIVE)
        self.parse(result,config)
        return result
