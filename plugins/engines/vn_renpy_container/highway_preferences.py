# SPDX-License-Identifier: GPL-3.0-only
"""Exact Highway Blossoms settings tooltips and percentage captions."""
from dataclasses import replace
from json import dumps
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import MAX_BYTES, _frame
from .compiled_editable import targets
from .compiled_graph import MAX_LITERAL, MAX_PICKLE, parse_graph
from .compiled_ui import exclusive_attrs, our_life_scalar, string_positions, structural_owner, symbol, ui_controls
from .highway_ui import DIALECT, HighwayAuthoredUI


CID = 'vn_renpy_container:highway-blossoms-preferences'
TOOLTIP_OWNERS = frozenset({
    ('renpy.ui', '_textbutton'), ('renpy.ui', '_imagebutton'), ('renpy.sl2.sldisplayables', 'sl2bar'),
})
GENERAL = (96, 97, 98, 99, 109, 113, 127, 128, 129, 130, 141, 145, 153, 156, 162, 181,
           183, 193, 195, 205, 207, 218, 220, 225, 226, 239, 244, 249, 254, 259, 265, 270, 297)
ACCESS = (322, 325, 331, 332, 333, 338, 339, 346, 357, 358, 363, 375, 378, 381, 388)
PERCENT_CAPTIONS = {183: '[music_percent]%', 195: '[sound_percent]%',
                    207: '[amb_percent]%', 220: '[voice_percent]%'}
LINES = frozenset(GENERAL + ACCESS)


def _only_parent(graph, node):
    parents = graph.incoming[node]
    return parents[0] if len(parents) == 1 else (None, None)


def _display_kind(graph, expression, positional):
    field, offset = _only_parent(graph, expression)
    if field is None:
        return None
    row = graph.nodes[field]
    if positional:
        if row.kind != 'list' or offset != 0 or tuple(row.children) != (expression,):
            return None
        name = 'positional'
    else:
        if row.kind != 'tuple' or offset != 1 or len(row.children) != 2:
            return None
        if graph.nodes[row.children[0]].value != 'tooltip':
            return None
        field, _ = _only_parent(graph, field)
        if field is None or graph.nodes[field].kind != 'list':
            return None
        name = 'keyword'
    dictionary, edge = _only_parent(graph, field)
    if dictionary is None:
        return None
    owner, owner_edge = _only_parent(graph, dictionary)
    if owner is None or owner_edge != -1 or symbol(graph, owner) != ('renpy.sl2.slast', 'SLDisplayable'):
        return None
    owned = exclusive_attrs(graph, owner)
    if owned is None or owned[0] != dictionary or owned[1].get(name) != (field, edge):
        return None
    output = graph.nodes[owned[1]['displayable'][0]]
    if output.kind != 'global' or not structural_owner(graph, owner):
        return None
    return output.value


def _controls(text, line):
    native = PERCENT_CAPTIONS.get(line)
    if native is None:
        result = ui_controls(text, 'display')
        return result if result is not None and result[1] else None
    if text.count(native) != 1:
        return None
    return ui_controls(text.replace(native, native[:-1], 1), 'display')


def _spans(raw):
    frame = _frame(raw, DIALECT)
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
    matched = {}
    for expression, node in enumerate(graph.nodes):
        leaf = our_life_scalar(graph, expression)
        if leaf is None:
            continue
        args = node.children[1]
        _, filename, linenumber, version = (graph.nodes[i].value for i in graph.nodes[args].children)
        if filename != 'game/preferences.rpy' or version != 3 or linenumber not in LINES:
            continue
        positional = linenumber in PERCENT_CAPTIONS
        allowed = {('renpy.text.text', 'Text')} if positional else TOOLTIP_OWNERS
        if _display_kind(graph, expression, positional) not in allowed:
            continue
        if graph.incoming[leaf] != [(args, 0)] or graph.incoming[args] != [(expression, 1)]:
            continue
        source = graph.nodes[leaf]
        if len(source.value) > MAX_LITERAL or not source.value.startswith('__'):
            continue
        positions = string_positions(source.value, 'display')
        if len(positions) != 1:
            continue
        begin, end, text = positions[0]
        controls = _controls(text, linenumber)
        if controls is None or linenumber in matched:
            raise FormatError('variant', 'Ambiguous or unsupported exact Highway preference expression')
        matched[linenumber] = (source, begin, end, text, controls[0])
    if matched.keys() != LINES:
        raise FormatError('variant', 'Required exact Highway settings display expressions are missing')
    return frame, matched


class HighwayPreferences:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def __init__(self):
        self.authored = HighwayAuthoredUI()

    def validate_config(self, config):
        self.authored.validate_config(config)
        if set(config) != {'variant'}:
            raise FormatError('config', 'Expected exact Highway settings source')

    def parse(self, raw, config):
        self.validate_config(config)
        existing = self.authored.parse(raw, config)
        _, spans = _spans(raw)
        extra = tuple(Unit(f'ui-pref-{line:04d}', spans[line][3], order=len(existing.units) + index)
                      for index, line in enumerate(sorted(spans)))
        return Document(CID, raw, existing.units + extra, None, existing.diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != CID:
            raise FormatError('snapshot', 'Original Highway settings document required')
        fresh = self.parse(document.raw, config)
        if document != fresh:
            raise FormatError('snapshot', 'Highway settings projection changed')
        edits = targets(translations, {unit.key for unit in fresh.units})
        if document != fresh:
            raise FormatError('snapshot', 'Highway settings changed during translation capture')
        old = {key: text for key, text in edits.items() if not key.startswith('ui-pref-')}
        raw = self.authored.render(self.authored.parse(document.raw, config), old, config) if old else document.raw
        frame, spans = _spans(raw)
        changes = []
        for line, (native, start, end, current, control) in spans.items():
            value = edits.get(f'ui-pref-{line:04d}', current)
            if value == current:
                continue
            check = _controls(value, line)
            if check is None or check[0] != control:
                raise FormatError('control', 'Settings target must preserve the native display controls')
            literal = dumps(value, ensure_ascii=False)
            payload = (native.value[:start] + literal + native.value[end:]).encode('utf8')
            if len(payload) > MAX_LITERAL:
                raise FormatError('limit', 'Edited settings expression exceeds the literal limit')
            changes.append((native.start, native.stop, b'X' + pack('<I', len(payload)) + payload))
        if changes:
            payload = frame.payload
            for at, end, replacement in sorted(changes, reverse=True):
                payload = payload[:at] + replacement + payload[end:]
            if len(payload) > MAX_PICKLE:
                raise FormatError('limit', 'Edited settings graph exceeds the native byte limit')
            active = compress(payload, 9)
            raw = (b'RENPY RPC2' + pack('<III', 1, 46, len(frame.inactive))
                   + pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12)
                   + frame.inactive + active + frame.trailer)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in fresh.units)
        if len(raw) > MAX_BYTES or self.parse(raw, config).units != expected:
            raise FormatError('verification', 'Fresh Highway settings read changed unrelated fields')
        return raw

