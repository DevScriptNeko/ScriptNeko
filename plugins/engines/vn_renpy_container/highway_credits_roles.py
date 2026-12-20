# SPDX-License-Identifier: GPL-3.0-only
"""Edit exact Highway Blossoms credits role labels while preserving contributor names."""
import ast
from collections.abc import Mapping
from dataclasses import replace
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import MAX_BYTES, _frame
from .compiled_editable import targets
from .compiled_graph import MAX_LITERAL, MAX_PICKLE, parse_graph
from .compiled_ui import exclusive_attrs, structural_owner, symbol
from .highway_marina import display_leaf, program_bytes
from .highway_ui import DIALECT


CID = 'vn_renpy_container:highway-blossoms-credit-roles'
TABLES = (('hb_devlist', 20), ('ne_devlist', 12), ('va_devlist', 20))


def require(condition):
    if not condition:
        raise FormatError('variant', 'Expected exact Highway Blossoms credits role data')


def credit_role(statement, table):
    require(isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call))
    append = statement.value
    require(isinstance(append.func, ast.Attribute) and isinstance(append.func.value, ast.Name)
            and append.func.value.id == table and append.func.attr == 'append'
            and len(append.args) == 1 and not append.keywords)
    row, = append.args
    require(isinstance(row, ast.Call) and isinstance(row.func, ast.Name) and row.func.id == 'Developer'
            and len(row.args) == 2 and not row.keywords)
    role, name = row.args
    require(isinstance(name, ast.Constant) and type(name.value) is str)
    return display_leaf(role)


def fields(program):
    trimmed = program.lstrip()
    require(len(program) <= MAX_LITERAL)
    try:
        body = ast.parse(trimmed, mode='exec').body
    except (SyntaxError, ValueError, RecursionError) as error:
        raise FormatError('variant', 'Invalid Highway credits role graph') from error
    offsets = [len(program[:len(program) - len(trimmed)].encode('utf8'))]
    for line in trimmed.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line.encode('utf8')))
    collected = {}
    for table, rows in TABLES:
        indices = [i for i, row in enumerate(body) if isinstance(row, ast.Assign) and len(row.targets) == 1
                   and isinstance(row.targets[0], ast.Name) and row.targets[0].id == table]
        require(len(indices) == 1)
        start = indices[0]
        original = body[start].value
        require(isinstance(original, ast.List) and not original.elts and start + rows < len(body))
        for i in range(1, rows + 1):
            leaf = credit_role(body[start + i], table)
            key = f'ui-credit-{table[:2]}-{i:02d}'
            collected[key] = (offsets[leaf.lineno - 1] + leaf.col_offset,
                              offsets[leaf.end_lineno - 1] + leaf.end_col_offset, leaf.value)
    return collected


def source_program(raw):
    frame = _frame(raw, DIALECT)
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
    sources = []
    for node_id, node in enumerate(graph.nodes):
        if symbol(graph, node_id) != ('renpy.ast', 'Python'):
            continue
        owner = exclusive_attrs(graph, node_id)
        if owner is None or 'code' not in owner[1]:
            continue
        dictionary, attrs = owner
        code_id, edge = attrs['code']
        code = graph.nodes[code_id]
        if symbol(graph, code_id) != ('renpy.ast', 'PyCode') or code.state is None:
            continue
        state = graph.nodes[code.state]
        if state.kind != 'tuple' or len(state.children) != 5:
            continue
        version, program_id, location_id, mode, python = state.children
        program, location = graph.nodes[program_id], graph.nodes[location_id]
        if program.kind != 'unicode' or 'hb_devlist = []' not in program.value:
            continue
        require((graph.nodes[version].value, graph.nodes[mode].value, graph.nodes[python].value) == (1, 'exec', 3))
        require(location.kind == 'tuple' and len(location.children) == 3
                and [graph.nodes[i].value for i in location.children[:2]] == ['game/extra_setup.rpy', 1])
        require(graph.incoming[program_id] == [(code.state, 1)] and graph.incoming[code.state] == [(code_id, -1)]
                and graph.incoming[code_id] == [(dictionary, edge)] and structural_owner(graph, node_id))
        sources.append(program)
    require(len(sources) == 1)
    return frame, sources[0]


class HighwayCreditsRoles:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': DIALECT}:
            raise FormatError('config', 'Expected exact Highway Blossoms credits role source')

    def project(self, raw, config):
        self.validate_config(config)
        frame, source = source_program(raw)
        leaves = fields(source.value)
        units = tuple(Unit(key, value, order=i) for i, (key, (_, _, value)) in enumerate(leaves.items()))
        return frame, source, leaves, Document(CID, raw, units, None)

    def parse(self, raw, config):
        return self.project(raw, config)[3]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != CID:
            raise FormatError('snapshot', 'Original Highway credits role document required')
        frame, source, leaves, fresh = self.project(document.raw, config)
        if document != fresh:
            raise FormatError('snapshot', 'Highway credits role projection changed')
        edits = targets(translations, leaves.keys())
        if document != fresh:
            raise FormatError('snapshot', 'Highway credits roles changed during target capture')
        program = program_bytes(source.value, leaves, edits)
        if program == source.value.encode('utf8'):
            return document.raw
        if len(program) > MAX_LITERAL:
            raise FormatError('limit', 'Edited credits role program exceeds the native literal limit')
        payload = frame.payload[:source.start] + b'X' + pack('<I', len(program)) + program + frame.payload[source.stop:]
        if len(payload) > MAX_PICKLE:
            raise FormatError('limit', 'Edited credits role graph exceeds the native byte limit')
        active = compress(payload, 9)
        raw = (b'RENPY RPC2' + pack('<III', 1, 46, len(frame.inactive))
               + pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12)
               + frame.inactive + active + frame.trailer)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in fresh.units)
        if len(raw) > MAX_BYTES or self.parse(raw, config).units != expected:
            raise FormatError('verification', 'Fresh credits role read changed unrelated fields')
        return raw

