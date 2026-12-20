# SPDX-License-Identifier: GPL-3.0-only
"""Editable native assignment literals consumed by the pinned Starnova screens."""

import ast
from dataclasses import dataclass
import json
import struct
import zlib

from scriptneko.sdk import FormatError, Unit

from .compiled import MAX_BYTES, MAX_LITERAL, _controls, _frame
from .compiled_graph import MAX_PICKLE, parse_graph
from .shinrai_ui_scoped import code_field, sole_parent


VARIABLES = frozenset(('date','decision1_text','decision2_text'))
PREFIXES = tuple(name+space+'=' for name in sorted(VARIABLES) for space in ('',' '))


@dataclass(frozen=True, slots=True)
class SceneLabel:
    key: str
    value: str
    start: int
    stop: int
    before: bytes
    after: bytes


def require(condition, code, message):
    if not condition:
        raise FormatError(code,message)


def labels(raw, variant, cancellation):
    frame = _frame(raw,variant)
    graph = parse_graph(frame.payload,cancellation,symbolic_items=True)
    projected = []
    for index,node in enumerate(graph.nodes):
        if node.kind != 'unicode' or not node.value.startswith(PREFIXES):
            continue
        try:
            statements = ast.parse(node.value,mode='exec').body
        except (SyntaxError,ValueError,RecursionError) as error:
            raise FormatError('source_fingerprint','Invalid native Starnova scene label') from error
        require(len(statements) == 1 and isinstance(statements[0],ast.Assign), 'source_fingerprint',
                'Expected exactly one Starnova screen assignment')
        assignment = statements[0]
        require(len(assignment.targets) == 1 and isinstance(assignment.targets[0],ast.Name),
                'source_fingerprint','Unexpected Starnova screen assignment target')
        target = assignment.targets[0].id
        literal = assignment.value
        require(target in VARIABLES and isinstance(literal,ast.Constant) and type(literal.value) is str
                and literal.lineno == literal.end_lineno == 1, 'source_fingerprint',
                'Expected a single literal Starnova screen label')
        state = sole_parent(graph,index,1)
        code = sole_parent(graph,state,-1)
        require(len(graph.incoming[code]) == 1, 'source_fingerprint','Unexpected shared Starnova label assignment')
        dictionary,_ = graph.incoming[code][0]
        construction = sole_parent(graph,dictionary,1)
        owner = sole_parent(graph,construction,-1)
        require(code_field(graph,index,owner,('renpy.ast','Python'),'exec') == code
                and frame.payload[node.start:node.start+1] == b'X', 'source_fingerprint',
                'Unexpected Starnova scene display owner')
        program = node.value.encode('utf-8')
        projected.append(SceneLabel(f'starnova-{target}-{index:06d}',literal.value,node.start,node.stop,
                                    program[:literal.col_offset],program[literal.end_col_offset:]))
    return frame, projected


def added_units(raw, variant, cancellation, order):
    _, found = labels(raw,variant,cancellation)
    return tuple(Unit(row.key,row.value,order=order+offset) for offset,row in enumerate(found))


def rewrite_labels(raw, targets, variant, cancellation):
    if not targets:
        return raw
    frame, available = labels(raw,variant,cancellation)
    require(targets.keys() <= {row.key for row in available},'unknown_key','Starnova scene label is not exposed')
    pieces, offset = [],0
    for row in available:
        cancellation.check()
        if row.key not in targets or targets[row.key] == row.value:
            continue
        text = targets[row.key]
        original = _controls(row.value,english_percent=True,python_percent=True)
        edited = _controls(text,english_percent=True,python_percent=True)
        require(original and original[1] and original == edited,'control','Starnova scene display controls changed')
        literal = ('u'+json.dumps(text,ensure_ascii=True)).encode('ascii')
        program = row.before+literal+row.after
        require(len(program) <= MAX_LITERAL and offset <= row.start, 'limit', 'Starnova scene display limit exceeded')
        pieces.extend((frame.payload[offset:row.start],b'X'+struct.pack('<I',len(program))+program))
        offset = row.stop
    if not pieces:
        return raw
    pieces.append(frame.payload[offset:])
    payload = b''.join(pieces)
    require(len(payload) <= MAX_PICKLE,'limit','Starnova native scene exceeds the graph byte bound')
    active = zlib.compress(payload,9)
    output = (b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
              +struct.pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)
              +frame.inactive+active+frame.trailer)
    require(len(output)<=MAX_BYTES,'limit','Starnova native scene output exceeds its bound')
    _, fresh = labels(output,variant,cancellation)
    require([(row.key,row.value) for row in fresh] == [(row.key,targets.get(row.key,row.value)) for row in available],
            'verification','Starnova native scene labels did not reopen exactly')
    return output
