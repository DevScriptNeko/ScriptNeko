# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded proof codec for Sona's English purple display values."""
from ast import Assign, Constant, Dict, Name, parse as parse_source
from collections.abc import Mapping
from hashlib import sha256
import json
import struct
import unicodedata
import zlib

from .compiled import _RPC2, _attributes, _frame, _same
from .compiled_graph import parse_graph
from .sona_krkr_dialogue import FRAME, exact_class, unicode_instruction
from scriptneko.sdk import Document, FormatError, Unit


CODEC = 'vn_renpy_container:sona-purple-english-display'
VARIANT = 'sona-krkr-7.5.3.22090809-purple-screen-values-v1'
UNREFERENCED = 62
QUALIFIED = frozenset(range(70))-{UNREFERENCED}
STRUCTURE_SHA256 = '55998da7334c21556c3b2874642228286e3826509133af2531ed79301e38b1e9'
FORBIDDEN = frozenset('[]{}^<>\\|')


def assert_scope(valid):
    if not valid:
        raise FormatError('statement_scope','The exact Sona-Nyl purple display table changed')


def whitespace(value):
    if (type(value) is not str or not value.strip() or len(value)>4096
            or any(ch in FORBIDDEN or (ch!='\n' and unicodedata.category(ch).startswith('C')) for ch in value)):
        return None
    parts = []
    for line in value.split('\n'):
        text = line.strip()
        if text:
            parts.append((line[:len(line)-len(line.lstrip())],line[len(line.rstrip()):]))
        else:
            parts.append(line)
    return tuple(parts)


def table_spans(source):
    try:
        module = parse_source(source)
    except (SyntaxError, ValueError) as exc:
        raise FormatError('statement_scope','The exact Sona-Nyl display source no longer parses') from exc
    assert_scope(len(module.body)==3)
    table = module.body[0]
    assert_scope(isinstance(table,Assign) and len(table.targets)==1 and isinstance(table.targets[0],Name)
                 and table.targets[0].id=='PURPLE_TEXT' and isinstance(table.value,Dict))
    table = table.value
    assert_scope(len(table.keys)==len(table.values)==70)
    raw = source.encode('utf-8')
    starts = [0]
    for line in raw.splitlines(keepends=True):
        starts.append(starts[-1]+len(line))
    ordered = []
    for key,value in zip(table.keys,table.values,strict=True):
        assert_scope(isinstance(key,Constant) and type(key.value) is str and key.value.startswith('purple_')
                     and isinstance(value,Constant) and type(value.value) is str and value.lineno==value.end_lineno)
        assert_scope(whitespace(value.value) is not None)
        left = starts[value.lineno-1]+value.col_offset
        right = starts[value.end_lineno-1]+value.end_col_offset
        assert_scope(0<=left<right<=len(raw) and (not ordered or ordered[-1][2]<=left))
        ordered.append((key.value,left,right,value.value))
    assert_scope(len({item[0] for item in ordered})==70)
    return raw,tuple(ordered)


def spelled(raw, ordered, replacements):
    result = []
    previous = 0
    for pos,value in sorted(replacements.items()):
        _,left,right,_ = ordered[pos]
        result.extend((raw[previous:left],value))
        previous = right
    return b''.join((*result,raw[previous:]))


def active_table(native):
    frame = _frame(native,FRAME)
    graph = parse_graph(frame.payload,symbolic_items=True)
    nodes = graph.nodes
    assert_scope(len(nodes)>121 and exact_class(graph,nodes[108],'Python'))
    python = _attributes(graph,108,{})
    assert_scope(python and python[2] and python[1].get('code')==(113,1))
    code = nodes[113]
    state = nodes[121]
    literal = nodes[115]
    assert_scope(exact_class(graph,code,'PyCode') and code.state==121 and state.kind=='tuple'
                 and len(state.children)==5 and state.children[1]==115 and nodes[state.children[3]].value=='exec'
                 and graph.incoming[113]==[(python[0],1)] and graph.incoming[121]==[(113,-1)]
                 and graph.incoming[115]==[(121,1)] and literal.kind=='unicode'
                 and frame.payload[literal.start:literal.start+1]==b'X')
    raw,ordered = table_spans(literal.value)
    return frame,literal,raw,ordered


class PurpleDisplay:
    api_version = 1
    format_id = CODEC
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant': VARIANT}:
            raise FormatError('config','Select the exact Sona-Nyl purple display variant')

    def parse(self,native,config):
        self.validate_config(config)
        _,_,raw,ordered = active_table(native)
        fingerprint = sha256(spelled(raw,ordered,{i:b'""' for i in QUALIFIED})).hexdigest()
        assert_scope(fingerprint==STRUCTURE_SHA256)
        keys = sorted(QUALIFIED)
        units = tuple(Unit(f'purple-overlay-{i:03d}',ordered[i][3],order=order)
                      for order,i in enumerate(keys))
        return Document(CODEC,native,units,tuple(keys))

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Select the exact parsed Sona-Nyl purple display table')
        baseline = self.parse(document.raw,config)
        if not _same(document,baseline):
            raise FormatError('snapshot','The Sona-Nyl purple display snapshot changed')
        frame,literal,source,ordered = active_table(baseline.raw)
        by_key = {unit.key:(index,unit.source) for unit,index in zip(baseline.units,baseline.state,strict=True)}
        edits = {}
        expected = {}
        for key,value in translations.items():
            if type(key) is not str or key not in by_key or key in expected:
                raise FormatError('target','Only the exact referenced purple display values can be changed')
            index,original = by_key[key]
            if whitespace(value) is None or whitespace(value)!=whitespace(original):
                raise FormatError('control','Preserve native line breaks and avoid renderer markup')
            expected[key] = value
            if value!=original:
                edits[index]=json.dumps(value,ensure_ascii=False).encode('utf-8')
        if not _same(document,baseline):
            raise FormatError('snapshot','The Sona-Nyl purple display snapshot changed during rendering')
        if not edits:
            return baseline.raw
        payload = (frame.payload[:literal.start]+unicode_instruction(spelled(source,ordered,edits).decode('utf-8'))
                   +frame.payload[literal.stop:])
        active = zlib.compress(payload,9)
        native = (_RPC2+struct.pack('<III',1,46,len(frame.inactive))
                  +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)
                  +frame.inactive+active+frame.trailer)
        actual = self.parse(native,config)
        if {unit.key:unit.source for unit in actual.units}!={unit.key:expected.get(unit.key,unit.source) for unit in baseline.units}:
            raise FormatError('verification','The purple values did not survive exact readback')
        return native
