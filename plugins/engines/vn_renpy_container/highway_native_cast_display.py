# SPDX-License-Identifier: GPL-3.0-only
"""Edit displayed Highway character names without changing source speaker identities."""
import ast
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from json import dumps
import re
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .character_names import CharacterNamedRpyc, configuration
from .compiled import MAX_BYTES, CompiledRpycLiterals, _frame
from .compiled_editable import targets
from .compiled_graph import MAX_LITERAL, MAX_PICKLE, parse_graph
from .compiled_ui import exclusive_attrs, our_life_scalar, structural_owner, symbol
from .highway_marina import display_leaf, program_bytes
from .highway_ui import DIALECT

CID = 'vn_renpy_container:highway-blossoms-native-cast-display'
STOCK_SHA256 = 'ecf705f0690cc622049d133ed37cda83d18f75c331bf60226e63b3c59985ccba'
SCOPE_SHA256 = '343f7af9bdbb04fce1c18af4dc882917e18e0d40e704ebf15c04aabc5512ea6b'
SOURCE_NAMES_SHA256 = 'd31a97ff43fd469acfc9c251bb09f63f7a64714693fe7264dbfb95f43b990c73'
LINES = frozenset((2, 3, 4, 5, 6, 8, 9, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25,
                   28, 29, 30, 31, 32, 34, 35, 36, 38, 39, 40, 41, 42, 43, 44, 45, 47, 48, 49, 51,
                   52, 53, 54, 56, 57, 61, 62, 63, 64, 65))


def require(condition):
    if not condition:
        raise FormatError('variant', 'Expected the exact Highway character declaration graph')


def owner(graph, expression, display_type):
    parents = graph.incoming[expression]
    require(len(parents) == 2 and {edge for _, edge in parents} == {1, 2})
    incoming = {edge: parent for parent, edge in parents}
    code_state, location = incoming[1], incoming[2]
    state = graph.nodes[code_state]
    require(state.kind == 'tuple' and len(state.children) == 5 and state.children[2] == location
            and graph.nodes[location].kind == 'tuple' and graph.incoming[location] == [(code_state, 2)])
    require((graph.nodes[state.children[0]].value, graph.nodes[state.children[3]].value,
             graph.nodes[state.children[4]].value) == (1, 'eval', 3))
    require(len(graph.incoming[code_state]) == 1)
    code, attached = graph.incoming[code_state][0]
    require(attached == -1 and symbol(graph, code) == ('renpy.ast', 'PyCode') and len(graph.incoming[code]) == 1)
    dictionary, edge = graph.incoming[code][0]
    require(len(graph.incoming[dictionary]) == 1)
    attribute_parent, attached = graph.incoming[dictionary][0]
    if graph.nodes[attribute_parent].kind == 'tuple':
        require(attached == 1 and len(graph.incoming[attribute_parent]) == 1)
        attribute_parent, attached = graph.incoming[attribute_parent][0]
    allowed = 'Define' if display_type == 'Character' else 'Image'
    require(attached == -1 and symbol(graph, attribute_parent) == ('renpy.ast', allowed))
    descriptor = exclusive_attrs(graph, attribute_parent)
    require(descriptor is not None and descriptor[0] == dictionary and descriptor[1]['code'] == (code, edge)
            and structural_owner(graph, attribute_parent))
    return descriptor[1]


def expressions(raw):
    frame = _frame(raw, DIALECT)
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
    rows, found = {}, set()
    for index, expression in enumerate(graph.nodes):
        scalar = our_life_scalar(graph, index)
        if scalar is None:
            continue
        args_id = expression.children[1]
        _, filename, line, language = (graph.nodes[i].value for i in graph.nodes[args_id].children)
        if filename != 'game/charadefines.rpy' or line not in LINES:
            continue
        require(language == 3 and graph.incoming[args_id] == [(index, 1)] and graph.incoming[scalar] == [(args_id, 0)])
        program = graph.nodes[scalar]
        require(len(program.value) <= MAX_LITERAL)
        try:
            call = ast.parse(program.value, mode='eval').body
        except (SyntaxError, ValueError, RecursionError) as error:
            raise FormatError('variant', 'Invalid Highway display declaration') from error
        require(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id in ('Character', 'Text') and len(call.args) == 1)
        display_type = call.func.id
        props = owner(graph, index, display_type)
        leaf = display_leaf(call.args[0])
        if display_type == 'Character':
            alias = graph.nodes[props['varname'][0]].value
            require(type(alias) is str and re.fullmatch('[A-Za-z_][A-Za-z_0-9]*', alias) is not None)
            voice = [kw.value for kw in call.keywords if kw.arg == 'voice_tag']
            require(len(voice) == 1 and isinstance(voice[0], ast.Constant) and type(voice[0].value) is str)
            key = f'ui-cast-{alias}'
            metadata = (alias, voice[0].value)
        else:
            key = f'ui-image-text-{line:04d}'
            metadata = None
        offsets = [0]
        for source_line in program.value.splitlines(keepends=True):
            offsets.append(offsets[-1] + len(source_line.encode('utf8')))
        field = (offsets[leaf.lineno-1] + leaf.col_offset, offsets[leaf.end_lineno-1] + leaf.end_col_offset, leaf.value)
        require(key not in rows and line not in found)
        rows[key] = (program, field, metadata)
        found.add(line)
    require(found == LINES and len(rows) == 51)
    return frame, rows


def scoped_fingerprint(frame, rows, original):
    keys = {unit.key for unit in original.units}
    literals = CompiledRpycLiterals().parse(original.raw, {'variant': DIALECT})
    spans = [(span.start, span.stop, b'legacy-display') for span in literals.state.spans if span.key in keys]
    require(len(spans) == len(keys) == 6)
    for program, (a, b, _), _ in rows.values():
        body = program.value.encode('utf8')
        spans.append((program.start, program.stop, body[:a] + b'\x00' + body[b:]))
    digest = sha256()
    for chunk in (frame.inactive, frame.trailer):
        digest.update(pack('<Q', len(chunk)))
        digest.update(chunk)
    prior = 0
    for start, stop, stable in sorted(spans):
        require(prior <= start < stop <= len(frame.payload))
        for chunk in (frame.payload[prior:start], stable):
            digest.update(pack('<Q', len(chunk)))
            digest.update(chunk)
        prior = stop
    digest.update(frame.payload[prior:])
    return digest.hexdigest()


class HighwayNativeCastDisplay:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def __init__(self):
        self.character_names = CharacterNamedRpyc()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'names', 'definitions'}
                or config['variant'] != DIALECT or config['definitions'] != {'charadefines.rpyc': STOCK_SHA256}):
            raise FormatError('config', 'Expected the pinned original Highway cast definitions')
        _, names, _ = configuration(config)
        serialized = dumps(dict(names), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf8')
        if sha256(serialized).hexdigest() != SOURCE_NAMES_SHA256:
            raise FormatError('config', 'Original Highway source speaker names must remain unchanged')

    def project(self, raw, config):
        self.validate_config(config)
        original = self.character_names.parse(raw, config)
        frame, rows = expressions(raw)
        if scoped_fingerprint(frame, rows, original) != SCOPE_SHA256:
            raise FormatError('source_fingerprint', 'Highway declaration graph changed outside visible text')
        units = original.units + tuple(Unit(key, field[2], order=len(original.units) + index)
                                       for index, (key, (_, field, _)) in enumerate(rows.items()))
        return original, frame, rows, Document(CID, raw, units, None, original.diagnostics)

    def parse(self, raw, config):
        return self.project(raw, config)[-1]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != CID:
            raise FormatError('snapshot', 'Original Highway display name document required')
        if type(document.raw) is not bytes or sha256(document.raw).hexdigest() != STOCK_SHA256:
            raise FormatError('source_fingerprint', 'Only the pinned stock Highway cast file is an export source')
        original, frame, rows, fresh = self.project(document.raw, config)
        if document != fresh:
            raise FormatError('snapshot', 'Highway display name projection changed')
        edits = targets(translations, {unit.key for unit in fresh.units})
        if document != fresh:
            raise FormatError('snapshot', 'Highway display name projection changed during target capture')
        if not edits:
            return document.raw
        old = {key: text for key, text in edits.items() if key not in rows}
        raw = document.raw
        if old:
            raw = self.character_names.render(original, old, config)
            frame, rows = expressions(raw)

        changes = []
        for key, (program, field, _) in rows.items():
            if key not in edits or edits[key] == field[2]:
                continue
            value = program_bytes(program.value, {key: field}, edits)
            if len(value) > MAX_LITERAL:
                raise FormatError('limit', 'Edited display name exceeds the native literal limit')
            changes.append((program.start, program.stop, b'X' + pack('<I', len(value)) + value))
        if changes:
            payload = frame.payload
            for start, stop, replacement in sorted(changes, reverse=True):
                payload = payload[:start] + replacement + payload[stop:]
            if len(payload) > MAX_PICKLE:
                raise FormatError('limit', 'Edited declaration graph exceeds the native byte limit')
            active = compress(payload, 9)
            raw = (b'RENPY RPC2' + pack('<III', 1, 46, len(frame.inactive))
                   + pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12)
                   + frame.inactive + active + frame.trailer)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in fresh.units)
        if len(raw) > MAX_BYTES or self.parse(raw, config).units != expected:
            raise FormatError('verification', 'Fresh display name read changed unrelated fields')
        return raw

