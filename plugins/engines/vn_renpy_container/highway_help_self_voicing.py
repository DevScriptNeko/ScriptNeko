# SPDX-License-Identifier: GPL-3.0-only
"""Edit the qualified Highway help captions and self-voicing messages."""
import ast
from collections.abc import Mapping
from dataclasses import replace
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import MAX_BYTES, _frame
from .compiled_editable import targets
from .compiled_graph import MAX_LITERAL, MAX_PICKLE, parse_graph
from .compiled_ui import attrs, exclusive_attrs, our_life_scalar, structural_owner, symbol, ui_controls
from .highway_marina import display_leaf, program_bytes
from .highway_preferences import _display_kind
from .highway_ui import DIALECT, HighwayAuthoredUI

CID = 'vn_renpy_container:highway-blossoms-help-and-self-voicing'
LABEL = ('renpy.ui', '_label')
TEXT = ('renpy.text.text', 'Text')
HELP = {55: (LABEL, 1, 0), 287: (TEXT, 1, 0), 344: (LABEL, 2, 0), 353: (LABEL, 2, 0),
        359: (TEXT, 2, 1), 366: (LABEL, 2, 0), 556: (TEXT, 4, 2)}
VOICE = {1202: (), 1204: ('[renpy.display.tts.last]',), 1206: (), 1208: ()}
FILES = {'historyhelp.rpy': HELP, 'MelanieKit.rpy': VOICE}


def require(condition):
    if not condition:
        raise FormatError('variant', 'Expected exact Highway help or self-voicing caption')


def formatting(program, *, voice, arity, argument, controls):
    trimmed = program.lstrip()
    require(len(program) <= MAX_LITERAL)
    try:
        parsed = ast.parse(trimmed, mode='exec' if voice else 'eval')
    except (SyntaxError, ValueError, RecursionError) as error:
        raise FormatError('variant', 'Invalid Highway formatted caption expression') from error
    if voice:
        require(len(parsed.body) == 1 and isinstance(parsed.body[0], ast.Assign))
        assignment, = parsed.body
        require(len(assignment.targets) == 1 and isinstance(assignment.targets[0], ast.Name)
                and assignment.targets[0].id == 'message')
        expression = assignment.value
    else:
        expression = parsed.body
    require(isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Mod)
            and isinstance(expression.left, ast.Constant) and type(expression.left.value) is str)
    formatting_text = expression.left.value
    require(formatting_text.count('%s') == formatting_text.count('%') == arity)
    args = expression.right.elts if isinstance(expression.right, ast.Tuple) else (expression.right,)
    require(len(args) == arity)
    leaf = display_leaf(args[argument])
    require(ui_controls(leaf.value, 'display') == (controls, True))
    offsets = [len(program[:len(program) - len(trimmed)].encode('utf8'))]
    for line in trimmed.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line.encode('utf8')))
    return offsets[leaf.lineno-1] + leaf.col_offset, offsets[leaf.end_lineno-1] + leaf.end_col_offset, leaf.value


def self_voicing_owner(graph, node):
    pending, visited, names = [node], set(), set()
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        if symbol(graph, current) == ('renpy.sl2.slast', 'SLScreen'):
            state = attrs(graph, current)
            require(state is not None and 'name' in state)
            names.add(graph.nodes[state['name'][0]].value)
        pending.extend(parent for parent, _ in graph.incoming[current])
    return names == {'_self_voicing'}


def help_source(graph, index):
    leaf = our_life_scalar(graph, index)
    if leaf is None:
        return None
    args_id = graph.nodes[index].children[1]
    _, file, line, language = (graph.nodes[i].value for i in graph.nodes[args_id].children)
    if file != 'game/historyhelp.rpy' or language != 3 or line not in HELP:
        return None
    kind, arity, argument = HELP[line]
    if _display_kind(graph, index, True) != kind:
        return None
    require(graph.incoming[leaf] == [(args_id, 0)] and graph.incoming[args_id] == [(index, 1)])
    return line, graph.nodes[leaf], arity, argument, ()


def voice_source(graph, index):
    if symbol(graph, index) != ('renpy.sl2.slast', 'SLPython'):
        return None
    parent = exclusive_attrs(graph, index)
    if parent is None or 'code' not in parent[1]:
        return None
    dictionary, attributes = parent
    code_id, edge = attributes['code']
    code = graph.nodes[code_id]
    if symbol(graph, code_id) != ('renpy.ast', 'PyCode') or code.state is None:
        return None
    state = graph.nodes[code.state]
    if state.kind != 'tuple' or len(state.children) != 5:
        return None
    version, source, position, mode, language = state.children
    loc = graph.nodes[position]
    if loc.kind != 'tuple' or len(loc.children) != 3:
        return None
    file, line, _ = (graph.nodes[i].value for i in loc.children)
    if file != 'game/MelanieKit.rpy' or line not in VOICE:
        return None
    require(graph.nodes[source].kind == 'unicode' and (graph.nodes[version].value,
            graph.nodes[mode].value, graph.nodes[language].value) == (1, 'exec', 3))
    require(graph.incoming[source] == [(code.state, 1)] and graph.incoming[code.state] == [(code_id, -1)]
            and graph.incoming[code_id] == [(dictionary, edge)] and structural_owner(graph, index)
            and self_voicing_owner(graph, index))
    return line, graph.nodes[source], 1, 0, VOICE[line]


def sources(raw, filename):
    voice = filename == 'MelanieKit.rpy'
    frame = _frame(raw, DIALECT)
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
    reader = voice_source if voice else help_source
    found = {}
    for index in range(len(graph.nodes)):
        candidate = reader(graph, index)
        if candidate is None:
            continue
        line, node, arity, argument, controls = candidate
        require(line not in found)
        found[line] = (node, formatting(node.value, voice=voice, arity=arity, argument=argument, controls=controls))
    require(found.keys() == FILES[filename].keys())
    return frame, {f'ui-access-{line:04d}': found[line] for line in sorted(found)}


class HighwayHelpAndSelfVoicing:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def __init__(self):
        self.authored = HighwayAuthoredUI()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'access_file'}
                or config['variant'] != DIALECT or type(config['access_file']) is not str
                or config['access_file'] not in FILES):
            raise FormatError('config', 'Expected exact Highway help or self-voicing source')

    def project(self, raw, config):
        self.validate_config(config)
        original = self.authored.parse(raw, {'variant': DIALECT})
        frame, rows = sources(raw, config['access_file'])
        units = original.units + tuple(Unit(key, field[2], order=len(original.units) + index)
                                       for index, (key, (_, field)) in enumerate(rows.items()))
        return original, frame, rows, Document(CID, raw, units, None, original.diagnostics)

    def parse(self, raw, config):
        return self.project(raw, config)[-1]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != CID:
            raise FormatError('snapshot', 'Original Highway accessibility document required')
        original, frame, rows, fresh = self.project(document.raw, config)
        if document != fresh:
            raise FormatError('snapshot', 'Highway accessibility projection changed')
        edits = targets(translations, {u.key for u in fresh.units})
        if document != fresh:
            raise FormatError('snapshot', 'Highway accessibility changed during target capture')
        if not edits:
            return document.raw
        old = {key: text for key, text in edits.items() if key not in rows}
        raw = document.raw
        if old:
            raw = self.authored.render(original, old, {'variant': DIALECT})
            frame, rows = sources(raw, config['access_file'])
        changes = []
        for key, (program, field) in rows.items():
            if key not in edits or edits[key] == field[2]:
                continue
            value = program_bytes(program.value, {key: field}, edits)
            if len(value) > MAX_LITERAL:
                raise FormatError('limit', 'Edited caption exceeds the native literal limit')
            changes.append((program.start, program.stop, b'X' + pack('<I', len(value)) + value))
        if changes:
            payload = frame.payload
            for start, stop, replacement in sorted(changes, reverse=True):
                payload = payload[:start] + replacement + payload[stop:]
            if len(payload) > MAX_PICKLE:
                raise FormatError('limit', 'Edited caption graph exceeds the native byte limit')
            active = compress(payload, 9)
            raw = (b'RENPY RPC2' + pack('<III', 1, 46, len(frame.inactive))
                   + pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12)
                   + frame.inactive + active + frame.trailer)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in fresh.units)
        if len(raw) > MAX_BYTES or self.parse(raw, config).units != expected:
            raise FormatError('verification', 'Fresh caption read changed unrelated fields')
        return raw

