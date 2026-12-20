# SPDX-License-Identifier: GPL-3.0-only
"""Qualified English choice prompts using local Ren'Py character declarations."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Cancellation, Document, FormatError

from plugins.vn_renpy_container.compiled import _frame, _text_name
from plugins.vn_renpy_container.compiled_graph import parse_graph
from plugins.vn_renpy_container.compiled_ui import attrs, symbol
from plugins.vn_renpy_container.sound_drop_actor import VARIANT, SoundDropActors, names, split
from .continuation import SoundDropContinuation


PARENTS = {codec.format_id: codec for codec in (SoundDropActors, SoundDropContinuation)}
DIGEST = re.compile('[a-f0-9]{64}')
TRAILER = re.compile('[a-f0-9]{32}')


def fail(message, code='speaker_metadata'):
    raise FormatError(code, message)


def hex_value(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


class SoundDropChoicePromptSpeakers:
    api_version = 1
    format_id = 'vn_sound_drop_native:choice-prompt-speakers'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def parent(self, config):
        if (not isinstance(config, Mapping)
                or set(config) != {'parent', 'config', 'inactive_sha256', 'trailer', 'choices'}
                or type(config['parent']) is not str or config['parent'] not in PARENTS
                or not hex_value(config['inactive_sha256'], DIGEST)
                or not hex_value(config['trailer'], TRAILER)
                or not isinstance(config['choices'], (list, tuple)) or not 1 <= len(config['choices']) <= 12):
            fail('Expected an exact Sound of Drop English choice prompt configuration', 'config')
        bindings = {}
        for entry in config['choices']:
            if (not isinstance(entry, (list, tuple)) or len(entry) != 3
                    or type(entry[0]) is not int or not 0 < entry[0] < 510000 or entry[0] in bindings
                    or not hex_value(entry[1], DIGEST)
                    or type(entry[2]) is not str or not 1 <= len(entry[2]) <= 80
                    or not entry[2].isascii() or not entry[2].isidentifier()):
                fail('Invalid Sound of Drop choice prompt binding', 'config')
            bindings[entry[0]] = tuple(entry[1:])
        codec = PARENTS[config['parent']](self.cancellation)
        codec.validate_config(config['config'])
        return codec, bindings

    def validate_config(self, config):
        self.parent(config)

    def projection(self, raw, config):
        codec, bindings = self.parent(config)
        declaration, native = split(raw)
        frame = _frame(native, VARIANT)
        if sha256(frame.inactive).hexdigest() != config['inactive_sha256'] or frame.trailer.hex() != config['trailer']:
            fail('The native English choice prompt scene identity changed')
        graph = parse_graph(frame.payload, self.cancellation, symbolic_items=True, ascii_int=True)
        source_labels = names(declaration, self.cancellation)
        bindings_found = {}
        for point in range(len(graph.nodes)):
            self.cancellation.check()
            if symbol(graph, point) != ('renpy.ast', 'TranslateString'):
                continue
            data = attrs(graph, point)
            if not data or 'new' not in data or data['new'][0] not in bindings:
                continue
            node = data['new'][0]
            digest, alias = bindings[node]
            old = _text_name(graph.nodes[data['old'][0]]) if 'old' in data else None
            if (node in bindings_found or not old or alias not in source_labels
                    or sha256(old.encode('utf-8')).hexdigest() != digest):
                fail('The immutable source lookup or character declaration changed')
            bindings_found[node] = source_labels[alias]
        if bindings_found.keys() != bindings.keys():
            fail('A qualified choice prompt is missing from the native translation table')
        document = codec.parse(raw, config['config'])
        projected = []
        for unit in document.units:
            label = bindings_found.pop(unit.order, None)
            if label is not None and unit.speaker is not None:
                fail('A qualified choice prompt points to existing speaker metadata')
            projected.append(replace(unit, speaker=label) if label is not None else unit)
        if bindings_found:
            fail('A qualified choice prompt is missing from the editable projection')
        return Document(self.format_id, raw, tuple(projected), None, document.diagnostics), codec, document

    def parse(self, raw, config):
        return self.projection(raw, config)[0]

    def render(self, document, translations, config):
        if type(document) is not Document:
            fail('Expected a Sound of Drop choice prompt snapshot', 'snapshot')
        expected, codec, source = self.projection(document.raw, config)
        if expected != document:
            fail('The choice prompt snapshot differs from its native source', 'snapshot')
        output = codec.render(source, translations, config['config'])
        self.parse(output, config)
        return output
