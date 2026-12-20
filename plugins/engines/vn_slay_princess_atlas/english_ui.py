# SPDX-License-Identifier: GPL-3.0-only
"""Exact direct SL2 text and literal-based styled captions for one Slay member."""

import ast
from hashlib import sha256
import json

from plugins.vn_renpy_container.compiled import _metadata
from plugins.vn_renpy_container.compiled_graph import parse_graph
from plugins.vn_renpy_container.compiled_ui import (
    CompiledDisplayText, DISPLAYS, Span, exclusive_attrs, our_life_scalar, structural_owner, symbol, ui_controls,
)
from scriptneko.sdk import FormatError


VARIANT = 'rpyc-8.0.3.22090809-py3-unlocked-literals-v1'
CONFIG = {'variant': VARIANT, 'projection':'ui-only'}
GRAPH_SHA256 = '801cf1abeb61228cbe8254a341f1e4f6519b389b4fe556ed441d703fa187a273'
FIELDS_SHA256 = '58e09442cf26f7242e2d98f331ece02832f56458fd88a7105ae3943b21f46059'


def captions(graph):
    for index in range(len(graph.nodes)):
        if symbol(graph, index) != ('renpy.sl2.slast', 'SLDisplayable'):
            continue
        fields = exclusive_attrs(graph, index)
        if fields is None:
            continue
        dictionary, attributes = fields
        if not {'displayable', 'positional'} <= attributes.keys():
            continue
        display = graph.nodes[attributes['displayable'][0]]
        pos_id, pos_edge = attributes['positional']
        pos = graph.nodes[pos_id]
        if (display.kind != 'global' or display.value not in DISPLAYS or pos.kind != 'list'
                or len(pos.children) != 1 or graph.incoming[pos_id] != [(dictionary, pos_edge)]):
            continue
        owner, = pos.children
        leaf = our_life_scalar(graph, owner)
        if leaf is None or graph.incoming[owner] != [(pos_id, 0)]:
            continue
        args = graph.nodes[owner].children[1]
        if graph.incoming[leaf] != [(args, 0)] or graph.incoming[args] != [(owner, 1)]:
            continue
        node = graph.nodes[leaf]
        if len(node.value) > 4096 or '\n' in node.value:
            continue
        try:
            expr = ast.parse(node.value, mode='eval').body
        except SyntaxError:
            continue
        if not (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add)
                and isinstance(expr.left, ast.Constant) and type(expr.left.value) is str
                and isinstance(expr.right, ast.Constant) and type(expr.right.value) is str):
            continue
        controls = ui_controls(expr.left.value, 'display')
        suffix = ui_controls(expr.right.value, 'display')
        if controls is None or not controls[1] or suffix is None or suffix[1] or not structural_owner(graph, index):
            continue
        program = node.value.encode('utf8')
        start = len(program[:expr.left.col_offset].decode('utf8'))
        stop = len(program[:expr.left.end_col_offset].decode('utf8'))
        yield Span(f'ui-style-caption-{leaf:06d}', leaf, node.start, node.stop, start, stop,
                   expr.left.value, node.value, controls[0], 'display')



class SlayEnglishUi(CompiledDisplayText):
    format_id = 'vn_slay_princess_atlas:english-direct-styled-ui'

    def validate_config(self, config):
        if config != CONFIG:
            raise FormatError('config', 'Select the exact English Slay UI projection')

    def spans(self, raw, variant, **options):
        frame, candidates, strings, menus = super().spans(raw, variant, expression_scalar=our_life_scalar, **options)
        direct = tuple(span for span in candidates if span.role == 'display' and
                       isinstance(ast.parse(span.program, mode='eval').body, ast.Constant))
        graph = parse_graph(frame.payload, self.cancellation, symbolic_items=True)
        _metadata(graph)
        added = tuple(captions(graph))
        if (len(direct) != 461 or len(added) != 24 or menus
                or any(span.begin or span.end != len(span.program) or span.mirror for span in direct)
                or {span.node for span in added} & {span.node for span in direct}):
            raise FormatError('variant', 'The exact Slay English UI field layout differs')
        spans = direct + added
        remaining = bytearray()
        last = 0
        for span in sorted(spans, key=lambda value: value.start):
            if not last <= span.start < span.stop <= len(frame.payload):
                raise FormatError('variant', 'Slay English UI leaf extents overlap')
            remaining.extend(frame.payload[last:span.start])
            remaining.append(0)
            last = span.stop
        remaining.extend(frame.payload[last:])
        state = sha256()
        for part in (frame.inactive, frame.trailer, remaining):
            state.update(len(part).to_bytes(8, 'little'))
            state.update(part)
        fields = [[s.key,s.program[:s.begin],s.program[s.end:],s.controls] for s in spans]
        pinned = sha256(json.dumps(fields,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if state.hexdigest() != GRAPH_SHA256 or pinned != FIELDS_SHA256:
            raise FormatError('source_fingerprint', 'Slay English UI structure or display controls differ')
        return frame, spans, strings, menus
