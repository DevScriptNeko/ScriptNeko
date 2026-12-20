# SPDX-License-Identifier: GPL-3.0-only
"""Exact Analogue window captions and English incoming image text."""
import ast
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from struct import pack
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit
from .analogue_message_pages import message_frame
from .compiled import _controls, _same, _text_name
from .compiled_editable import configuration, targets
from .compiled_graph import parse_graph
from .compiled_ui import attrs, symbol

FORMAT = 'vn_renpy_container:analogue-owned-display'
TITLE, INCOMING = 'options-window-caption', 'images-incoming'
WINDOW = re.compile(rb'(?m)^if renpy\.demo_mode:\r?\n    config\.window_title = (u?"(?:[^"\\\r\n]|\\.)*")\r?\nelse:\r?\n    config\.window_title = (u?"(?:[^"\\\r\n]|\\.)*")\r?$')
PINS = {
    TITLE: ('9bc0d4df3d942fc508f2831694a83bc36bb11ebddd3bfb5cf8297a8a95477360',
            '3c55f028453002332e58865ea4417b04d47ccc135af7daa15c81c7a18a7bee43',
            {'caption-demo': 'e9e6b120c4e03f4e5cb70835d52c623e3d5d265337286222114c529162fe137e',
             'caption-main': '74bcaf5ac82492457a94050efd18bea30d742f8def71fa45bbaa1cb0f7b082fd'}),
    INCOMING: ('86ed3e66fa7ddbaa58b26454c7b7b65ff3ffcaf89c3dec3be1a44ba8860df488',
               '97c9396c42a1f3d0dbfdb5bc293667ba4ec8dc98a47d9d9bf6907c6297688a19',
               {'incoming-image-text': 'ad419497d5bfa0112764a2accf7a9f8c24c520aa5ec474fbb6591f821d747bba'}),
}
MARKER = b'<analogue-display>'


def require(condition, message):
    if not condition:
        raise FormatError('layout', message)


def encode_literal(text):
    controls = _controls(text)
    require(0 < len(text) <= 512 and controls is not None and controls[0] == () and controls[1]
            and all(0x20 <= ord(char) < 0xD800 or 0xE000 <= ord(char) <= 0xFFFF for char in text)
            and any(char.isalpha() for char in text),
            'Analogue display text must have visible BMP characters and no interpolation')
    return ('u' + json.dumps(text, ensure_ascii=True)).encode('ascii')


@dataclass(frozen=True)
class Field:
    key: str
    begin: int
    end: int
    source: str


def candidates(graph, mode):
    if mode == INCOMING:
        declared = []
        for index, node in enumerate(graph.nodes):
            if symbol(graph, index) != ('renpy.ast', 'Image'):
                continue
            values = attrs(graph, index)
            name = graph.nodes[values['imgname'][0]]
            if tuple(_text_name(graph.nodes[item]) for item in name.children) == ('incoming',):
                declared.append(values['code'][0])
        require(len(declared) == 1, 'Expected one precise incoming image declaration')
        return declared
    return [i for i in range(len(graph.nodes)) if symbol(graph, i) == ('renpy.ast', 'PyCode')]


def positions(source, mode):
    if mode == TITLE:
        match = WINDOW.search(source)
        if not match:
            return ()
        return tuple(Field(key, *match.span(i), ast.literal_eval(match[i].decode('ascii')))
                     for i, key in enumerate(('caption-demo', 'caption-main'), 1))
    statement = ast.parse(source.decode('ascii'), mode='eval')
    call = statement.body
    require(isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == 'Text'
            and len(call.args) == 1 and isinstance(call.args[0], ast.Constant)
            and type(call.args[0].value) is str and call.args[0].lineno == call.args[0].end_lineno == 1,
            'Incoming image does not use a direct text literal')
    literal = call.args[0]
    return (Field('incoming-image-text', literal.col_offset, literal.end_col_offset, literal.value),)


def splice(source, fields, replacements):
    pieces = []
    end = 0
    for field in fields:
        pieces.extend((source[end:field.begin], replacements.get(field.key, source[field.begin:field.end])))
        end = field.end
    return b''.join((*pieces, source[end:]))


def replace_code(payload, leaf, source):
    return payload[:leaf.start] + b'X' + pack('<I', len(source)) + source + payload[leaf.stop:]


def scan(raw, mode, cancellation):
    payload, trailer = message_frame(raw)
    graph = parse_graph(payload, cancellation, symbolic_items=True)
    found = []
    for index in candidates(graph, mode):
        cancellation.check()
        state = graph.nodes[graph.nodes[index].state]
        require(state.kind == 'tuple' and len(state.children) == 4, 'Unexpected legacy PyCode layout')
        leaf_id = state.children[1]
        leaf = graph.nodes[leaf_id]
        text = _text_name(leaf)
        if not text or not text.isascii():
            continue
        source = text.encode('ascii')
        fields = positions(source, mode)
        if fields:
            require(graph.incoming[leaf_id] == [(graph.nodes[index].state, 1)] and leaf.kind == 'unicode'
                    and payload[leaf.start:leaf.start+1] == b'X',
                    'Expected exclusive ASCII legacy PyCode')
            found.append((leaf, source, fields))
    require(len(found) == 1, 'Expected one statically qualified Analogue display owner')
    (leaf, source, fields), = found
    masked = splice(source, fields, {field.key: MARKER for field in fields})
    signature = sha256(replace_code(payload, leaf, masked) + trailer).hexdigest()
    return payload, trailer, leaf, source, fields, signature


class AnalogueOwnedDisplay:
    api_version, format_id, version = 1, FORMAT, '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = Cancellation() if cancellation is None else cancellation

    def validate_config(self, config):
        selected = configuration(config)
        require(set(selected) == {'variant'} and selected['variant'] in PINS, 'Select one exact Analogue display member')

    def parse(self, raw, config):
        self.validate_config(config)
        mode = config['variant']
        try:
            payload, trailer, _, source, fields, signature = scan(raw, mode, self.cancellation)
        except (AttributeError, KeyError, IndexError, SyntaxError, TypeError, ValueError) as error:
            if isinstance(error, FormatError):
                raise
            raise FormatError('layout', 'Invalid exact Analogue display structure') from error
        native, masked, literal_pins = PINS[mode]
        require(signature == masked, 'Analogue display changed outside the qualified literals')
        require(sha256(raw).hexdigest() == native or raw == zlib.compress(payload, 9) + trailer,
                'Analogue display member is neither pinned original nor canonical framing')
        for field in fields:
            token = source[field.begin:field.end]
            require(sha256(token).hexdigest() == literal_pins[field.key] or token == encode_literal(field.source),
                    'Analogue display literal changed representation or contains runtime control text')
        return Document(self.format_id, raw, tuple(Unit(x.key, x.source, order=i) for i, x in enumerate(fields)), None)

    def render(self, document, replacements, config):
        require(type(document) is Document and document.format_id == self.format_id, 'Expected an exact Analogue display document')
        baseline = self.parse(document.raw, config)
        require(_same(baseline, document), 'Analogue display document differs from its parsed data')
        known = {unit.key: unit for unit in baseline.units}
        edits = targets(replacements, known)
        require(_same(baseline, document), 'Analogue display document changed during target capture')
        literals = {}
        for key, text in edits.items():
            source = known[key].source
            if text == source:
                continue
            literals[key] = encode_literal(text)
        if not literals:
            return baseline.raw
        payload, trailer, leaf, source, fields, _ = scan(document.raw, config['variant'], self.cancellation)
        result = zlib.compress(replace_code(payload, leaf, splice(source, fields, literals)), 9) + trailer
        fresh = self.parse(result, config)
        require(tuple(unit.source for unit in fresh.units) == tuple(edits.get(unit.key, unit.source) for unit in baseline.units),
                'Fresh Analogue display member differs from requested edits')
        return result
