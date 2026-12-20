# SPDX-License-Identifier: GPL-3.0-only
"""Project the exact Arcade Spirits named-image text without executing the expression."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from struct import pack
import ast
import json
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .character_names import CharacterNamedRpyc
from .compiled import MAX_BYTES, _frame, _same, _text_name
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import exclusive_attrs, scalar, structural_owner, symbol, ui_controls


FORMAT = 'vn_renpy_container:arcade-named-image-text'
VARIANT = 'rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4'
KEY = 'arcade-named-image-text-3807'
SIGNATURE = 'd9dfa3d77dc01a845741651577680287dbee70213885ac30611650d15985aa6c'
OWNER = 3807
MAX_UI_CHAR = 4096


def require(condition, message):
    if not condition:
        raise FormatError('layout', message)


def source_literal(program):
    tree = ast.parse(program, mode='eval')
    call = tree.body
    require(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            and call.func.id == 'Text' and len(call.args) == 1, 'Expected the original Arcade Text call')
    item = call.args[0]
    require(isinstance(item, ast.Constant) and type(item.value) is str,
            'Expected a direct Arcade Text literal')
    lines = program.splitlines(keepends=True)
    require(len(lines) == 1 and item.lineno == item.end_lineno == 1, 'Expected a single display expression')
    encoded = program.encode('utf8')
    start = len(encoded[:item.col_offset].decode('utf8'))
    end = len(encoded[:item.end_col_offset].decode('utf8'))
    text = item.value
    item.value = 'owned placeholder'
    item.kind = None
    require(sha256(ast.dump(tree).encode()).hexdigest() == SIGNATURE, 'Arcade Text program differs from qualification')
    return text, start, end


def locate(raw, cancel):
    frame = _frame(raw, VARIANT)
    graph = parse_graph(frame.payload, cancel, symbolic_items=True)
    require(OWNER < len(graph.nodes) and symbol(graph, OWNER) == ('renpy.ast', 'Image'),
            'Arcade image definition owner differs')
    dictionary, attrs = exclusive_attrs(graph, OWNER)
    require(structural_owner(graph, OWNER) and graph.nodes[attrs['atl'][0]].kind == 'none',
            'Arcade image definition has an independent native owner')
    code, code_slot = attrs['code']
    state_id = graph.nodes[code].state
    require(symbol(graph, code) == ('renpy.ast', 'PyCode') and graph.incoming[code] == [(dictionary, code_slot)]
            and state_id is not None and graph.incoming[state_id] == [(code, -1)],
            'Arcade image code owner differs')
    state = graph.nodes[state_id]
    require(state.kind == 'tuple' and len(state.children) == 4, 'Arcade image code state differs')
    release, expression, position, mode = state.children
    location = graph.nodes[position]
    require(graph.nodes[release].value == 1 and _text_name(graph.nodes[mode]) == 'eval'
            and location.kind == 'tuple' and len(location.children) == 4 and location.children[2] == expression
            and graph.incoming[position] == [(state_id, 2)]
            and set(graph.incoming[expression]) == {(state_id, 1), (position, 2)},
            'Arcade image expression has a foreign owner')
    leaf = scalar(graph, expression)
    require(leaf is not None and symbol(graph, expression) == ('renpy.ast', 'PyExpr'),
            'Arcade image expression is not direct')
    args = graph.nodes[expression].children[1]
    require(graph.incoming[leaf] == [(args, 0)] and graph.incoming[args] == [(expression, 1)],
            'Arcade image expression source is shared')
    source = graph.nodes[leaf]
    text, start, end = source_literal(source.value)
    controls = ui_controls(text, 'tagged-show-text')
    require(controls is not None and controls[1], 'Arcade image control grammar differs')
    return frame, source, text, start, end, controls[0]


class ArcadeNamedImageText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()
        self.base = CharacterNamedRpyc()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or config.get('variant') != VARIANT:
            raise FormatError('config', 'Expected exact Arcade image text dialect')
        self.base.validate_config(config)

    def project(self, raw, config):
        self.validate_config(config)
        baseline = self.base.parse(raw, config)
        try:
            binding = locate(raw, self.cancellation)
        except (IndexError, KeyError, TypeError, ValueError, SyntaxError, RecursionError) as error:
            raise FormatError('layout', 'Expected the exact Arcade image text shape') from error
        text = binding[2]
        units = baseline.units + (Unit(KEY, text, order=len(baseline.units)),)
        return baseline, binding, Document(FORMAT, raw, units, None, baseline.diagnostics)

    def parse(self, raw, config):
        return self.project(raw, config)[2]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != FORMAT:
            raise FormatError('snapshot', 'Expected the original Arcade image text document')
        baseline, binding, snapshot = self.project(document.raw, config)
        if not _same(snapshot, document):
            raise FormatError('snapshot', 'Arcade image text differs from its native source')
        edits = targets(translations, {unit.key for unit in snapshot.units})
        if not _same(snapshot, document):
            raise FormatError('snapshot', 'Arcade image text changed during target capture')
        wanted = edits.get(KEY, binding[2])
        raw = self.base.render(baseline, {key: text for key, text in edits.items() if key != KEY}, config)
        if wanted != binding[2]:
            frame, source, text, start, end, before = locate(raw, self.cancellation)
            controls = ui_controls(wanted, 'tagged-show-text')
            if len(wanted) > MAX_UI_CHAR or not controls or not controls[1] or controls[0] != before:
                raise FormatError('controls', 'Arcade image text cannot alter native control tokens')
            program = source.value[:start] + 'u' + json.dumps(wanted, ensure_ascii=True) + source.value[end:]
            encoded = program.encode('utf8')
            payload = frame.payload[:source.start] + b'X' + pack('<I', len(encoded)) + encoded + frame.payload[source.stop:]
            active = zlib.compress(payload, 9)
            raw = (b'RENPY RPC2' + pack('<III', 1, 46, len(frame.inactive)) +
                   pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12) +
                   frame.inactive + active + frame.trailer)
            if len(raw) > MAX_BYTES:
                raise FormatError('limit', 'Arcade image text output exceeds the native bound')
        fresh = self.parse(raw, config)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in snapshot.units)
        if fresh.units != expected:
            raise FormatError('verification', 'Arcade image text export changed outside selected fields')
        return raw

