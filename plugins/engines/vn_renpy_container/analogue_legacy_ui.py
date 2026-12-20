"""Exact Analogue screen text projection over inert legacy RPYC records."""
# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import dataclass
from hashlib import sha256
from struct import pack
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .analogue_message_pages import message_frame
from .compiled import _controls, _metadata, _same, _text_name
from .compiled_editable import configuration, fields, targets
from .compiled_graph import parse_graph
from .compiled_ui import attrs, symbol


FORMAT = 'vn_renpy_container:analogue-legacy-ui'
VARIANT = 'analogue-legacy-screen-text-v1'
MAX_TARGET_LENGTH = 4096
MAX_TARGET_BYTES = 65536
MARKER = b'\x00ScriptNeko legacy ui field\x00'
SIGNATURES = {
    '1d4b6986fdb72030e4114054926d34e169ef4d32dd657e12d19e35b229545f0a': (5, 21),
    '2e44d0a709e595c700b805af2a69ce69a5df1d0d036e66b53494fe646bada0b9': (45, 85),
}


@dataclass(frozen=True, slots=True)
class Span:
    key: str
    source: str
    start: int
    stop: int
    kind: str
    ascii_only: bool = False


def require(condition, message):
    if not condition:
        raise FormatError('layout', message)


def python_symbol(graph, index):
    node = graph.nodes[index]
    if node.kind == 'reduce' and len(node.children) == 2:
        return graph.nodes[node.children[0]].value
    return None


def ui_text_call(graph, index):
    owner = attrs(graph, index)
    function = owner['func'][0]
    if python_symbol(graph, function) != ('_ast', 'Attribute'):
        return None
    values = attrs(graph, function)
    name = values['value'][0]
    if (_text_name(graph.nodes[values['attr'][0]]) != 'text'
            or python_symbol(graph, name) != ('_ast', 'Name')
            or _text_name(graph.nodes[attrs(graph, name)['id'][0]]) != 'ui'):
        return None
    return owner['args'][0]


def screen_module(graph, screen, seen):
    properties = attrs(graph, screen)
    name = _text_name(graph.nodes[properties['name'][0]])
    require(type(name) is str and name.isascii() and name.isidentifier() and len(name) <= 128
            and name not in seen, 'Invalid native screen identity')
    seen.add(name)
    (owner, edge), = graph.incoming[screen]
    require(graph.nodes[owner].kind == 'dict' and edge == 3, 'Unsupported native screen owner')
    code = properties['code'][0]
    require(symbol(graph, code) == ('renpy.ast', 'PyCode') and len(graph.incoming[code]) == 1,
            'Unsupported native screen code object')
    state = graph.nodes[code].state
    require(graph.incoming[state] == [(code, -1)] and graph.nodes[state].kind == 'tuple'
            and len(graph.nodes[state].children) == 4, 'Unsupported native screen code state')
    module = graph.nodes[state].children[1]
    require(python_symbol(graph, module) == ('_ast', 'Module') and graph.incoming[module] == [(state, 1)],
            'Unsupported native screen module')
    return name, module


def direct_span(graph, payload, call, positional, key):
    args = graph.nodes[positional].children
    if not args or python_symbol(graph, args[0]) != ('_ast', 'Str'):
        return None
    leaf = attrs(graph, args[0])['s'][0]
    value = graph.nodes[leaf]
    text = _text_name(value)
    if text is None or payload[value.start:value.start + 1] not in (b'X', b'T', b'U'):
        return None
    controls = _controls(text)
    if controls is None or not controls[1] or any(len(graph.incoming[i]) != 1 for i in (call, positional, args[0], leaf)):
        return None
    return Span(key, text, value.start, value.stop, value.kind)


def additive_span(graph, payload, call, positional, key):
    args = graph.nodes[positional].children
    require(args and len(graph.incoming[call]) == len(graph.incoming[positional]) == 1,
            'Expected an exclusive additive UI call')
    pending, matches = [args[0]], []
    while pending:
        item = pending.pop()
        if len(graph.incoming[item]) != 1:
            continue
        kind = python_symbol(graph, item)
        if kind == ('_ast', 'BinOp'):
            node = attrs(graph, item)
            if python_symbol(graph, node['op'][0]) == ('_ast', 'Add'):
                pending.extend((node['right'][0], node['left'][0]))
        elif kind == ('_ast', 'Str'):
            leaf = attrs(graph, item)['s'][0]
            token = graph.nodes[leaf]
            source = _text_name(token)
            if (token.kind == 'bytes' and source and source.isascii()
                    and payload[token.start:token.start + 1] in (b'T', b'U')
                    and len(graph.incoming[leaf]) == 1):
                controls = _controls(source)
                if controls and controls[1] and any(character.isalpha() for character in source):
                    matches.append(Span(key, source, token.start, token.stop, token.kind, ascii_only=True))
    require(len(matches) == 1, 'Expected exactly one exclusive ASCII additive UI operand')
    return matches[0]


def scan(raw, cancellation, additive_sites=frozenset()):
    payload, trailer = message_frame(raw)
    graph = parse_graph(payload, cancellation, symbolic_items=True)
    _metadata(graph)
    names, spans, additions = set(), [], []
    for screen in range(len(graph.nodes)):
        cancellation.check()
        if symbol(graph, screen) != ('renpy.screenlang', 'ScreenLangScreen'):
            continue
        name, module = screen_module(graph, screen, names)
        pending, seen, calls = [module], set(), 0
        while pending:
            cancellation.check()
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            node = graph.nodes[current]
            if node.state is not None:
                pending.append(node.state)
            pending.extend(reversed(node.children))
            if python_symbol(graph, current) != ('_ast', 'Call'):
                continue
            positional = ui_text_call(graph, current)
            if positional is None:
                continue
            calls += 1
            span = direct_span(graph, payload, current, positional, f'screen-{name}-{calls}')
            if span is not None:
                spans.append(span)
            elif (name, calls) in additive_sites:
                additions.append(additive_span(graph, payload, current, positional,
                                               f'screen-{name}-{calls}-additive'))
    return payload, trailer, tuple(spans + additions), len(names)


def signature(payload, trailer, spans):
    hasher = sha256(b'analogue-rpyc-screen-structure-v1\0')
    last = 0
    for span in sorted(spans, key=lambda item: item.start):
        require(last <= span.start < span.stop <= len(payload), 'Analogue screen literal spans overlap')
        unchanged = payload[last:span.start]
        hasher.update(pack('<I', len(unchanged)))
        hasher.update(unchanged)
        hasher.update(MARKER)
        last = span.stop
    hasher.update(payload[last:])
    hasher.update(trailer)
    return hasher.hexdigest()


class AnalogueLegacyUiText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    variant = VARIANT
    additive_sites = frozenset()
    signatures = SIGNATURES

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if configuration(config)['variant'] != self.variant:
            raise FormatError('config', 'Select the Analogue legacy UI variant')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            payload, trailer, spans, screens = scan(raw, self.cancellation, self.additive_sites)
            fingerprint = signature(payload, trailer, spans)
        except FormatError:
            raise
        except (IndexError, KeyError, TypeError, ValueError) as error:
            raise FormatError('layout', 'Analogue screen graph differs from the qualified layout') from error
        require(self.signatures.get(fingerprint) == (screens, len(spans)), 'Analogue screen structural signature differs')
        units = tuple(Unit(span.key, span.source, order=i) for i, span in enumerate(spans))
        return Document(self.format_id, raw, units, (fingerprint, spans))

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot', 'Expected the original Analogue UI document')
        values = fields(document, {'format_id', 'raw', 'units', 'state', 'diagnostics', 'api_version'})
        config = configuration(config)
        before = self.parse(values['raw'], config)

        def validate_snapshot():
            try:
                same = _same(before, document)
            except AttributeError as error:
                raise FormatError('snapshot', 'Analogue UI document fields are incomplete') from error
            if not same:
                raise FormatError('snapshot', 'Analogue UI document differs from its native baseline')

        validate_snapshot()
        spans = before.state[1]
        known = {span.key: span for span in spans}
        admitted = targets(translations, known)
        validate_snapshot()
        edits = {}
        size = 0
        for key, text in admitted.items():
            self.cancellation.check()
            span = known[key]
            if text == span.source:
                continue
            if not 0 < len(text) <= MAX_TARGET_LENGTH:
                raise FormatError('target', 'Expected a bounded Analogue UI replacement', key)
            controls = _controls(text)
            if not controls or not controls[1] or controls[0] != _controls(span.source)[0]:
                raise FormatError('control', 'Analogue UI replacement changes native controls', key)
            if span.ascii_only:
                source = span.source
                if not text.isascii() or not any(character.isalpha() for character in text):
                    raise FormatError('target', 'Analogue additive UI requires an ASCII text operand', key)
                if (text[:len(text) - len(text.lstrip())] != source[:len(source) - len(source.lstrip())]
                        or text[len(text.rstrip()):] != source[len(source.rstrip()):]):
                    raise FormatError('target', 'Analogue additive UI must retain adjoining whitespace', key)
            decoded = text.encode('utf8')
            size += len(decoded)
            if size > MAX_TARGET_BYTES:
                raise FormatError('limit', 'Analogue UI targets exceed the total byte limit')
            # Native Text converts its argument to Unicode. Non-ASCII Python 2
            # byte strings cannot safely rely on that default conversion.
            opcode = b'X' if span.kind == 'unicode' or not text.isascii() else b'T'
            edits[key] = opcode + pack('<I', len(decoded)) + decoded
        if not edits:
            return before.raw
        payload, trailer = message_frame(before.raw)
        chunks = []
        cursor = 0
        for span in sorted(spans, key=lambda item: item.start):
            if (encoded := edits.get(span.key)) is not None:
                chunks.extend((payload[cursor:span.start], encoded))
                cursor = span.stop
        chunks.append(payload[cursor:])
        output = zlib.compress(b''.join(chunks), 9) + trailer
        fresh = self.parse(output, config)
        expected = [(unit.key, admitted.get(unit.key, unit.source)) for unit in before.units]
        require(before.state[0] == fresh.state[0] and [(unit.key, unit.source) for unit in fresh.units] == expected,
                'Analogue UI edit failed fresh structural verification')
        return output


class AnalogueLegacyAdditiveUiText(AnalogueLegacyUiText):
    format_id = 'vn_renpy_container:analogue-legacy-additive-ui'
    variant = 'analogue-legacy-screen-text-additive-v2'
    additive_sites = frozenset({('messages', 6), ('messages_overlay', 6), ('main_screen', 1), ('file_picker', 6)})
    signatures = {
        '431733218ff834c5cc6c5315c06098413b8a133c5d46c89d8b23c886d10c0006': (45, 89),
    }
