# SPDX-License-Identifier: GPL-3.0-only
"""Edit the exact tips screen labels and window caption without touching behavior."""

import ast
from dataclasses import dataclass
from hashlib import sha256
import json
from string import Formatter
from struct import pack
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit
from .compiled import _frame, _metadata
from .compiled_editable import targets
from .compiled_graph import parse_graph


FORMAT = 'vn_renpy_container:sekimeiya-residual-tips-window-ui'
DIALECT = 'rpyc-7.4.4.1439-unlocked-literals-v1'
ADMISSIONS = {
    'tips-overview': (
        2298, '2147db2c2e03a63451aad2d718fb7a5ee5356ee8794c9825df039b229d694805',
        '906264976c0f1e586e2899fe2717c7b0', 'c383ac5f7861b8645c5989987ba97ada3070eb891ce5bde7eeca058705cdc816',
        ((1610, 'tips-title', '_("_MARKER_")'),
         (1826, 'tips-progress', '"_MARKER_".format(seen-examples, total-examples)'),
         (2258, 'tips-locked', '"_MARKER_"'))),
    'window-title': (
        1741, 'fb15bdebd8f6eca272aa65177d38e371cafb1cbea2a54598784c13a6cc34283d',
        '644362314f4688851d057ab287b7a857', '3751a60777d60aefcaf87d9ace8f5df322987742f9cebdbe1e10585a3750d726',
        ((401, 'window-title', '_("_MARKER_")'),)),
}


@dataclass(frozen=True)
class Span:
    key: str
    start: int
    end: int
    program: str
    literal_start: int
    literal_end: int
    value: str


def require(condition, code, message):
    if not condition:
        raise FormatError(code, message)


def check_display(key, value):
    require(type(value) is str and 0 < len(value) <= 200
            and not any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF or char in '[]' for char in value),
            'control', 'Use one plain display label of at most 200 characters')
    try:
        fields = [(name,spec,conversion) for _,name,spec,conversion in Formatter().parse(value) if name is not None]
    except ValueError as error:
        raise FormatError('control', 'The known display placeholders must remain intact') from error
    required = [('', '', None)]*2 if key == 'tips-progress' else []
    require(fields == required, 'control', 'Keep the two ordered progress placeholders or a plain label')


def span_for(node, key, shape):
    require(node.kind == 'unicode' and len(node.value) <= 1500, 'metadata', 'Unexpected display expression')
    program = node.value.encode('utf-8')
    try:
        target = ast.parse(node.value,mode='eval')
        comparison = ast.parse(shape,mode='eval')
    except SyntaxError as error:
        raise FormatError('metadata', 'Invalid authored display expression') from error
    strings = [item for item in ast.walk(target) if isinstance(item, ast.Constant) and type(item.value) is str]
    reference, = (item for item in ast.walk(comparison) if isinstance(item, ast.Constant)
                  and item.value == '_MARKER_')
    require(len(strings) == 1 and strings[0].lineno == strings[0].end_lineno == 1,
            'metadata', 'The display expression no longer has the exact literal position')
    literal, = strings
    value = literal.value
    literal.value = reference.value
    # The original may use a plain literal while translated Python 2 Unicode uses u''.
    literal.kind = reference.kind
    require(ast.dump(target) == ast.dump(comparison), 'metadata', 'Unrelated display expression controls changed')
    first, last = literal.col_offset, literal.end_col_offset
    require(ast.literal_eval(program[first:last].decode('utf-8')) == value,
            'metadata', 'The editable Python source literal span is not exact')
    check_display(key, value)
    return Span(key,node.start,node.stop,node.value,first,last,value)


class SekimeiyaResidualUi:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def validate_config(self, config):
        require(set(config) == {'document'} and config['document'] in ADMISSIONS,
                'config', 'Select the exact tips overview or window title source')

    def inspect(self, raw, config):
        self.validate_config(config)
        require(type(raw) is bytes and 0 < len(raw) <= 512*1024, 'limit', 'Expected bounded UI RPYC')
        count, inactive, trailer, rest, records = ADMISSIONS[config['document']]
        frame = _frame(raw, DIALECT)
        require(sha256(frame.inactive).hexdigest() == inactive and frame.trailer.hex() == trailer,
                'metadata', 'Original UI RPYC metadata differs')
        graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True, ascii_int=True)
        _metadata(graph)
        require(len(graph.nodes) == count, 'metadata', 'Original UI graph shape differs')
        spans, untouched, end = [], sha256(), 0
        for index,key,shape in records:
            node = graph.nodes[index]
            span = span_for(node,key,shape)
            encoded = span.program.encode('utf-8')
            require(frame.payload[span.start:span.end] == b'X'+pack('<I',len(encoded))+encoded,
                    'metadata', 'The native editable field representation changed')
            untouched.update(frame.payload[end:span.start])
            spans.append(span)
            end = span.end
        untouched.update(frame.payload[end:])
        require(untouched.hexdigest() == rest, 'metadata', 'Unrelated authored UI bytes changed')
        return frame, tuple(spans)

    def parse(self, raw, config):
        _, spans = self.inspect(raw, config)
        units = tuple(Unit(key=span.key,source=span.value,order=order) for order,span in enumerate(spans))
        return Document(FORMAT,raw,units,spans)

    def render(self, document, translations, config):
        frame, spans = self.inspect(document.raw, config)
        baseline = self.parse(document.raw, config)
        require(document == baseline, 'snapshot', 'The exact authored UI snapshot changed')
        changes = targets(translations, {unit.key for unit in document.units})
        if not any(changes.get(span.key,span.value) != span.value for span in spans):
            return document.raw
        program, previous = bytearray(), 0
        for span in spans:
            base = span.program.encode('utf-8')
            value = changes.get(span.key,span.value)
            program.extend(frame.payload[previous:span.start])
            if value == span.value:
                program.extend(frame.payload[span.start:span.end])
            else:
                check_display(span.key, value)
                literal = ('u' + json.dumps(value,ensure_ascii=True)).encode('ascii')
                target = base[:span.literal_start] + literal + base[span.literal_end:]
                program.extend(b'X'+pack('<I',len(target))+target)
            previous = span.end
        program.extend(frame.payload[previous:])
        active = zlib.compress(program,9)
        native = (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))
                  +pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        fresh = self.parse(native,config)
        require({unit.key:unit.source for unit in fresh.units}
                == {span.key:changes.get(span.key,span.value) for span in spans},
                'verification','Fresh authored UI fields differ from the requested changes')
        return native

    def validate_native_replacement(self, candidate, canonical, config):
        self.validate_config(config)
        require(type(candidate) is bytes and type(canonical) is bytes and candidate == canonical,
                'document_integrity', 'Only the canonical exact UI rewrite is accepted')
