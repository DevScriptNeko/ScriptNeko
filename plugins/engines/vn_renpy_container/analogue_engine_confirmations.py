# SPDX-License-Identifier: GPL-3.0-only
"""Three source-pinned Analogue confirmation captions in a legacy Ren'Py pair."""
import ast
from hashlib import sha256
from itertools import combinations
import json
import re
from struct import Struct, pack
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError, NativePackageContext, Unit
from .analogue_message_pages import message_frame
from .compiled import _controls, _same, _text_name
from .compiled_editable import configuration, targets
from .compiled_graph import parse_graph
from .compiled_ui import symbol
from .paired_source import PairedRpycSourceCodec, aliases, mapping, normalized_source_md5

FORMAT = 'vn_renpy_container:analogue-engine-confirmations'
PACKAGE = 'vn_renpy_container:analogue-engine-pair'
VARIANT = 'analogue-6.13.11.1715-exact-layout-pair-v1'
CONFIG = {'variant': VARIANT}
SOURCE = 'common/00layout.rpy'
COMPILED = 'common/00layout.rpyc'
PATHS = (SOURCE, COMPILED)
KEYS = ('ARE_YOU_SURE', 'DELETE_SAVE', 'MAIN_MENU')
MEMBER = ArchiveMember('engine-confirmations', 'engine-confirmations.analogue-pair', 0)
HEADER = Struct('<8sII')
MAGIC = b'SNARPYC1'
LIMIT = 128 * 1024
ENVELOPE_LIMIT = HEADER.size + LIMIT * 2
ASSIGNMENT = re.compile(rb'(?m)^[ \t]*layout\.(ARE_YOU_SURE|DELETE_SAVE|MAIN_MENU)[ \t]*=[ \t]*(u"(?:[^"\\\r\n]|\\[^\r\n])*")[ \t]*\r?$')
MARKERS = {key: b'<ANALOGUE_CONFIRMATION>' for key in KEYS}
SOURCE_SIGNATURE = '8cefbed0df2094049260e577a1b319e514a5cf7615f67a0ec8f37236e0837309'
PYCODE_SIGNATURE = '387bad9f697548f273fc13ed3b543491ffbb8a692714f32f782659a1e96d5c46'


def require(condition, message, code='layout'):
    if not condition:
        raise FormatError(code, message)


def captions(raw):
    try:
        fields = tuple((match[1].decode('ascii'), *match.span(2), ast.literal_eval(match[2].decode('ascii')))
                       for match in ASSIGNMENT.finditer(raw))
    except (SyntaxError, ValueError) as error:
        raise FormatError('layout', 'Compiled or source confirmation string is malformed') from error
    require(tuple(field[0] for field in fields) == KEYS, 'Expected three exact Analogue caption locations')
    return fields


def splice(raw, fields, values):
    parts = []
    cursor = 0
    for key, start, end, _ in fields:
        parts.extend((raw[cursor:start], values.get(key, raw[start:end])))
        cursor = end
    return b''.join((*parts, raw[cursor:]))


def wire(payload, leaf, value):
    return payload[:leaf.start] + b'X' + pack('<I', len(value)) + value + payload[leaf.stop:]


def scan(source, compiled, cancellation):
    source_fields = captions(source)
    require(sha256(splice(source, source_fields, MARKERS)).hexdigest() == SOURCE_SIGNATURE,
            'Unexpected non-caption bytes in Analogue layout source')
    payload, trailer = message_frame(compiled)
    require(trailer == normalized_source_md5(source), 'Analogue source and compiled layouts disagree', 'source_digest')
    graph = parse_graph(payload, cancellation, symbolic_items=True)
    found = []
    for index, node in enumerate(graph.nodes):
        cancellation.check()
        if symbol(graph, index) != ('renpy.ast', 'PyCode'):
            continue
        state = graph.nodes[node.state]
        require(state.kind == 'tuple' and len(state.children) == 4, 'Unknown legacy PyCode layout')
        leaf_id = state.children[1]
        leaf = graph.nodes[leaf_id]
        text = _text_name(leaf)
        if not text or 'layout.ARE_YOU_SURE' not in text:
            continue
        require(graph.incoming[leaf_id] == [(node.state, 1)] and leaf.kind == 'unicode'
                and text.isascii() and len(text) <= LIMIT and payload[leaf.start:leaf.start + 1] == b'X',
                'Unknown legacy caption PyCode dependency')
        found.append((leaf, text.encode('ascii')))
    require(len(found) == 1, 'Expected one exact Analogue caption PyCode owner')
    (leaf, script), = found
    compiled_fields = captions(script)
    require(sha256(wire(payload, leaf, splice(script, compiled_fields, MARKERS))).hexdigest() == PYCODE_SIGNATURE,
            'Unexpected non-caption bytes in compiled Analogue layout')
    require(tuple(row[3] for row in source_fields) == tuple(row[3] for row in compiled_fields),
            'Analogue source and compiled captions disagree')
    return (source_fields, compiled_fields, payload, leaf, script)


def envelope(source, compiled):
    require(len(source) <= LIMIT and len(compiled) <= LIMIT, 'Analogue layout pair exceeds size limit', 'limit')
    return HEADER.pack(MAGIC, len(source), len(compiled)) + source + compiled


def unpack(raw):
    require(type(raw) is bytes and HEADER.size <= len(raw) <= ENVELOPE_LIMIT,
            'Expected a bounded Analogue layout pair', 'limit')
    magic, source_size, compiled_size = HEADER.unpack_from(raw)
    require(magic == MAGIC and 0 < source_size <= LIMIT and 0 < compiled_size <= LIMIT
            and HEADER.size + source_size + compiled_size == len(raw), 'Invalid Analogue layout envelope')
    split = HEADER.size + source_size
    return raw[HEADER.size:split], raw[split:]


class AnalogueConfirmations:
    api_version, format_id, version = 1, FORMAT, '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = Cancellation() if cancellation is None else cancellation

    def validate_config(self, config):
        require(configuration(config) == CONFIG, 'Select the exact Analogue confirmation layout')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            fields, *_ = scan(*unpack(raw), self.cancellation)
        except GameAssetError as error:
            raise FormatError(error.code, 'Invalid Analogue source layout') from error
        except (IndexError, KeyError, TypeError, ValueError) as error:
            raise FormatError('layout', 'Invalid Analogue confirmation graph') from error
        return Document(self.format_id, raw, tuple(Unit(key, value, order=i)
                            for i, (key, _, _, value) in enumerate(fields)), None)

    def render(self, document, replacements, config):
        require(type(document) is Document and document.format_id == self.format_id,
                'Expected the original Analogue confirmation document')
        baseline = self.parse(document.raw, config)
        require(_same(document, baseline), 'Original confirmation snapshot changed')
        known = {unit.key: unit for unit in baseline.units}
        edits = targets(replacements, known)
        require(_same(document, baseline), 'Original confirmation snapshot changed during target capture')
        values = {}
        for key, value in edits.items():
            old = known[key].source
            if value == old:
                continue
            controls = _controls(old)
            require(0 < len(value) <= 4096 and controls is not None and controls == _controls(value)
                    and old.count('\n') == value.count('\n') and all(
                        char == '\n' or 0x20 <= ord(char) <= 0xFFFF and not 0xD800 <= ord(char) <= 0xDFFF
                        for char in value), 'Edited confirmation must retain native controls and BMP text')
            values[key] = ('u' + json.dumps(value, ensure_ascii=True)).encode('ascii')
        if not values:
            return baseline.raw
        source, compiled = unpack(baseline.raw)
        source_fields, compiled_fields, payload, leaf, script = scan(source, compiled, self.cancellation)
        rewritten_source = splice(source, source_fields, values)
        rewritten_script = splice(script, compiled_fields, values)
        rewritten_compiled = zlib.compress(wire(payload, leaf, rewritten_script), 9) + normalized_source_md5(rewritten_source)
        result = envelope(rewritten_source, rewritten_compiled)
        fresh = self.parse(result, config)
        require(tuple(unit.source for unit in fresh.units) == tuple(edits.get(unit.key, unit.source) for unit in baseline.units),
                'Analogue confirmation failed fresh native read')
        return result


class AnalogueEnginePair:
    api_version, codec_id, version, can_write = 2, PACKAGE, '1.0.0', True

    def __init__(self, cancellation=None):
        self.transport = PairedRpycSourceCodec(cancellation)
        self.format = AnalogueConfirmations(self.transport.cancellation)

    def validate_config(self, config):
        self.transport.call_format(self.format.validate_config, config)

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            raise GameAssetError('context', 'Analogue confirmation pair requires an explicit English source locale')

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        streams = mapping(sources, 2)
        if set(streams) != set(PATHS) or aliases(*streams.values()):
            raise GameAssetError('sources', 'Supply both distinct exact Analogue layout files')
        raw = tuple(self.transport.read(streams[name], LIMIT) for name in PATHS)
        member = self.transport.call_format(envelope, *raw)
        document = self.transport.call_format(self.format.parse, member, config)
        index = ArchiveIndex(PACKAGE, (ArchiveMember(MEMBER.key, MEMBER.name, len(member)),),
                             tuple(sha256(part).digest() for part in raw))
        self.stable(streams, raw)
        return streams, raw, document, index

    def stable(self, streams, raw):
        if any(self.transport.read(streams[name], LIMIT) != part for name, part in zip(PATHS, raw, strict=True)):
            raise GameAssetError('conflict', 'Analogue native layout changed during operation')

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[3]

    def checked(self, sources, index, config, context):
        streams, raw, document, fresh = self.snapshot(sources, config, context)
        if type(index) is not ArchiveIndex or index != fresh or index.state != fresh.state:
            raise GameAssetError('conflict', 'Analogue native layout snapshot differs')
        return streams, raw, document

    def check_outputs(self, inputs, outputs):
        if any(aliases(*pair) for pair in combinations((*inputs, *outputs), 2)) or any(
                self.transport.size(output, ENVELOPE_LIMIT) != 0 for output in outputs):
            raise GameAssetError('stream', 'Analogue layout inputs and empty outputs must be distinct streams')

    def read_member(self, sources, index, member_key, output, config, *, context):
        if member_key != MEMBER.key:
            raise GameAssetError('unknown_member', 'Analogue layout document is unknown')
        streams, raw, document = self.checked(sources, index, config, context)
        self.check_outputs(tuple(streams.values()), (output,))
        self.transport.write(output, document.raw)
        self.stable(streams, raw)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, raw, baseline = self.checked(sources, index, config, context)
        changes, outputs = mapping(replacements, 1), mapping(outputs, 2)
        if set(outputs) != set(PATHS) or set(changes) - {MEMBER.key}:
            raise GameAssetError('sources', 'Analogue layout rebuild requires both exact physical outputs')
        self.check_outputs((*streams.values(), *changes.values()), tuple(outputs.values()))
        result = raw
        if changes:
            replacement = changes[MEMBER.key]
            candidate = self.transport.read(replacement, ENVELOPE_LIMIT)
            edited = self.transport.call_format(self.format.parse, candidate, config)
            translations = {unit.key: unit.source for unit in edited.units}
            canonical = self.transport.call_format(self.format.render, baseline, translations, config)
            if candidate != canonical or self.transport.read(replacement, ENVELOPE_LIMIT) != candidate:
                raise GameAssetError('opaque_change', 'Analogue replacement must preserve opaque bytes and canonical framing')
            result = unpack(canonical)
        self.stable(streams, raw)
        for path, part in zip(PATHS, result, strict=True):
            self.transport.write(outputs[path], part)
        self.stable(streams, raw)
