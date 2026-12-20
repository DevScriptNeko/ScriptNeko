# SPDX-License-Identifier: GPL-3.0-only
"""Project three narrated map captions from the exact Everlasting Summer build."""

import ast
from collections.abc import Mapping
from hashlib import sha256
import struct
import unicodedata
import zlib

from .compiled import _frame
from .compiled_graph import parse_graph
from .compiled_ui import attrs, symbol
from .everlasting_locale_actor import V
from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_renpy_container:everlasting-map-narration'
SOURCE = 'game/control/mapclass.rpyc'
STOCK_SHA = 'b2cd284e2762d534786323a0c856e3be48c2a79f54b3782ca44d40c0021c9f9b'
INACTIVE = '47afa1bd38445432bbacd2c4cedb05d43db1678497feb98fc3d42912eb0096d1'
TRAILER = 'f6a6219b1cbbbb2d9ae53be533fe4980ef2ac488d2b474feb626d46eaf84d569'
NORMALIZED = 'ca2bbbd80a6b0f74cdae5c86d9e8ad22b7605d224d9ef0ab1271144340fb651a'


def require(expression):
    if not expression:
        raise FormatError('source_fingerprint','The expected native map caption layout differs.')


def text(value):
    if (type(value) is not str or not 0<len(value)<=300 or value.strip()!=value or any(c in '{}[]%' for c in value)
            or any(unicodedata.category(c).startswith('C') or c in '\u2028\u2029' for c in value)):
        raise FormatError('text','Use a single plain map caption without markup or interpolation.')
    return value


def ascii_pickle(value):
    return b'X'+struct.pack('<I',len(value))+value


def splice(source, edits):
    for start,end,value in reversed(edits):
        source = source[:start]+value+source[end:]
    return source


def structure(raw):
    frame = _frame(raw,V)
    require(sha256(frame.inactive).hexdigest()==INACTIVE and sha256(frame.trailer).hexdigest()==TRAILER)
    graph = parse_graph(frame.payload,symbolic_items=True,ascii_int=True)
    require(len(graph.nodes)>241 and symbol(graph,165)==('renpy.ast','PyCode')
            and graph.incoming[167]==[(171,1)] and graph.incoming[171]==[(165,-1)])
    say = attrs(graph,200)
    label = attrs(graph,151)
    require(symbol(graph,200)==('renpy.ast','Say') and symbol(graph,151)==('renpy.ast','Label')
            and graph.nodes[label['name'][0]].value=='nothing_here'
            and graph.nodes[say['what'][0]].value=='%(random)s' and graph.nodes[say['who'][0]].value is None)
    leaf = graph.nodes[167]
    require(leaf.kind=='unicode' and frame.payload[leaf.start:leaf.start+1]==b'X')
    try:
        parsed = ast.parse(leaf.value)
    except (RecursionError,SyntaxError,ValueError) as error:
        raise FormatError('source_fingerprint','Native map caption source is invalid.') from error
    require(len(parsed.body)==1 and isinstance(parsed.body[0],ast.Assign))
    assignment = parsed.body[0]
    expression = assignment.value
    require([ast.unparse(target) for target in assignment.targets]==['random']
            and isinstance(expression,ast.Call) and ast.unparse(expression.func)=='renpy.random.choice'
            and len(expression.args)==1 and not expression.keywords)
    choices, = expression.args
    require(isinstance(choices,(ast.List,ast.Tuple)) and len(choices.elts)==3)
    source = leaf.value.encode('utf8')
    lines = source.splitlines(keepends=True)
    bounds = []
    for index,node in enumerate(choices.elts):
        require(isinstance(node,ast.Constant) and node.lineno==node.end_lineno)
        base = sum(map(len,lines[:node.lineno-1]))
        bounds.append((Unit(f'map-narration-{index+1}',text(node.value),order=index),
                       base+node.col_offset,base+node.end_col_offset))
    require(all(0<=a<b<=len(source) for _,a,b in bounds)
            and all(left[2]<=right[1] for left,right in zip(bounds,bounds[1:])))
    return frame,leaf,source,bounds


def payload(frame,leaf,source):
    return frame.payload[:leaf.start]+ascii_pickle(source)+frame.payload[leaf.stop:]


def normalized(frame,leaf,source,bounds):
    return sha256(payload(frame,leaf,splice(source,[(a,b,b"'caption'") for _,a,b in bounds]))).hexdigest()


def inspect(raw):
    require(type(raw) is bytes and 0<len(raw)<=1024*1024)
    frame,leaf,source,bounds = structure(raw)
    require(normalized(frame,leaf,source,bounds)==NORMALIZED)
    return frame,leaf,source,bounds


class EverlastingMapNarration:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    def validate_config(self,config):
        if not isinstance(config,Mapping) or config:
            raise FormatError('config','The exact map caption format has no options.')

    def parse(self,raw,config):
        self.validate_config(config)
        _,_,_,rows = inspect(raw)
        return Document(FORMAT,raw,tuple(unit for unit,_,_ in rows),None)

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected the exact map caption source and edited values.')
        frame,leaf,source,bounds = inspect(document.raw)
        units = tuple(unit for unit,_,_ in bounds)
        if document!=Document(FORMAT,document.raw,units,None) or set(translations)-{unit.key for unit in units}:
            raise FormatError('snapshot','Map captions differ from the native snapshot.')
        changes = [(start,end,('u'+ascii(text(translations[unit.key]))).encode('ascii'))
                   for unit,start,end in bounds if unit.key in translations and translations[unit.key]!=unit.source]
        if not changes:
            return document.raw
        active = zlib.compress(payload(frame,leaf,splice(source,changes)),9)
        raw = (b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
               +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        require(tuple(unit.source for unit in self.parse(raw,config).units)
                ==tuple(translations.get(unit.key,unit.source) for unit in units))
        return raw
