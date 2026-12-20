# SPDX-License-Identifier: GPL-3.0-only
"""Edit six presentation lines in the exact Arcade credits scroll."""

import ast
from dataclasses import replace
from hashlib import sha256
import json
from struct import pack
import unicodedata
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .arcade_branch import character_shape, source_shape
from .arcade_continuation import ArcadeContinuationSpeakers, VARIANT, field
from .compiled import MAX_BYTES, _frame, _same, _text_name
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import exclusive_attrs, scalar, symbol


FORMAT = 'vn_renpy_container:arcade-credit-headings'
ROLE_LINES = (6,42,49,53,94,96)
CREDIT_OWNER = 17802
CAPTURE = 'qualified credits heading'
SHAPE = 'a9fd8a3470e17b05db26e5a91cdceaf63dfe2217cba9e2daa8202574ebd056b4'
CHARACTERS = '863fb0e6eabbb986b74e22eb4dd2ac62919861723156f3ec0d72c4fe041d6c9c'


def require(condition, message):
    if not condition:
        raise FormatError('layout',message)


def key(number):
    return f'arcade-credit-line-{number+1:03d}'


def heading(text):
    return (type(text) is str and 1<=len(text)<=160 and text==text.strip() and not any(ch in '{}[]' for ch in text)
            and all(not unicodedata.category(ch).startswith('C') for ch in text))


def detect(raw, cancel):
    frame = _frame(raw,VARIANT)
    graph = parse_graph(frame.payload,cancel,symbolic_items=True)
    require(CREDIT_OWNER<len(graph.nodes) and symbol(graph,CREDIT_OWNER)==('renpy.ast','Define'),
            'Expected the exact Arcade credits definition')
    owned = exclusive_attrs(graph,CREDIT_OWNER)
    require(owned is not None,'Credits definition fields are shared')
    dictionary, attrs = owned
    require(_text_name(graph.nodes[attrs['store'][0]])=='store'
            and _text_name(graph.nodes[attrs['varname'][0]])=='credtext','Expected the original credits identity')
    code, offset = attrs['code']
    program = graph.nodes[code]
    require(symbol(graph,code)==('renpy.ast','PyCode') and graph.incoming[code]==[(dictionary,offset)]
            and program.state is not None and graph.incoming[program.state]==[(code,-1)],'Credits program has another owner')
    state = graph.nodes[program.state]
    require(state.kind=='tuple' and len(state.children)==4,'Unknown credits program state')
    stamp, expression, location, mode = state.children
    site = graph.nodes[location]
    require(graph.nodes[stamp].value==1 and _text_name(graph.nodes[mode])=='eval'
            and site.kind=='tuple' and len(site.children)==4 and site.children[2]==expression
            and graph.incoming[location]==[(program.state,2)]
            and set(graph.incoming[expression])=={(program.state,1),(location,2)},'Unexpected credits program alias')
    leaf = scalar(graph,expression)
    require(leaf is not None and symbol(graph,expression)==('renpy.ast','PyExpr'),'Expected direct credits program')
    args = graph.nodes[expression].children[1]
    require(graph.incoming[leaf]==[(args,0)] and graph.incoming[args]==[(expression,1)],'Credits literal is shared')
    span = graph.nodes[leaf]
    try:
        tree = ast.parse(span.value,mode='eval')
    except (SyntaxError,ValueError,RecursionError) as error:
        raise FormatError('layout','Unexpected native credits program') from error
    call = tree.body
    require(isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id=='_'
            and len(call.args)==1 and not call.keywords,'Expected the original credits translation marker')
    literal = call.args[0]
    require(isinstance(literal,ast.Constant) and type(literal.value) is str,'Expected one direct credits string')
    lines = literal.value.split('\n')
    require(len(lines)==98 and all(heading(lines[n]) for n in ROLE_LINES),'The exact credits headings or line breaks changed')
    program_lines = span.value.splitlines(keepends=True)
    before = ''.join(program_lines[:literal.lineno-1])+program_lines[literal.lineno-1].encode()[:literal.col_offset].decode()
    after = program_lines[literal.end_lineno-1].encode()[literal.end_col_offset:].decode()+''.join(program_lines[literal.end_lineno:])
    return frame, span, before, after, lines


def new_raw(bind, lines):
    frame, span, before, after, _ = bind
    literal = 'u'+json.dumps('\n'.join(lines),ensure_ascii=True)
    encoded = (before+literal+after).encode('utf8')
    payload = frame.payload[:span.start]+b'X'+pack('<I',len(encoded))+encoded+frame.payload[span.stop:]
    active = zlib.compress(payload,9)
    result = (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))+
              pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
    require(len(result)<=MAX_BYTES,'Credits output exceeds the native size limit')
    return result


def witness(binding, cancel):
    lines = list(binding[4])
    for number in ROLE_LINES:
        lines[number] = CAPTURE
    return source_shape(new_raw(binding,lines),'adjacent',cancel)


class ArcadeCreditHeadings:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancel = cancellation or Cancellation()
        self.base = ArcadeContinuationSpeakers(cancellation=self.cancel)

    def validate_config(self,config):
        self.base.validate_config(config)
        if config['base']!='story' or character_shape(config)!=CHARACTERS:
            raise FormatError('config','Expected the original Arcade finale profile')

    def project(self,raw,config):
        self.validate_config(config)
        binding = detect(raw,self.cancel)
        require(witness(binding,self.cancel)==SHAPE,'Arcade credits renderer, attributions or native source changed')
        stock = self.base.parse(raw,config)
        units = stock.units+tuple(Unit(key(i),binding[4][i],order=len(stock.units)+sequence)
                                  for sequence,i in enumerate(ROLE_LINES))
        return stock,binding,Document(FORMAT,raw,units,None,stock.diagnostics)

    def parse(self,raw,config):
        return self.project(raw,config)[2]

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=FORMAT or document.state is not None:
            raise FormatError('snapshot','Expected original Arcade credits document')
        story,binding,original = self.project(document.raw,config)
        if not _same(document,original):
            raise FormatError('snapshot','Arcade credits document changed')
        edits = targets(translations,{unit.key for unit in original.units})
        if not _same(document,original):
            raise FormatError('snapshot','Arcade credits document changed during target capture')
        slots = {key(i):i for i in ROLE_LINES}
        output = self.base.render(story,{k:v for k,v in edits.items() if k not in slots},config)
        public = {k:v for k,v in edits.items() if k in slots and binding[4][slots[k]]!=v}
        if public:
            binding = detect(output,self.cancel)
            lines = list(binding[4])
            for name,text in public.items():
                if not heading(text):
                    raise FormatError('controls','Credits headings must be single lines without tags or substitutions',name)
                lines[slots[name]] = text
            output = new_raw(binding,lines)
        fresh = self.parse(output,config)
        expected = tuple(replace(unit,source=edits.get(unit.key,unit.source)) for unit in original.units)
        if fresh.units!=expected:
            raise FormatError('verification','Arcade credits export changed another visible field')
        return output
