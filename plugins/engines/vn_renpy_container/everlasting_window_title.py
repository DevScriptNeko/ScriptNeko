# SPDX-License-Identifier: GPL-3.0-only
"""Bounded projection of the exact native Everlasting Summer caption literals."""

import ast
from collections.abc import Mapping
from hashlib import sha256
import struct
import unicodedata
import zlib

from .compiled import _frame
from .compiled_graph import parse_graph
from .compiled_ui import symbol
from .everlasting_locale_actor import V
from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_renpy_container:everlasting-window-title'
FALLBACK = 'default'
CONDITIONS = {'english':'en','spanish':'es','italian':'it','chinese':'zh','portuguese':'pt','turkish':'tr'}
ROUTES = (*CONDITIONS.values(),FALLBACK)
APP_ROUTES = {**{key:key for key in CONDITIONS.values()},'ru':FALLBACK,'fr':FALLBACK}
INACTIVE = 'bf3089e7eefa301f23f59217e1bde452ba1feb0ff219743667e4c17f964add4a'
TRAILER = '7cb79b095c610a7c35200c619fa3e6bd697d2965444de4b0e961c78897c4d81b'
NORMALIZED = '3c0ac60291fe2e12a399be11a4b5be169d1b6d6a683d768ab1cf94abe65248a7'


def require(flag):
    if not flag:
        raise FormatError('source_fingerprint','The expected Everlasting Summer caption layout changed.')


def title_value(value):
    if (type(value) is not str or not 1<=len(value)<=256 or value.strip()!=value
            or any(unicodedata.category(c).startswith('C') or c in '\u2028\u2029' for c in value)):
        raise FormatError('text','Use a single caption of at most 256 display characters.')
    return value


def literal(statement):
    require(isinstance(statement,ast.Assign) and len(statement.targets)==1
            and ast.unparse(statement.targets[0])=='config.window_title'
            and isinstance(statement.value,ast.Constant) and type(statement.value.value) is str
            and statement.value.lineno==statement.value.end_lineno)
    title_value(statement.value.value)
    return statement.value


def title_spans(frame):
    require(sha256(frame.inactive).hexdigest()==INACTIVE and sha256(frame.trailer).hexdigest()==TRAILER)
    graph = parse_graph(frame.payload,symbolic_items=True)
    require(len(graph.nodes)>41 and symbol(graph,34)==('renpy.ast','PyCode') and graph.nodes[34].state==41
            and graph.incoming[36]==[(41,1)] and graph.incoming[41]==[(34,-1)])
    leaf = graph.nodes[36]
    require(leaf.kind=='unicode' and frame.payload[leaf.start:leaf.start+1]==b'X')
    try:
        tree = ast.parse(leaf.value)
    except (SyntaxError,ValueError,RecursionError) as error:
        raise FormatError('source_fingerprint','Everlasting Summer caption script cannot be parsed.') from error
    roots = [node for node in tree.body if isinstance(node,ast.If)
             and ast.unparse(node.test)=="_preferences.language == 'english'"]
    require(len(roots)==1)
    branch = roots[0]
    values = {}
    for language,route in CONDITIONS.items():
        require(isinstance(branch,ast.If) and ast.unparse(branch.test)==f'_preferences.language == {language!r}'
                and len(branch.body)==len(branch.orelse)==1)
        values[route] = literal(branch.body[0])
        branch = branch.orelse[0]
    values[FALLBACK] = literal(branch)
    raw = leaf.value.encode('utf-8')
    lines = raw.splitlines(keepends=True)
    spans = {}
    prior = 0
    for route,expr in values.items():
        base = sum(len(line) for line in lines[:expr.lineno-1])
        start,end = base+expr.col_offset,base+expr.end_col_offset
        require(prior<=start<end and end<=len(raw))
        spans[route] = start,end,expr.value
        prior = end
    return leaf,raw,spans


def pickle_string(value):
    return b'X'+struct.pack('<I',len(value))+value


def payload_with(frame,leaf,replacement):
    return frame.payload[:leaf.start]+pickle_string(replacement)+frame.payload[leaf.stop:]


def normalized_payload(frame,leaf,source,spans):
    for route in reversed(ROUTES):
        left,right,_ = spans[route]
        source = source[:left]+b"'caption'"+source[right:]
    return sha256(payload_with(frame,leaf,source)).hexdigest()


def inspect(raw):
    require(type(raw) is bytes and 0<len(raw)<=1024*1024)
    frame = _frame(raw,V)
    leaf,source,spans = title_spans(frame)
    require(normalized_payload(frame,leaf,source,spans)==NORMALIZED)
    return frame,leaf,source,spans


class EverlastingWindowTitle:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    def validate_config(self,config):
        if not isinstance(config,Mapping) or set(config)!={'locale'} or type(config['locale']) is not str or config['locale'] not in APP_ROUTES:
            raise FormatError('config','Select a qualified Everlasting Summer language for the window caption.')

    def parse(self,raw,config):
        self.validate_config(config)
        _,_,_,spans = inspect(raw)
        selected = APP_ROUTES[config['locale']]
        _,_,title = spans[selected]
        return Document(FORMAT,raw,(Unit('window-title-'+selected,title,order=0),),None)

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected one qualified caption document.')
        frame,leaf,source,spans = inspect(document.raw)
        route = APP_ROUTES[config['locale']]
        key = 'window-title-'+route
        start,end,title = spans[route]
        if document!=Document(FORMAT,document.raw,(Unit(key,title,order=0),),None) or set(translations)-{key}:
            raise FormatError('snapshot','The window caption document or edit key changed.')
        edited = title_value(translations.get(key,title))
        if edited==title:
            return document.raw
        quoted = ('u'+ascii(edited)).encode('ascii')
        payload = payload_with(frame,leaf,source[:start]+quoted+source[end:])
        active = zlib.compress(payload,9)
        raw = (b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
               +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        _,_,_,fresh = inspect(raw)
        require(fresh[route][2]==edited and all(fresh[other][2]==spans[other][2] for other in ROUTES if other!=route))
        return raw
