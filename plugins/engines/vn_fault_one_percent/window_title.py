# SPDX-License-Identifier: GPL-3.0-only
"""Exact display-only Ren'Py caption projection for the shipped Fault One script."""

import ast
from collections.abc import Mapping
from hashlib import sha256
import struct
import unicodedata
import zlib

from plugins.vn_renpy_container.compiled import _frame
from plugins.vn_renpy_container.compiled_graph import parse_graph
from plugins.vn_renpy_container.compiled_ui import symbol
from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_fault_one_percent:window-title'
VARIANT = 'rpyc-fault-6.99.13-observed-unlocked-literals-v1'
UNIT = 'window-title'
STOCK = 'fault - milestone one'
PAYLOAD = '387dacfa5acaaec0cdc53e9f5c1cfcb716622a52d0cf9ccb472f62f3b028851e'
INACTIVE = 'e2b19a279027324527a002cdbf86303b3095f196ad4c239c8e67e85a64eae3f7'
TRAILER = '846b132a19a025a67ff1c2226a49da0ec7dd59f27a7c4f2bf26927918027cc49'


def require(condition,message='The exact Fault One caption carrier differs.'):
    if not condition:
        raise FormatError('source_fingerprint',message)


def text(value):
    if (type(value) is not str or not 1<=len(value)<=256 or value.strip()!=value
            or any(unicodedata.category(character).startswith('C') or character in '\u2028\u2029' for character in value)):
        raise FormatError('text','Use a single window title with at most 256 display characters.')
    return value


def pickle_string(value):
    raw = value.encode('ascii')
    return b'X'+struct.pack('<I',len(raw))+raw


def inspect(raw):
    require(type(raw) is bytes and 0<len(raw)<=1024*1024)
    frame = _frame(raw,VARIANT)
    require(sha256(frame.inactive).hexdigest()==INACTIVE and sha256(frame.trailer).hexdigest()==TRAILER)
    graph = parse_graph(frame.payload,symbolic_items=True)
    require(len(graph.nodes)>22)
    leaf = graph.nodes[16]
    require(leaf.kind=='unicode' and leaf.value.isascii() and graph.incoming[16]==[(22,1)]
            and graph.incoming[22]==[(14,-1)] and symbol(graph,14)==('renpy.ast','PyCode')
            and frame.payload[leaf.start:leaf.start+1]==b'X')
    try:
        tree = ast.parse(leaf.value)
    except (SyntaxError,ValueError,RecursionError) as error:
        raise FormatError('source_fingerprint','Fault One caption script cannot be parsed safely.') from error
    getters = [entry for entry in tree.body if isinstance(entry,ast.FunctionDef) and entry.name=='get_window_title']
    require(len(getters)==1 and len(getters[0].body)==2)
    _,branch = getters[0].body
    require(isinstance(branch,ast.If) and len(branch.orelse)==1 and isinstance(branch.orelse[0],ast.Return))
    result = branch.orelse[0].value
    require(isinstance(result,(ast.Attribute,ast.Constant)) and result.lineno==result.end_lineno)
    if isinstance(result,ast.Attribute):
        require(ast.unparse(result)=='config.name')
        title = STOCK
    else:
        require(result.kind=='u' and type(result.value) is str)
        title = text(result.value)
    line_start = sum(len(line) for line in leaf.value.splitlines(keepends=True)[:result.lineno-1])
    start,end = line_start+result.col_offset,line_start+result.end_col_offset
    fixed = leaf.value[:start]+'config.name'+leaf.value[end:]
    canonical = frame.payload[:leaf.start]+pickle_string(fixed)+frame.payload[leaf.stop:]
    require(sha256(canonical).hexdigest()==PAYLOAD)
    return title,frame,leaf,start,end


class FaultOneWindowTitle:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    def validate_config(self,config):
        if not isinstance(config,Mapping) or config:
            raise FormatError('config','The Fault One caption projection takes no options.')

    def parse(self,raw,config):
        self.validate_config(config)
        title,*_ = inspect(raw)
        return Document(FORMAT,raw,(Unit(UNIT,title,order=0),),None)

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping) or set(translations)-{UNIT}:
            raise FormatError('snapshot','Expected a single exact Fault One caption edit.')
        title,frame,leaf,start,end = inspect(document.raw)
        if document!=Document(FORMAT,document.raw,(Unit(UNIT,title,order=0),),None):
            raise FormatError('snapshot','Fault One caption document changed.')
        edited = text(translations.get(UNIT,title))
        if edited==title:
            return document.raw
        expr = 'u'+ascii(edited)
        revised = pickle_string(leaf.value[:start]+expr+leaf.value[end:])
        payload = frame.payload[:leaf.start]+revised+frame.payload[leaf.stop:]
        active = zlib.compress(payload,9)
        raw = (b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
               +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        require(inspect(raw)[0]==edited)
        return raw
