# SPDX-License-Identifier: GPL-3.0-only
"""Inert RPYC 7.5.0 projection. Only a complete, isolated speak(NAME, "literal")."""
from collections.abc import Mapping
from dataclasses import replace
import json
import re
import struct
import zlib

from . import compiled as c
from .compiled_editable import targets

VARIANT = 'class09-7.5.0.22062402-py2-v1'
# Structural framing and ordinary choice representation match this existing dialect.
FRAME = 'rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3'
CALL = re.compile(r'''(speak\( *([A-Z_][A-Z_0-9]*), *)("(?:[^"\\\x00-\x1f]|\\["'\\n])*")\)''')


def editable_calls(graph):
    nodes, refs = graph.nodes, graph.incoming
    cache = {}
    for i, owner in enumerate(nodes):
        if (owner.kind != 'newobj' or owner.items_applied or nodes[owner.children[1]].children
                or nodes[owner.children[0]].value != ('renpy.ast', 'Python')):
            continue
        attrs = c._attributes(graph, i, cache)
        if not attrs or not attrs[2] or 'code' not in attrs[1]:
            continue
        code_idx, edge = attrs[1]['code']
        code = nodes[code_idx]
        if (refs[code_idx] != [(attrs[0], edge)] or code.kind != 'newobj' or code.items_applied
                or nodes[code.children[0]].value != ('renpy.ast', 'PyCode')
                or nodes[code.children[1]].children or code.state is None
                or refs[code.state] != [(code_idx, -1)]):
            continue
        state = nodes[code.state]
        if (state.kind != 'tuple' or len(state.children) != 5
                or nodes[state.children[3]].value != 'exec'):
            continue
        k = state.children[1]
        node = nodes[k]
        if node.kind != 'unicode' or refs[k] != [(code.state, 1)] or len(node.value) > 32768:
            continue
        m = CALL.fullmatch(node.value)
        if m:
            text = json.loads(m[3].replace("\\'", "'"))
            if text.strip() and not set(text).intersection('[]{}'):
                yield k, node, m[1], m[2], text


class Class09:
    api_version = 1
    format_id = 'vn_renpy_container:class09-speak'
    version = '1.0.0'

    def __init__(self):
        self.cancel = c.Cancellation()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            c._fail('config', 'Select the Class of 09 native dialect')

    def parse(self, raw, config):
        self.validate_config(config)
        frame = c._frame(raw, FRAME)
        graph = c.parse_graph(frame.payload, self.cancel, symbolic_items=True)
        choices, spans, diagnostics = c._project(frame, graph, self.cancel)
        fields = [(u, s.start, s.stop, '', s.controls) for u, s in zip(choices, spans) if s.editable]
        for k, node, prefix, actor, text in editable_calls(graph):
            fields.append((c.Unit(key=f'speak-{k}', source=text, speaker=actor, order=k),
                           node.start, node.stop, prefix, ()))
        fields.sort(key=lambda f: f[1])
        if len(fields) > c.MAX_UNITS or any(a[2] > b[1] for a, b in zip(fields, fields[1:])):
            c._fail('limit', 'Overlapping or excessive speech fields')
        return c.Document(self.format_id, raw, tuple(f[0] for f in fields),
                          tuple(f[1:] for f in fields), diagnostics)

    def render(self, document, translations, config):
        if type(document) is not c.Document or type(document.raw) is not bytes:
            c._fail('snapshot', 'Expected native RPYC document')
        doc = self.parse(document.raw, config)
        if not c._same(document, doc):
            c._fail('snapshot', 'Dialogue projection changed')
        edits = targets(translations, {u.key for u in doc.units})
        frame = c._frame(doc.raw, FRAME)
        parts, cursor, expected, size = [], 0, [], len(frame.payload)
        for u, (start, stop, prefix, controls) in zip(doc.units, doc.state):
            value = edits.get(u.key, u.source)
            expected.append(replace(u, source=value))
            if value == u.source:
                continue
            if (not value.strip() or len(value) > 16000
                    or any(ord(ch) < 32 and ch != '\n' or 0xd800 <= ord(ch) <= 0xdfff for ch in value)):
                c._fail('text', 'Expected bounded nonblank text', u.key)
            if prefix:
                if set(value).intersection('[]{}\u2028\u2029'):
                    c._fail('control', 'Speech cannot introduce interpolation or tags', u.key)
                value = prefix + json.dumps(value, ensure_ascii=False) + ')'
            elif c._controls(value) != (controls, True):
                c._fail('control', 'Preserve choice controls', u.key)
            encoded = value.encode('utf8')
            size += 5 + len(encoded) - (stop - start)
            if size > c.MAX_PICKLE:
                c._fail('limit', 'Edited RPYC exceeds the frame budget')
            parts.extend((frame.payload[cursor:start], b'X' + struct.pack('<I', len(encoded)), encoded))
            cursor = stop
        if not parts:
            return doc.raw
        parts.append(frame.payload[cursor:])
        active = zlib.compress(b''.join(parts), 6)
        output = doc.raw[:30] + struct.pack('<I', len(active)) + doc.raw[34:46] + frame.inactive + active + frame.trailer
        if not c._same(self.parse(output, config).units, tuple(expected)):
            c._fail('verification', 'Speech or choice drift on native re-read')
        return output

