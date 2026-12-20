# SPDX-License-Identifier: GPL-3.0-only
"""Project the two authored Fatal Twelve title literals without changing the source program."""

import ast
from collections.abc import Mapping
from hashlib import sha256
import struct
import zlib

from .compiled import _frame
from .compiled_graph import parse_graph
from .compiled_ui import symbol
from .everlasting_window_title import payload_with, title_value
from scriptneko.sdk import Document, FormatError, Unit


FORMAT='vn_renpy_container:fatal-twelve-shared-titles'
VARIANT='rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5'
CONFIG={'variant':'steam-fatal-twelve-direct-shared-captions-v1'}
TARGETS={'config.window_title':'window-caption','config.name':'game-name'}
INACTIVE='28976b2ae6968139524581d2f88b298b15260f252a63e535a94983d6d77e0a6c'
TRAILER='7c63a16fb96eed7f83458ad0c583f6185c3c7b9397594a3bb728df6f19ef2b43'
NORMALIZED='307d7cccb90fa13aedebf1dfe7f38b12540805dcc4307ef83b3df5ccecc92cbf'


def require(condition):
    if not condition:
        raise FormatError('source_fingerprint','The exact Fatal Twelve title script does not match.')


def encode_text(text):
    return ('u'+ascii(title_value(text))).encode('ascii')


def patched(source,spans,replacements):
    for key,(start,end,_) in sorted(spans.items(),key=lambda x:x[1][0],reverse=True):
        if key in replacements:
            source=source[:start]+encode_text(replacements[key])+source[end:]
    return source


def inspect(raw):
    require(type(raw) is bytes and 0<len(raw)<64*1024)
    frame=_frame(raw,VARIANT)
    require(sha256(frame.inactive).hexdigest()==INACTIVE and sha256(frame.trailer).hexdigest()==TRAILER)
    graph=parse_graph(frame.payload,symbolic_items=True)
    require(len(graph.nodes)>41 and symbol(graph,34)==('renpy.ast','PyCode')
            and graph.nodes[34].state==41 and graph.incoming[36]==[(41,1)] and graph.incoming[41]==[(34,-1)])
    leaf=graph.nodes[36]
    require(leaf.kind=='unicode' and frame.payload[leaf.start:leaf.start+1]==b'X')
    source=leaf.value.encode('utf8')
    lines=source.splitlines(keepends=True)
    spans={}
    try:
        tree=ast.parse(leaf.value)
    except (SyntaxError,ValueError,RecursionError) as error:
        raise FormatError('source_fingerprint','The title assignment cannot be read.') from error
    for statement in tree.body:
        if not isinstance(statement,ast.Assign) or len(statement.targets)!=1:
            continue
        key=TARGETS.get(ast.unparse(statement.targets[0]))
        if key is None:
            continue
        expr=statement.value
        require(key not in spans and isinstance(expr,ast.Constant) and type(expr.value) is str
                and expr.lineno==expr.end_lineno)
        start=sum(map(len,lines[:expr.lineno-1]))
        spans[key]=start+expr.col_offset,start+expr.end_col_offset,title_value(expr.value)
    require(set(spans)==set(TARGETS.values()))
    masked=patched(source,spans,dict.fromkeys(spans,'caption'))
    require(sha256(payload_with(frame,leaf,masked)).hexdigest()==NORMALIZED)
    return frame,leaf,source,spans


class FatalTwelveTitles:
    api_version,format_id,version=1,FORMAT,'1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact Fatal Twelve title projection.')

    def parse(self,raw,config):
        self.validate_config(config)
        _,_,_,spans=inspect(raw)
        return Document(FORMAT,raw,tuple(Unit(key,spans[key][2],order=i) for i,key in enumerate(TARGETS.values())),None)

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected a verified Fatal Twelve title document.')
        frame,leaf,source,spans=inspect(document.raw)
        baseline=self.parse(document.raw,config)
        if baseline!=document or translations.keys()-spans.keys():
            raise FormatError('snapshot','The exact title fields changed.')
        edits={key:title_value(value) for key,value in translations.items() if value!=spans[key][2]}
        if not edits:
            return document.raw
        changed=patched(source,spans,edits)
        active=zlib.compress(payload_with(frame,leaf,changed),9)
        raw=(b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
             +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        require({unit.key:unit.source for unit in self.parse(raw,config).units}
                == {key:spans[key][2] for key in spans}|edits)
        return raw
