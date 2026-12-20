# SPDX-License-Identifier: GPL-3.0-only
"""Edit exact Highway Blossoms countdown captions while retaining native timing."""
import ast
from collections.abc import Mapping
from dataclasses import replace
import re
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .character_names import CharacterNamedRpyc
from .compiled import MAX_BYTES, _frame
from .compiled_editable import targets
from .compiled_graph import MAX_LITERAL, MAX_PICKLE, parse_graph
from .compiled_ui import exclusive_attrs, structural_owner, symbol, ui_controls
from .highway_marina import display_leaf, program_bytes
from .highway_ui import DIALECT

CID = 'vn_renpy_container:highway-blossoms-timer-captions'
CALL = 'showRealtimeCountdownWithMessageForTimeInSeconds'


def require(condition):
    if not condition:
        raise FormatError('variant', 'Expected exact Highway Blossoms countdown caption schema')


def caption(program):
    trimmed = program.lstrip()
    try:
        statement, = ast.parse(trimmed, mode='exec').body
    except (SyntaxError, ValueError, RecursionError) as error:
        raise FormatError('variant', 'Invalid Highway countdown caption program') from error
    require(isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call))
    call = statement.value
    require(isinstance(call.func, ast.Name) and call.func.id == CALL and len(call.args) == 2 and not call.keywords)
    marked, seconds = call.args
    require(isinstance(seconds, ast.Constant) and type(seconds.value) is int and seconds.value > 0)
    leaf = display_leaf(marked)
    require(ui_controls(leaf.value, 'display') == ((), True))
    offsets = [len(program[:len(program) - len(trimmed)].encode('utf8'))]
    for line in trimmed.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line.encode('utf8')))
    return (offsets[leaf.lineno-1] + leaf.col_offset, offsets[leaf.end_lineno-1] + leaf.end_col_offset,
            leaf.value), seconds.value


def sources(raw, filename, count):
    frame = _frame(raw, DIALECT)
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
    candidates = {}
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
        if program.kind != 'unicode' or not program.value.lstrip().startswith(CALL + '('):
            continue
        require((graph.nodes[version].value, graph.nodes[mode].value, graph.nodes[python].value) == (1, 'exec', 3))
        require(location.kind == 'tuple' and len(location.children) == 3)
        file, line, _ = (graph.nodes[i].value for i in location.children)
        require(file == 'game/' + filename and type(line) is int and 1 <= line <= 250_000)
        require(graph.incoming[program_id] == [(code.state, 1)] and graph.incoming[code.state] == [(code_id, -1)]
                and graph.incoming[code_id] == [(dictionary, edge)] and structural_owner(graph, node_id))
        key = f'ui-timer-{line:06d}'
        require(key not in candidates and len(program.value) <= MAX_LITERAL)
        field, seconds = caption(program.value)
        candidates[key] = (program, field, seconds)
    require(len(candidates) == count)
    return frame, candidates


class HighwayTimerCaptions:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def __init__(self):
        self.story = CharacterNamedRpyc()

    def settings(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'names', 'definitions', 'timer_file', 'timer_count'}
                or config['variant'] != DIALECT or type(config['timer_file']) is not str
                or re.fullmatch(r'script/hwb_s[0-9]{2}[a-z]?[.]rpy', config['timer_file']) is None
                or type(config['timer_count']) is not int or not 1 <= config['timer_count'] <= 8):
            raise FormatError('config', 'Expected the exact Highway timer script and caption count')
        native = {key: config[key] for key in ('variant', 'names', 'definitions')}
        self.story.validate_config(native)
        return native, config['timer_file'], config['timer_count']

    def validate_config(self, config):
        self.settings(config)

    def project(self, raw, config):
        native, filename, count = self.settings(config)
        story = self.story.parse(raw, native)
        frame, rows = sources(raw, filename, count)
        units = story.units + tuple(Unit(key, field[2], order=len(story.units) + index)
                                    for index, (key, (_, field, _)) in enumerate(rows.items()))
        return story, native, filename, count, frame, rows, Document(CID, raw, units, None, story.diagnostics)

    def parse(self, raw, config):
        return self.project(raw, config)[-1]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != CID:
            raise FormatError('snapshot', 'Original Highway timer document required')
        story, native, filename, count, frame, rows, fresh = self.project(document.raw, config)
        if document != fresh:
            raise FormatError('snapshot', 'Highway countdown projection changed')
        edits = targets(translations, {unit.key for unit in fresh.units})
        if document != fresh:
            raise FormatError('snapshot', 'Highway countdown changed during target capture')
        if not edits:
            return document.raw
        story_edits = {key: text for key, text in edits.items() if key not in rows}
        raw = document.raw
        if story_edits:
            raw = self.story.render(story, story_edits, native)
            frame, rows = sources(raw, filename, count)

        changes = []
        for key, (program, field, _) in rows.items():
            if key not in edits or edits[key] == field[2]:
                continue
            value = program_bytes(program.value, {key: field}, edits)
            if len(value) > MAX_LITERAL:
                raise FormatError('limit', 'Edited countdown caption exceeds the native literal limit')
            changes.append((program.start, program.stop, b'X' + pack('<I', len(value)) + value))
        if changes:
            payload = frame.payload
            for start, stop, replacement in sorted(changes, reverse=True):
                payload = payload[:start] + replacement + payload[stop:]
            if len(payload) > MAX_PICKLE:
                raise FormatError('limit', 'Edited countdown graph exceeds the native byte limit')
            active = compress(payload, 9)
            raw = (b'RENPY RPC2' + pack('<III', 1, 46, len(frame.inactive))
                   + pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12)
                   + frame.inactive + active + frame.trailer)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in fresh.units)
        if len(raw) > MAX_BYTES or self.parse(raw, config).units != expected:
            raise FormatError('verification', 'Fresh countdown read changed unrelated fields')
        return raw

