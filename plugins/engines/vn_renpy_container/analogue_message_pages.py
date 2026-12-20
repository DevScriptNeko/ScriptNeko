"""Inert legacy RPYC projection for Analogue's title and page fields."""
# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import dataclass, replace
import re
from struct import pack
import unicodedata
import zlib

from .compiled import (
    _attributes, _controls, _metadata, _same, _text_name,
)
from .compiled_editable import configuration, fields, targets as capture_targets
from .compiled_graph import parse_graph
from scriptneko.sdk import Cancellation, Document, FormatError, Unit


FORMAT = 'vn_renpy_container:analogue-message-pages'
VARIANTS = {'analogue-message-en-v1': ('message', None),
            'analogue-translation-ko-v1': ('tl_message', 'korean')}
MAX_RPYC = 512 * 1024
MAX_PAYLOAD = 2 * 1024 * 1024
MAX_FIELD = 8192
MAX_LINE = 65536
MAX_MESSAGES = 128
MAX_PAGES = 16
FILENAME = re.compile(r'game/block([1-9]\d?)(_kr)?\.rpy\Z')
IDENTITY = re.compile(r'([1-9]\d?)-[A-Z0-9]{1,24}\Z')
LITERAL = re.compile(r'"((?:[^"\\\r\n\x00]|\\[^\r\n\x00])*)"')
SPACE = re.compile(r'[ \t]+')
SPACES = re.compile(r'[ \t]*')
WHITESPACE = re.compile(r'\s+')
UNICODE_ESCAPE = re.compile(r'\\u([0-9a-fA-F]{1,4})')
ESCAPE = re.compile(r'\\([^\n])')
WHITESPACE_RUN = re.compile(' {2,}')
ATTRIBUTES = frozenset(('name', 'filename', 'linenumber', 'line', 'next', 'parsed', 'block'))


@dataclass(frozen=True, slots=True)
class Field:
    key: str
    start: int
    stop: int


@dataclass(frozen=True, slots=True)
class Statement:
    message_id: str
    language: str | None
    creator: str
    date: str
    page_count: int
    start: int
    stop: int
    source: str
    fields: tuple


def fail(code, message):
    raise FormatError(code, message)


def message_frame(raw):
    if type(raw) is not bytes or not 20 <= len(raw) <= MAX_RPYC:
        fail('limit', 'Analogue requires a small legacy RPYC document')
    reader = zlib.decompressobj()
    try:
        payload = reader.decompress(raw, MAX_PAYLOAD + 1)
    except zlib.error as error:
        raise FormatError('compression', 'Analogue requires standard legacy RPYC compression') from error
    if len(payload) > MAX_PAYLOAD or reader.unconsumed_tail:
        fail('limit', 'Analogue symbolic source exceeds its exact profile bounds')
    if not reader.eof or len(reader.unused_data) != 16:
        fail('compression', 'Analogue legacy RPYC requires its 16-byte source digest')
    return payload, reader.unused_data


def decode(value):
    # Ren'Py 6.13 collapses source whitespace before expanding escaped newlines.
    # The pinned source also recognizes escaped opening braces/percent and Unicode.
    value = WHITESPACE.sub(' ', value)
    value = value.replace('\\n', '\n').replace('\\{', '{{').replace('\\%', '%%')
    value = UNICODE_ESCAPE.sub(lambda m: chr(int(m[1], 16)), value)
    return ESCAPE.sub(lambda m: m[1], value)


def quote(value):
    replacements = {'"': '\\"', '\n': '\\n', '\t': '\\u0009'}
    value = ''.join(replacements.get(c, c) for c in value)
    value = WHITESPACE_RUN.sub(lambda match: '\\u0020' * len(match[0]), value)
    return '"' + value + '"'


def literal_fields(line, command):
    if type(line) is not str or len(line) > MAX_LINE or not line.startswith(command):
        fail('statement', 'Expected bounded Analogue message line')
    first_space = SPACE.match(line, len(command))
    if first_space is None:
        fail('statement', 'Expected space after native Analogue command')
    position = first_space.end()
    spans = []
    while position < len(line):
        match = LITERAL.match(line, position)
        if match is None or len(spans) >= MAX_PAGES + 5 or len(match[1]) > MAX_FIELD:
            fail('statement', 'Invalid Analogue quoted argument or page budget')
        decoded = decode(match[1])
        if len(decoded) > MAX_FIELD:
            fail('statement', 'Analogue native field exceeds its text budget')
        spans.append((match.start(), match.end(), decoded))
        # The native lexer accepts adjacent literal tokens as separate pages.
        position = SPACES.match(line, match.end()).end()
    return spans


def exact_ast(graph, index, kind):
    node = graph.nodes[index]
    return (node.kind == 'newobj' and not node.items_applied and len(node.children) == 2
            and graph.nodes[node.children[0]].value == ('renpy.ast', kind)
            and graph.nodes[node.children[1]].kind == 'tuple'
            and not graph.nodes[node.children[1]].children)


def message_projection(graph, block_id, slot, node_id, command, language, label_name, dictionaries):
    if graph.incoming[node_id] != [(block_id, slot)]:
        fail('alias', 'Analogue statement has a shared AST use')
    result = _attributes(graph, node_id, dictionaries)
    if result is None:
        fail('statement', 'Analogue statement is missing its native attributes')
    dictionary, attrs, exclusive = result
    if not exclusive or attrs.keys() != ATTRIBUTES:
        fail('statement', 'Analogue statement has unsupported native attributes')
    if (graph.nodes[attrs['next'][0]].kind != 'none'
            or graph.nodes[attrs['parsed'][0]].kind != 'none'
            or graph.nodes[attrs['block'][0]].kind != 'list'
            or graph.nodes[attrs['block'][0]].children):
        fail('statement', 'Analogue requires an uncached statement with no child block')
    filename = _text_name(graph.nodes[attrs['filename'][0]])
    location = graph.nodes[attrs['linenumber'][0]]
    if type(filename) is not str or (match := FILENAME.fullmatch(filename)) is None:
        fail('statement', 'Analogue statement is outside its native message files')
    if (bool(match[2]) != bool(language) or label_name != 'block' + match[1] + (match[2] or '')
            or location.kind != 'int' or not 1 <= location.value <= 100000):
        fail('statement', 'Analogue message label, locale or location changed')
    line_id, line_edge = attrs['line']
    line = graph.nodes[line_id]
    if line.kind != 'unicode' or graph.incoming[line_id] != [(dictionary, line_edge)]:
        fail('alias', 'Analogue statement text has a shared native value')
    values = literal_fields(line.value, command)
    title_at = 2 if language else 1
    if not title_at + 4 <= len(values) <= title_at + 3 + MAX_PAGES:
        fail('statement', 'Analogue statement requires a title, metadata and at least one page')
    identity = values[0][2]
    identity_match = IDENTITY.fullmatch(identity)
    if not identity_match or identity_match[1] != match[1] or (language and values[1][2] != language):
        fail('statement', 'Unexpected Analogue message identity or locale')
    creator, date = (values[i][2] for i in (title_at + 1, title_at + 2))
    if not creator or len(creator) > 128 or not date or len(date) > 128:
        fail('statement', 'Invalid Analogue creator or date')
    if any(unicodedata.category(c).startswith('C') for c in creator + date):
        fail('statement', 'Analogue creator or date contains native control characters')
    pages = values[title_at + 3:]
    rendered_fields = [(f'{identity}:title', values[title_at])]
    rendered_fields.extend((f'{identity}:page-{i:02}', value) for i, value in enumerate(pages, 1))
    edits = []
    blocked = []
    units = []
    for key, (start, stop, value) in rendered_fields:
        tokens = _controls(value)
        if tokens is None or not tokens[1] or '\\' in value:
            blocked.append(key)
            continue
        edits.append(Field(key, start, stop))
        units.append(Unit(key, value, speaker=creator if ':page-' in key else None))
    statement = Statement(identity, language, creator, date, len(pages), line.start, line.stop,
                          line.value, tuple(edits))
    return statement, units, blocked


class AnalogueMessagePages:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if configuration(config)['variant'] not in VARIANTS:
            fail('config', 'Select an exact Analogue message dialect')

    def parse(self, raw, config):
        captured = configuration(config)
        self.validate_config(captured)
        command, language = VARIANTS[captured['variant']]
        payload, _ = message_frame(raw)
        graph = parse_graph(payload, self.cancellation, symbolic_items=True)
        _metadata(graph)
        root = graph.nodes[graph.root].children[1]
        dictionaries = {}
        statements, units, blocked = [], [], []
        seen = set()
        for label_slot, label_id in enumerate(graph.nodes[root].children):
            if not exact_ast(graph, label_id, 'Label'):
                continue
            label_state = _attributes(graph, label_id, dictionaries)
            if (label_state is None or not label_state[2]
                    or graph.incoming[label_id] != [(root, label_slot)]):
                fail('alias', 'Analogue label has an unsupported or shared native state')
            dictionary, attrs, _ = label_state
            if not {'name', 'block'} <= attrs.keys():
                fail('statement', 'Analogue label lacks a block or name')
            label_name = _text_name(graph.nodes[attrs['name'][0]])
            block_id, block_edge = attrs['block']
            block = graph.nodes[block_id]
            if block.kind != 'list' or graph.incoming[block_id] != [(dictionary, block_edge)]:
                fail('alias', 'Analogue label block has unsupported or shared native uses')
            for slot, node_id in enumerate(block.children):
                self.cancellation.check()
                if not exact_ast(graph, node_id, 'UserStatement'):
                    continue
                statement, projected, skipped = message_projection(
                    graph, block_id, slot, node_id, command, language, label_name, dictionaries)
                if statement.message_id in seen or len(statements) >= MAX_MESSAGES:
                    fail('statement', 'Duplicate or unbounded Analogue message identity')
                seen.add(statement.message_id)
                statements.append(statement)
                units.extend(replace(unit, order=len(units)) for unit in projected)
                blocked.extend(skipped)
        if not statements:
            fail('statement', 'No exact Analogue message records found')
        return Document(FORMAT, raw, tuple(units), (tuple(statements), tuple(blocked)))

    def render(self, document, translations, config):
        if type(document) is not Document:
            fail('snapshot', 'Expected the original Analogue document and translation mapping')
        supplied = fields(document, {'format_id', 'raw', 'units', 'state', 'diagnostics', 'api_version'})
        if type(supplied['raw']) is not bytes:
            fail('snapshot', 'Expected immutable Analogue native bytes')
        captured = configuration(config)
        baseline = self.parse(supplied['raw'], captured)
        def check_snapshot():
            try:
                if not _same(document, baseline):
                    fail('snapshot', 'Analogue document differs from its native source')
            except AttributeError as error:
                raise FormatError('snapshot', 'Analogue document fields are incomplete') from error
        check_snapshot()
        originals = {unit.key: unit for unit in baseline.units}
        targets = capture_targets(translations, originals)
        check_snapshot()
        encoded_size = 0
        for key, value in targets.items():
            self.cancellation.check()
            if not 0 < len(value) <= MAX_FIELD or '\\' in value:
                fail('target', 'Expected bounded native Analogue Unicode text')
            shape = _controls(value)
            if shape is None or not shape[1] or shape[0] != _controls(originals[key].source)[0]:
                fail('control', 'Analogue message controls must remain in their original order')
            try:
                encoded_size += len(value.encode('utf8'))
            except UnicodeError as error:
                raise FormatError('target', 'Analogue message contains invalid Unicode') from error
            if encoded_size > MAX_PAYLOAD:
                fail('limit', 'Analogue replacement text exceeds its aggregate bound')
        if not targets or all(originals[key].source == value for key, value in targets.items()):
            return baseline.raw
        payload, trailer = message_frame(baseline.raw)
        chunks, prior = [], 0
        for statement in sorted(baseline.state[0], key=lambda item: item.start):
            text = statement.source
            for f in reversed(statement.fields):
                value = targets.get(f.key)
                if value is not None and value != originals[f.key].source:
                    text = text[:f.start] + quote(value) + text[f.stop:]
            if text == statement.source:
                continue
            if statement.start < prior or payload[statement.start:statement.start + 1] != b'X':
                fail('alias', 'Analogue message Unicode instructions overlap or changed type')
            encoded = text.encode('utf8')
            chunks.extend((payload[prior:statement.start], b'X', pack('<I', len(encoded)), encoded))
            prior = statement.stop
        chunks.append(payload[prior:])
        if sum(map(len, chunks)) > MAX_PAYLOAD:
            fail('limit', 'Analogue replacement exceeds its symbolic byte budget')
        output = zlib.compress(b''.join(chunks), 9) + trailer
        fresh = self.parse(output, captured)
        matching = tuple(replace(unit, source=targets.get(unit.key, unit.source)) for unit in baseline.units)
        def identities(statements):
            return tuple((item.message_id, item.language, item.creator, item.date, item.page_count)
                         for item in statements)
        if (fresh.units != matching or fresh.state[1] != baseline.state[1]
                or identities(fresh.state[0]) != identities(baseline.state[0])):
            fail('verification', 'Analogue native title, page or creator projection changed')
        return output
