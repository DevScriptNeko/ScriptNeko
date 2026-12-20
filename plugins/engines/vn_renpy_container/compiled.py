"""Independent exact-version RPYC literal editor over inert protocol-2 records.

SPDX-License-Identifier: GPL-3.0-only
Original independent component MIT notice retained in LICENSE; added dialect
and opaque-item contributions use GPL-3.0-only, see COPYING.md.

No Ren'Py import, pickle runtime, Python compilation, execution or decompilation.
Only an active-slot Unicode instruction used exclusively by proven text fields
can change. All other instructions, object aliases and metadata stay verbatim.
"""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass, replace
from hashlib import sha256
import re
import struct
import unicodedata
import zlib

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit

from .compiled_graph import MAX_LITERAL, MAX_PICKLE, parse_graph, parse_framed

LEGACY_VARIANT = 'rpyc-6.16.5.525-unlocked-literals-v1'
RPC2_VARIANT = 'rpyc-6.99.12.4.2187-unlocked-literals-v1'
CANDIDATE_RPC2_VARIANT = 'rpyc-fault-6.99.13-observed-unlocked-literals-v1'
ADDED_LEGACY_VARIANT = 'rpyc-6.13.11.1715-unlocked-literals-v1'
KINDRED_PERCENT_VARIANT = 'rpyc-7.1.3.1092-unlocked-python-percent-v2'
KINDRED_SPEAKER_VARIANT = 'rpyc-7.1.3.1092-unlocked-python-percent-speakers-v3'
ZODIAC_START_VARIANT = 'rpyc-7.4.1.1270-unlocked-literals-menu-start-say-v2'
TRANSLATE_SAY_VARIANT = 'rpyc-8.3.0.24082114-py3-unlocked-translatesay-v3'
DIARY_VARIANT = 'rpyc-7.3.5.606-diary-ascii-mapping-v1'
SPRINGS_VARIANT = 'rpyc-8.3.4.24120703-translatesay-start-v1'
FRAMED_VARIANT = 'rpyc-8.5.x-unlocked-framed-v1'
ADDED_RPC2_VARIANTS = frozenset({
    FRAMED_VARIANT, SPRINGS_VARIANT, DIARY_VARIANT,
    TRANSLATE_SAY_VARIANT,
    ZODIAC_START_VARIANT,
    'rpyc-6.99.14.3.3347-unlocked-literals-v1',
    'rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2',
    'rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2',
    'rpyc-8.0.3.22090809-py3-unlocked-literals-menu-selfref-v2',
    'rpyc-8.1.3.23091805-py3-unlocked-literals-menu-selfref-v2',
    'rpyc-7.1.0.882-unlocked-literals-v1',
    'rpyc-7.1.1.929-unlocked-literals-v1',
    'rpyc-7.1.1.929-unlocked-english-percent-v2',
    'rpyc-7.1.3.1092-unlocked-literals-v1',
    KINDRED_PERCENT_VARIANT,
    KINDRED_SPEAKER_VARIANT,
    'rpyc-7.3.2.320-unlocked-literals-v1',
    'rpyc-7.3.5.606-unlocked-literals-v1',
    'rpyc-7.3.5.606-unlocked-literals-menu-selfref-v2',
    'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5',
    'rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4',
    'rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2',
    'rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3',
    'rpyc-8.3.0.24082114-py3-unlocked-literals-menu-selfref-v2',
    'rpyc-7.4.1.1270-unlocked-literals-v1',
    'rpyc-7.4.4.1439-unlocked-literals-menu-selfref-v2',
    'rpyc-7.4.4.1439-unlocked-literals-v1',
    'rpyc-7.5.3.22090809-py2-unlocked-literals-v1',
    'rpyc-8.0.3.22090809-py3-unlocked-literals-v1',
    'rpyc-8.3.0.24082114-py3-unlocked-literals-v1',
})
ADDED_VARIANTS = ADDED_RPC2_VARIANTS | {ADDED_LEGACY_VARIANT}
LEGACY_VARIANTS = frozenset({LEGACY_VARIANT, ADDED_LEGACY_VARIANT})
MAX_BYTES, MAX_UNITS = 64 * 1024**2, 100000
ASCII_INT_VARIANT = 'rpyc-7.4.1.1270-unlocked-literals-v1'
ASCII_INT_VARIANTS = frozenset({DIARY_VARIANT, ASCII_INT_VARIANT, ZODIAC_START_VARIANT, 'rpyc-7.4.4.1439-unlocked-literals-menu-selfref-v2', 'rpyc-7.4.4.1439-unlocked-literals-v1',
                                'rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2',
                                'rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2'})
_RPC2 = b'RENPY RPC2'
_NAME = re.compile(r'[A-Za-z_][A-Za-z_0-9]*\Z')
# The qualified legacy dialect uses this exact mapping substitution form.
# It is an opaque lexical token only: no variable lookup or expression runs.
_MAPPING_STRING = re.compile(r'%\([A-Za-z_][A-Za-z0-9_]{0,255}\)s')
_BLOCKS = {'Label': {'block'}, 'Init': {'block'}, 'While': {'block'},
           'If': {'entries'}, 'Menu': {'items'}, 'Translate': {'block'},
           'TranslateBlock': {'block'}}
_KNOWN_NODES = frozenset(_BLOCKS) | {'Say', 'TranslateString'}


def _fail(code, message, key=''):
    raise FormatError(code, message, key)


def _same(left, right):
    if type(left) is not type(right):
        return False
    if is_dataclass(left):
        return all(_same(getattr(left, item.name), getattr(right, item.name)) for item in fields(left))
    if isinstance(left, tuple):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return left == right


@dataclass(frozen=True)
class _Frame:
    variant: str
    slot: int
    payload: bytes
    inactive: bytes
    trailer: bytes


@dataclass(frozen=True)
class _Span:
    key: str
    node: int
    start: int
    stop: int
    controls: tuple | None
    editable: bool


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    variant: str
    slot: int
    spans: tuple
    symbolic_nodes: int
    operations: int


def _inflate(raw, legacy=False):
    try:
        reader = zlib.decompressobj()
        value = reader.decompress(raw, MAX_PICKLE + 1)
    except zlib.error:
        _fail('compression', 'RPYC requires standard zlib with a valid checksum')
    if len(value) > MAX_PICKLE or reader.unconsumed_tail:
        _fail('limit', 'RPYC decompressed data exceeds 64 MiB')
    if not reader.eof or len(reader.unused_data) != (16 if legacy else 0):
        _fail('compression', 'RPYC zlib requires exact EOF and the declared source-digest trailer')
    return value, reader.unused_data


def _frame(raw, variant):
    if type(raw) is not bytes or not 20 <= len(raw) <= MAX_BYTES:
        _fail('limit', 'RPYC requires bounded bytes up to 64 MiB')
    if variant in LEGACY_VARIANTS:
        if raw.startswith(_RPC2):
            _fail('variant', 'Legacy RPYC cannot silently select the RPC2 branch')
        payload, trailer = _inflate(raw, True)
        return _Frame(variant, 1, payload, b'', trailer)
    if not raw.startswith(_RPC2) or len(raw) < 62:
        _fail('variant', 'Selected RPYC dialect requires the Windows RPC2 signature')
    first, second, end = (struct.unpack_from('<III', raw, 10 + i * 12) for i in range(3))
    if (first[0] != 1 or second[0] != 2 or end != (0, 0, 0)
            or first[1] != 46 or first[2] == 0 or second[2] == 0
            or second[1] != first[1] + first[2]
            or second[1] + second[2] != len(raw) - 16):
        _fail('slot_layout', 'RPYC requires contiguous slots 1/2, zero terminator and 16-byte source digest')
    inactive = raw[first[1]:first[1] + first[2]]
    # Validate ordinary compression, without interpreting the inactive AST.
    _inflate(inactive)
    payload, _ = _inflate(raw[second[1]:second[1] + second[2]])
    return _Frame(variant, 2, payload, inactive, raw[-16:])


def _text_name(node):
    if node.kind == 'unicode':
        return node.value
    if node.kind == 'bytes':
        try:
            return node.value.decode('ascii', 'strict')
        except UnicodeError:
            return None
    return None


def _dictionary(graph, index, cache=None):
    if cache is not None and index in cache:
        return cache[index]
    node = graph.nodes[index]
    if node.kind != 'dict':
        return None
    values = {}
    for edge in range(0, len(node.children), 2):
        name = _text_name(graph.nodes[node.children[edge]])
        if name is None or name in values:
            if cache is not None:
                cache[index] = None
            return None
        values[name] = (node.children[edge + 1], edge + 1)
    if cache is not None:
        cache[index] = values
    return values


def _metadata(graph):
    root = graph.nodes[graph.root]
    if root.kind != 'tuple' or len(root.children) != 2:
        _fail('root_layout', 'RPYC requires a metadata/statements pair')
    metadata = _dictionary(graph, root.children[0])
    if metadata is None or not {'version', 'key'} <= set(metadata):
        _fail('root_layout', 'RPYC requires unique literal metadata keys')
    version = graph.nodes[metadata['version'][0]]
    if version.kind != 'int' or type(version.value) is not int or version.value != 5003000:
        _fail('script_version', 'RPYC script-version metadata is outside the selected 6.x dialect')
    if _text_name(graph.nodes[metadata['key'][0]]) != 'unlocked':
        _fail('locked', 'RPYC has a non-default lock marker; no lock operation is supported')
    if graph.nodes[root.children[1]].kind != 'list':
        _fail('root_layout', 'RPYC statements require a symbolic list')


def _controls(text, *, numeric_mapping=False, percent_s=False, english_percent=False, python_percent=False):
    """Preserve lexical tokens; never parse/evaluate an interpolation expression."""
    tokens, visible, pos = [], [], 0
    while pos < len(text):
        char = text[pos]
        if char == '\u200b':
            # Zero-width space is an explicit Unicode line-break opportunity.
            # Keep each occurrence as an ordered opaque token; other invisible
            # format/control characters remain unsupported.
            tokens.append(char)
            pos += 1
            continue
        if unicodedata.category(char).startswith('C') and char not in '\n\t':
            return None
        if char == '%':
            # Preserve documented %% and the observed Python 2 %(name)s
            # mapping substitution as opaque tokens, without interpolation.
            # Other substitutions and preceding backslashes remain read-only.
            if pos and text[pos - 1] == '\\':
                return None
            if text[pos:pos + 2] == '%%':
                tokens.append('%%')
                pos += 2
                continue
            if percent_s and text[pos:pos + 2] == '%s':
                tokens.append('%s')
                pos += 2
                continue
            if python_percent and text[pos:pos + 2] in ('%s', '%r', '%d', '%b', '%H', '%M'):
                tokens.append(text[pos:pos + 2])
                pos += 2
                continue
            # Exact observed conversion tokens are preserved as opaque bytes;
            # no formatting expression is evaluated by the editor.
            if english_percent and text[pos:pos + 2] in ('%s', '%r', '%d', '%m', '%Y', '%H', '%M'):
                tokens.append(text[pos:pos + 2])
                pos += 2
                continue
            if numeric_mapping:
                numeric = re.compile(r'%\([A-Za-z_][A-Za-z0-9_]{0,255}\)d').match(text, pos)
                if numeric:
                    tokens.append(numeric.group())
                    pos = numeric.end()
                    continue
            match = _MAPPING_STRING.match(text, pos)
            if match is None:
                return None
            tokens.append(match.group())
            pos = match.end()
            continue
        if char in '{[':
            if text[pos:pos + 2] == char * 2:
                stop = pos + 2
            elif char == '{':
                close = text.find('}', pos + 1)
                if close < 0 or close == pos + 1:
                    return None
                stop = close + 1
            else:
                depth, stop = 1, pos + 1
                while stop < len(text) and depth:
                    if text[stop] == '[':
                        depth += 1
                        if depth > 32:
                            return None
                    elif text[stop] == ']':
                        depth -= 1
                    stop += 1
                if depth or stop == pos + 2:
                    return None
            token = text[pos:stop]
            if any(unicodedata.category(value).startswith('C') for value in token):
                return None
            tokens.append(token)
            pos = stop
        else:
            visible.append(char)
            pos += 1
    return tuple(tokens), bool(''.join(visible).strip())


def _attributes(graph, index, dictionaries):
    node = graph.nodes[index]
    if node.state is None:
        return None
    state = graph.nodes[node.state]
    if (state.kind != 'tuple' or len(state.children) != 2
            or graph.nodes[state.children[0]].kind != 'none'):
        return None
    dictionary = state.children[1]
    attrs = _dictionary(graph, dictionary, dictionaries)
    if attrs is None:
        return None
    exclusive = (graph.incoming[node.state] == [(index, -1)]
                 and graph.incoming[dictionary] == [(node.state, 1)])
    return dictionary, attrs, exclusive


def _project(frame, graph, cancellation):
    _metadata(graph)
    reachable, pending = set(), [graph.root]
    while pending:
        cancellation.check()
        index = pending.pop()
        if index in reachable:
            continue
        reachable.add(index)
        node = graph.nodes[index]
        pending.extend(node.children)
        pending.extend(node.items)
        if node.state is not None:
            pending.append(node.state)
    candidates, blocked, diagnostics = defaultdict(list), set(), []
    dictionaries, menu_lists = {}, set()
    classified_attributes = set()
    known_nodes = _KNOWN_NODES - {'TranslateBlock'} if frame.variant in LEGACY_VARIANTS else _KNOWN_NODES
    say_kinds = {'Say'}
    if frame.variant in (TRANSLATE_SAY_VARIANT, FRAMED_VARIANT, SPRINGS_VARIANT):
        known_nodes = known_nodes | {'TranslateSay'}
        say_kinds.add('TranslateSay')
    # An opaque record may receive a complete text object/container, rather
    # than a direct scalar alias. Mark every descendant of such a use too.
    root = graph.nodes[graph.root]
    opaque = [root.children[0]]
    seen_blocks, seen_entries = set(), set()

    def known_statement(child):
        value = graph.nodes[child]
        return (value.kind == 'newobj' and not value.items_applied
                and graph.nodes[value.children[0]].value[0] == 'renpy.ast'
                and graph.nodes[value.children[0]].value[1] in known_nodes)

    def block(child, allow_none=False):
        value = graph.nodes[child]
        if allow_none and value.kind == 'none':
            return
        if value.kind != 'list':
            opaque.append(child)
        elif child not in seen_blocks:
            seen_blocks.add(child)
            opaque.extend(item for item in value.children if not known_statement(item))

    def conditional_entries(child):
        value = graph.nodes[child]
        if value.kind != 'list':
            opaque.append(child)
        elif child not in seen_entries:
            seen_entries.add(child)
            for row_id in value.children:
                row = graph.nodes[row_id]
                if row.kind != 'tuple' or len(row.children) != 2:
                    opaque.append(row_id)
                else:
                    opaque.append(row.children[0])
                    block(row.children[1])

    block(root.children[1])
    for index in range(len(graph.nodes)):
        if index not in reachable:
            continue
        cancellation.check()
        node = graph.nodes[index]
        if node.items_applied:
            # An opaque mutation taints the target, constructor, state and all
            # item descendants, including aliases to otherwise known text nodes.
            opaque.append(index)
            continue
        if node.kind == 'reduce':
            opaque.append(node.children[1])
            if node.state is not None:
                opaque.append(node.state)
        if node.kind != 'newobj':
            continue
        symbol, args = (graph.nodes[child] for child in node.children)
        opaque.append(node.children[1])
        attrs_data = _attributes(graph, index, dictionaries)
        if (symbol.value[0] != 'renpy.ast' or symbol.value[1] not in known_nodes
                or attrs_data is None or args.children):
            if node.state is not None:
                opaque.append(node.state)
        else:
            kind = symbol.value[1]
            context = kind, attrs_data[0]
            if context not in classified_attributes:
                classified_attributes.add(context)
                text_fields = {'what'} if kind in say_kinds else {'new'} if kind == 'TranslateString' else set()
                for name, (child, _) in attrs_data[1].items():
                    # A direct self-edge cannot introduce external reachability.
                    # Independent opaque paths still taint this menu normally.
                    if (frame.variant in ('rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4',
                                          'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5',
                                          'rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3',
                                          SPRINGS_VARIANT, DIARY_VARIANT, ZODIAC_START_VARIANT)
                            and name == 'statement_start'
                            and ((kind == 'Say' and child == index)
                                 or (kind == 'Menu' and known_statement(child)
                                     and graph.nodes[graph.nodes[child].children[0]].value == ('renpy.ast', 'Say')))):
                        continue
                    if (frame.variant in ('rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2',
                                          'rpyc-7.3.5.606-unlocked-literals-menu-selfref-v2',
                                          'rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4',
                                          'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5',
                                          'rpyc-7.4.4.1439-unlocked-literals-menu-selfref-v2',
                                          'rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2',
                                          'rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2',
                                          'rpyc-8.0.3.22090809-py3-unlocked-literals-menu-selfref-v2',
                                          'rpyc-8.1.3.23091805-py3-unlocked-literals-menu-selfref-v2',
                                          'rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3',
                                          'rpyc-8.3.0.24082114-py3-unlocked-literals-menu-selfref-v2',
                                          TRANSLATE_SAY_VARIANT, FRAMED_VARIANT, SPRINGS_VARIANT, DIARY_VARIANT,
                                          ZODIAC_START_VARIANT)
                            and kind == 'Menu' and name == 'statement_start' and child == index):
                        continue
                    if name in text_fields or kind == 'Menu' and name == 'items':
                        continue
                    if name == 'next':
                        if graph.nodes[child].kind != 'none' and not known_statement(child):
                            opaque.append(child)
                    elif name == 'block' and name in _BLOCKS.get(kind, ()):
                        block(child)
                    elif kind == 'If' and name == 'entries':
                        conditional_entries(child)
                    else:
                        opaque.append(child)
        if symbol.value[0] != 'renpy.ast' or symbol.value[1] not in say_kinds | {'Menu', 'TranslateString'}:
            continue
        if args.children or attrs_data is None:
            diagnostics.append(Diagnostic('opaque_record', 'Unqualified text-class construction/state retained', f'object-{index}', 'info'))
            continue
        dictionary, attrs, exclusive = attrs_data
        kind = symbol.value[1]
        fields_to_add = []
        if kind in say_kinds | {'TranslateString'}:
            name = 'what' if kind in say_kinds else 'new'
            if name in attrs:
                child, edge = attrs[name]
                speaker = None
                if kind in say_kinds and 'who' in attrs:
                    value = _text_name(graph.nodes[attrs['who'][0]])
                    # Preserve native identifiers exactly. The Kindred
                    # dialect admits Unicode identifiers without evaluation.
                    if value is not None and (frame.variant not in ADDED_VARIANTS or len(value) <= 256):
                        if _NAME.fullmatch(value) or (frame.variant == KINDRED_SPEAKER_VARIANT and value.isidentifier()):
                            speaker = value
                fields_to_add.append((child, dictionary, edge, speaker, exclusive))
        elif 'items' in attrs:
            items_id, items_edge = attrs['items']
            items = graph.nodes[items_id]
            if items.kind != 'list':
                diagnostics.append(Diagnostic('opaque_record', 'Unqualified menu-items shape retained', f'object-{index}', 'info'))
                continue
            if items_id in menu_lists:
                continue
            menu_lists.add(items_id)
            exclusive = exclusive and graph.incoming[items_id] == [(dictionary, items_edge)]
            for edge, row_id in enumerate(items.children):
                row = graph.nodes[row_id]
                if row.kind != 'tuple' or len(row.children) != 3:
                    opaque.append(row_id)
                    diagnostics.append(Diagnostic('opaque_record', 'Unqualified menu row retained', f'object-{index}', 'info'))
                    continue
                opaque.append(row.children[1])
                block(row.children[2], allow_none=True)
                fields_to_add.append((row.children[0], row_id, 0, None,
                                      exclusive and graph.incoming[row_id] == [(items_id, edge)]))
        for child, parent, edge, speaker, exclusive in fields_to_add:
            if graph.nodes[child].kind != 'unicode':
                diagnostics.append(Diagnostic('opaque_text', 'Text field is not a direct Unicode literal', f'object-{index}', 'info'))
                continue
            candidates[child].append((parent, edge, speaker))
            if not exclusive:
                blocked.add(child)
    unsafe = set()
    while opaque:
        cancellation.check()
        index = opaque.pop()
        if index in unsafe:
            continue
        unsafe.add(index)
        node = graph.nodes[index]
        opaque.extend(node.children)
        opaque.extend(node.items)
        if node.state is not None:
            opaque.append(node.state)
    units, spans = [], []
    for index, node in enumerate(graph.nodes):
        if index not in candidates:
            continue
        uses = candidates[index]
        cancellation.check()
        if not node.value:
            continue
        controls = _controls(node.value, numeric_mapping=frame.variant in (DIARY_VARIANT, FRAMED_VARIANT), percent_s=frame.variant in (DIARY_VARIANT, 'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5'), english_percent=frame.variant == 'rpyc-7.1.1.929-unlocked-english-percent-v2', python_percent=frame.variant in (KINDRED_PERCENT_VARIANT, KINDRED_SPEAKER_VARIANT))
        key = f'rpyc-slot-{frame.slot:02d}-literal-{index:06d}'
        if controls is not None and not controls[1]:
            diagnostics.append(Diagnostic('empty_literal', 'Blank/control-only text field retained without a unit', key, 'info'))
            continue
        claimed = {(parent, edge) for parent, edge, _ in uses}
        editable = (index not in blocked and index not in unsafe
                    and set(graph.incoming[index]) <= claimed and controls is not None)
        if not editable:
            diagnostics.append(Diagnostic('read_only_literal', 'Shared opaque use or unsupported control syntax; literal is read-only', key, 'info'))
        speakers = {speaker for _, _, speaker in uses}
        units.append(Unit(key=key, source=node.value, speaker=next(iter(speakers)) if len(speakers) == 1 else None, order=index))
        spans.append(_Span(key, index, node.start, node.stop, None if controls is None else controls[0], editable))
        if len(units) > MAX_UNITS:
            _fail('limit', 'RPYC exceeds 100000 projected literals')
    return tuple(units), tuple(spans), tuple(diagnostics)


class CompiledRpycLiterals:
    api_version = 1
    format_id = 'vn_renpy_container:rpyc'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str
                or config['variant'] not in {LEGACY_VARIANT, RPC2_VARIANT, CANDIDATE_RPC2_VARIANT} | ADDED_VARIANTS):
            _fail('config', 'Select an explicit qualified unlocked RPYC dialect')

    def parse(self, raw, config):
        self.validate_config(config)
        self.cancellation.check()
        frame = _frame(raw, config['variant'])
        if frame.variant == FRAMED_VARIANT:
            graph, _ = parse_framed(frame.payload, self.cancellation)
        else:
            graph = parse_graph(frame.payload, self.cancellation,
                            symbolic_items=frame.variant in ADDED_VARIANTS,
                            ascii_int=frame.variant in ASCII_INT_VARIANTS)
        units, spans, diagnostics = _project(frame, graph, self.cancellation)
        state = _Snapshot(sha256(raw).hexdigest(), frame.variant, frame.slot, spans, len(graph.nodes), graph.operations)
        return Document(self.format_id, raw, units, state, diagnostics)

    def metadata_summary(self, raw, config):
        document = self.parse(raw, config)
        readonly = sum(not span.editable for span in document.state.spans)
        return {'active_slot': document.state.slot, 'symbolic_nodes': document.state.symbolic_nodes,
                'operations': document.state.operations, 'readable_units': len(document.units),
                'editable_units': len(document.units) - readonly, 'readonly_units': readonly,
                'readonly_controls': sum(span.controls is None for span in document.state.spans),
                'readonly_aliases': sum(not span.editable and span.controls is not None for span in document.state.spans),
                'diagnostics': len(document.diagnostics)}

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            _fail('snapshot', 'RPYC requires its original bounded document')
        checked = self.parse(document.raw, config)
        if not _same(document, checked) or not isinstance(translations, Mapping):
            _fail('snapshot', 'RPYC document, units, private spans or configuration changed')
        known = {unit.key for unit in checked.units}
        if any(type(key) is not str or key not in known for key in translations):
            _fail('unknown_key', 'RPYC target requires a projected literal key')
        frame = _frame(checked.raw, checked.state.variant)
        replacements, expected, size = {}, [], len(frame.payload)
        for unit, span in zip(checked.units, checked.state.spans):
            self.cancellation.check()
            value = translations.get(unit.key, unit.source)
            if type(value) is not str or len(value) > MAX_LITERAL:
                _fail('text', 'RPYC targets require bounded Unicode text', unit.key)
            if value == unit.source:
                expected.append(unit)
                continue
            if not span.editable:
                _fail('read_only', 'RPYC literal has an opaque alias or unsupported controls', unit.key)
            value = ''.join(span.controls) if value == '' else value
            controls = _controls(value, numeric_mapping=frame.variant in (DIARY_VARIANT, FRAMED_VARIANT), percent_s=frame.variant in (DIARY_VARIANT, 'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5'), english_percent=frame.variant == 'rpyc-7.1.1.929-unlocked-english-percent-v2', python_percent=frame.variant in (KINDRED_PERCENT_VARIANT, KINDRED_SPEAKER_VARIANT))
            if controls is None or controls[0] != span.controls:
                _fail('control', 'RPYC targets must preserve every raw control token in order', unit.key)
            try:
                encoded = value.encode('utf-8', 'strict')
            except UnicodeError:
                _fail('text', 'RPYC targets require valid Unicode scalar values', unit.key)
            if len(encoded) > MAX_LITERAL:
                _fail('limit', 'RPYC replacement literal exceeds 1 MiB', unit.key)
            replacement = b'X' + struct.pack('<I', len(encoded)) + encoded
            size += len(replacement) - (span.stop - span.start)
            replacements[span.key] = replacement
            if controls[1]:
                expected.append(replace(unit, source=value))
        if size > MAX_PICKLE:
            _fail('limit', 'RPYC edited instruction stream exceeds 64 MiB')
        if not replacements:
            return checked.raw
        pieces, position = [], 0
        for span in checked.state.spans:
            self.cancellation.check()
            if span.key not in replacements:
                continue
            pieces.extend((frame.payload[position:span.start], replacements[span.key]))
            position = span.stop
        pieces.append(frame.payload[position:])
        payload = b''.join(pieces)
        if frame.variant == FRAMED_VARIANT:
            # Keep original boundaries. Only lengths of frames containing edits change.
            _, frames = parse_framed(frame.payload, self.cancellation)
            updated = bytearray(payload)
            changes = iter((s.start, len(replacements[s.key]) - (s.stop - s.start))
                           for s in checked.state.spans if s.key in replacements)
            change = next(changes, None)
            shift = 0
            for start, end in frames:
                while change and change[0] < start:
                    shift += change[1]
                    change = next(changes, None)
                offset = start + shift - 8
                length = end - start
                while change and change[0] < end:
                    shift += change[1]
                    length += change[1]
                    change = next(changes, None)
                struct.pack_into('<Q', updated, offset, length)
            payload = bytes(updated)
        active = zlib.compress(payload, 9)
        if frame.slot == 1:
            output = active + frame.trailer
        else:
            header = (_RPC2 + struct.pack('<III', 1, 46, len(frame.inactive))
                      + struct.pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12))
            output = header + frame.inactive + active + frame.trailer
        self.cancellation.check()
        if len(output) > MAX_BYTES:
            _fail('limit', 'RPYC edited file exceeds 64 MiB')
        verified = self.parse(output, {'variant': checked.state.variant})
        if not _same(verified.units, tuple(expected)):
            _fail('verification', 'RPYC text projection changed outside the requested literal fields')
        return output
