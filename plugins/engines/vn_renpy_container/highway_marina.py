# SPDX-License-Identifier: GPL-3.0-only
"""Expose the exact Highway Blossoms gallery literals without running game code."""
import ast
from dataclasses import replace
from json import dumps
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import MAX_BYTES, _frame
from .compiled_editable import targets
from .compiled_graph import MAX_LITERAL, MAX_PICKLE, parse_graph
from .compiled_ui import exclusive_attrs, structural_owner, symbol, ui_controls
from .highway_ui import DIALECT, HighwayAuthoredUI


CID = 'vn_renpy_container:highway-blossoms-marina-gallery'


def require(condition):
    if not condition:
        raise FormatError('variant', 'Expected exact Highway Blossoms Marina gallery schema')


def display_leaf(call):
    require(isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == '__'
            and len(call.args) == 1 and not call.keywords)
    leaf, = call.args
    return visible_literal(leaf)


def visible_literal(leaf):
    require(isinstance(leaf, ast.Constant) and type(leaf.value) is str)
    check = ui_controls(leaf.value, 'display')
    require(check is not None and check[1])
    return leaf


def title_leaf(statement, dlc, known_thoughts):
    require(isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call))
    append = statement.value
    require(ast.unparse(append.func) == 'marina_items.append' and len(append.args) == 1 and not append.keywords)
    row, = append.args
    require(isinstance(row, ast.Call) and isinstance(row.func, ast.Name) and row.func.id == 'MarinaItem'
            and len(row.args) == 4)
    if dlc:
        require(len(row.keywords) == 1 and row.keywords[0].arg == 'dlc_item'
                and isinstance(row.keywords[0].value, ast.Constant) and row.keywords[0].value.value is True)
    else:
        require(not row.keywords)
    images, thumbnail, thoughts, title = row.args
    require(isinstance(images, ast.List) and isinstance(thoughts, ast.List)
            and len(images.elts) == len(thoughts.elts) > 0)
    require(all(isinstance(leaf, ast.Constant) and type(leaf.value) is str for leaf in (*images.elts, thumbnail)))
    require(all(isinstance(leaf, ast.Name) and leaf.id in known_thoughts for leaf in thoughts.elts))
    return display_leaf(title)


def gallery_fields(program):
    trimmed = program.lstrip()
    if len(program) > MAX_LITERAL:
        raise FormatError('limit', 'Highway gallery source exceeds the native literal limit')
    try:
        tree = ast.parse(trimmed, mode='exec')
    except (SyntaxError, ValueError, RecursionError) as error:
        raise FormatError('variant', 'Invalid Highway gallery program structure') from error

    thoughts, names = [], set()
    for statement in tree.body[:38]:
        require(isinstance(statement, ast.Assign) and len(statement.targets) == 1)
        name, = statement.targets
        require(isinstance(name, ast.Name) and name.id.endswith('_thoughts') and name.id not in names)
        names.add(name.id)
        thoughts.append(display_leaf(statement.value))
    require(len(names) == 38)
    # The Delaware body reaches the same text widget as the marked entries.
    unmarked = tree.body[38]
    require(isinstance(unmarked, ast.Assign) and len(unmarked.targets) == 1
            and isinstance(unmarked.targets[0], ast.Name) and unmarked.targets[0].id == 'delaware_thoughts')
    thoughts.append(visible_literal(unmarked.value))
    names.add(unmarked.targets[0].id)
    collection = next((i for i, row in enumerate(tree.body)
                       if isinstance(row, ast.Assign) and len(row.targets) == 1
                       and isinstance(row.targets[0], ast.Name) and row.targets[0].id == 'marina_items'), None)
    require(collection is not None and isinstance(tree.body[collection].value, ast.List)
            and not tree.body[collection].value.elts and len(tree.body) == collection + 25)

    *stock, branch = tree.body[collection + 1:]
    require(isinstance(branch, ast.If) and not branch.orelse and len(branch.body) == 9
            and ast.unparse(branch.test) == "renpy.has_label('nextexit_start')")
    titles = [title_leaf(row, False, names) for row in stock] + [title_leaf(row, True, names) for row in branch.body]
    require(len({leaf.value for leaf in titles}) == 32)

    # Python AST offsets are UTF-8 bytes. Preserve the original prefix and all other program bytes.
    offsets = [len(program[:len(program) - len(trimmed)].encode('utf8'))]
    for line in trimmed.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line.encode('utf8')))
    return {
        f'ui-marina-{family}-{i:02d}': (offsets[leaf.lineno - 1] + leaf.col_offset,
                                       offsets[leaf.end_lineno - 1] + leaf.end_col_offset, leaf.value)
        for family, fields in (('thought', thoughts), ('title', titles)) for i, leaf in enumerate(fields, 1)
    }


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
        dictionary, fields = owner
        code_id, edge = fields['code']
        code = graph.nodes[code_id]
        if symbol(graph, code_id) != ('renpy.ast', 'PyCode') or code.state is None:
            continue
        state = graph.nodes[code.state]
        if state.kind != 'tuple' or len(state.children) != 5:
            continue
        version, program_id, location_id, mode, python = state.children
        program, location = graph.nodes[program_id], graph.nodes[location_id]
        if program.kind != 'unicode' or 'marina_items = []' not in program.value:
            continue
        require((graph.nodes[version].value, graph.nodes[mode].value, graph.nodes[python].value) == (1, 'exec', 3))
        require(location.kind == 'tuple' and len(location.children) >= 2
                and graph.nodes[location.children[0]].value == 'game/marinasthoughts.rpy')
        require(graph.incoming[program_id] == [(code.state, 1)] and graph.incoming[code.state] == [(code_id, -1)]
                and graph.incoming[code_id] == [(dictionary, edge)] and structural_owner(graph, node_id))
        sources.append(program)
    require(len(sources) == 1)
    return frame, sources[0]


def program_bytes(program, fields, edits):
    value = program.encode('utf8')
    for key, (start, stop, source) in sorted(fields.items(), key=lambda row: row[1][0], reverse=True):
        target = edits.get(key, source)
        if target == source:
            continue
        previous, following = ui_controls(source, 'display'), ui_controls(target, 'display')
        if following is None or not following[1] or previous[0] != following[0]:
            raise FormatError('control', 'Gallery targets must preserve native controls and visible text', key)
        try:
            encoded = dumps(target, ensure_ascii=False).encode('utf8')
        except UnicodeError as error:
            raise FormatError('text', 'Gallery targets require Unicode scalar values', key) from error
        value = value[:start] + encoded + value[stop:]
    return value


class HighwayMarinaGallery:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def __init__(self):
        self.authored = HighwayAuthoredUI()

    def validate_config(self, config):
        self.authored.validate_config(config)
        if set(config) != {'variant'}:
            raise FormatError('config', 'Expected exact Highway Marina gallery source')

    def project(self, raw, config):
        self.validate_config(config)
        original = self.authored.parse(raw, config)
        frame, source = source_program(raw)
        fields = gallery_fields(source.value)
        units = original.units + tuple(Unit(key, value, order=len(original.units) + i)
                                       for i, (key, (_, _, value)) in enumerate(fields.items()))
        return original, frame, source, fields, Document(CID, raw, units, None, original.diagnostics)

    def parse(self, raw, config):
        return self.project(raw, config)[4]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != CID:
            raise FormatError('snapshot', 'Original Highway Marina gallery document required')
        original, frame, source, fields, fresh = self.project(document.raw, config)
        if document != fresh:
            raise FormatError('snapshot', 'Highway Marina gallery projection changed')
        edits = targets(translations, {unit.key for unit in fresh.units})
        if document != fresh:
            raise FormatError('snapshot', 'Highway Marina gallery changed during target capture')
        if not edits:
            return document.raw

        titles = [edits.get(key, field[2]) for key, field in fields.items() if key.startswith('ui-marina-title-')]
        if '' in titles or len(set(titles)) != len(titles):
            raise FormatError('selection', 'Gallery titles must be distinct and cannot equal the default selection')
        old = {key: value for key, value in edits.items() if key not in fields}
        raw = document.raw
        if old:
            raw = self.authored.render(original, old, config)
            frame, source = source_program(raw)
            fields = gallery_fields(source.value)

        value = program_bytes(source.value, fields, edits)
        if value != source.value.encode('utf8'):
            if len(value) > MAX_LITERAL:
                raise FormatError('limit', 'Edited gallery program exceeds the native literal limit')
            payload = frame.payload[:source.start] + b'X' + pack('<I', len(value)) + value + frame.payload[source.stop:]
            if len(payload) > MAX_PICKLE:
                raise FormatError('limit', 'Edited gallery graph exceeds the native byte limit')
            active = compress(payload, 9)
            raw = (b'RENPY RPC2' + pack('<III', 1, 46, len(frame.inactive))
                   + pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12)
                   + frame.inactive + active + frame.trailer)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in fresh.units)
        if len(raw) > MAX_BYTES or self.parse(raw, config).units != expected:
            raise FormatError('verification', 'Fresh gallery read changed unrelated fields')
        return raw

