# SPDX-License-Identifier: GPL-3.0-only
"""Bounded plain-XML leaf editor; preserves every unedited source byte."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata
from xml.parsers import expat

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit

VARIANT = 'textscript-utf8-leaves-v1'
DISPLAY_VARIANT = 'textscript-utf8-display-leaves-v1'
MULTILINE_VARIANT = 'textscript-utf8-multiline-leaves-v1'
LEADING_TEXT_VARIANT = 'textscript-utf8-leading-text-v1'
SCENE_SYMBOL_VARIANT = 'textscript-utf8-scene-symbols-v1'
CREDIT_SYMBOL_VARIANT = 'textscript-utf8-credit-symbols-v1'
SCENE_SYMBOLS = re.compile(r'[\[\]<>^|]')
CREDIT_SYMBOLS = re.compile(r'[@<^~|]')
CREDIT_FIELDS = frozenset((name[:-1],name) for name in (
    'B1','C2','D1','D2','E2','H1','K2','L1','M2','N1','S1','S3','T2','U1','W1','ZZ1'))
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_.-]{0,99}\Z')
URL = re.compile(r'(?i)(?:https?://|www\.)')
MAX_BYTES, MAX_DEPTH, MAX_ELEMENTS, MAX_TEXT = 8 * 1024**2, 32, 100000, 100000
MAX_TEXT_FRAGMENTS, MAX_NODE_FRAGMENTS = 200000, 8192


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Span:
    key: str
    path: tuple
    start: int
    end: int
    unique: bool


@dataclass(frozen=True)
class Snapshot:
    digest: str
    spans: tuple


def safe_text(value):
    # These characters can be game-specific markup. The denylist is only a
    # conservative heuristic and does not prove the complete runtime grammar.
    return (type(value) is str and 0 < len(value) <= MAX_TEXT and value.strip()
            and not any(char in value for char in '[]\r\n<>{}%\\$@#|^~') and URL.search(value) is None
            and not any(unicodedata.category(ch) in ('Cc', 'Cf', 'Zl', 'Zp') for ch in value)
            and all((ord(ch) in (9, 10, 13) or 0x20 <= ord(ch) <= 0xD7FF
                     or 0xE000 <= ord(ch) <= 0xFFFD or 0x10000 <= ord(ch) <= 0x10FFFF)
                    for ch in value))


def editable_text(value, multiline, scene_symbols=False, *, credit_symbols=False):
    if type(value) is str:
        if scene_symbols:
            value = SCENE_SYMBOLS.sub('x', value)
        if credit_symbols:
            value = CREDIT_SYMBOLS.sub('x', value)
    return safe_text(value) or (
        multiline and type(value) is str and '\n' in value
        and safe_text(value.replace('\n', ' '))
    )


class TokyoDarkXml:
    api_version, format_id, version = 1, 'vn_tokyo_dark_xml:leaves', '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in (
            {'variant': VARIANT}, {'variant': DISPLAY_VARIANT}, {'variant': MULTILINE_VARIANT},
            {'variant': LEADING_TEXT_VARIANT},
            {'variant': SCENE_SYMBOL_VARIANT},
            {'variant': CREDIT_SYMBOL_VARIANT},
        ):
            fail('config', 'Select the exact plain textscript XML leaf variant')

    def parse(self, raw, config):
        self.validate_config(config)
        branches = ('levels',) if config['variant'] == VARIANT else ('levels', 'UI', 'KScredits')
        credit_variant = config['variant'] == CREDIT_SYMBOL_VARIANT
        scene_symbols = credit_variant or config['variant'] == SCENE_SYMBOL_VARIANT
        leading_text = scene_symbols or config['variant'] == LEADING_TEXT_VARIANT
        multiline = leading_text or config['variant'] == MULTILINE_VARIANT
        self.cancellation.check()
        if type(raw) is not bytes or not raw or len(raw) > MAX_BYTES:
            fail('limit', 'XML requires bounded nonempty bytes')
        try:
            raw.decode('utf-8-sig', 'strict')
        except UnicodeDecodeError:
            fail('encoding', 'XML requires UTF-8')
        parser = expat.ParserCreate('UTF-8')
        stack, nodes = [], []
        text_fragments = [0]

        def reject(*_):
            fail('xml_unsafe', 'DTD, entities, namespaces and processing instructions are not supported')

        def declaration(version, encoding, standalone):
            if version != '1.0' or (encoding is not None and encoding.lower() not in ('utf-8', 'utf8')):
                fail('encoding', 'Only XML 1.0 and UTF-8 declarations are supported')

        def start(name, attrs):
            self.cancellation.check()
            if (len(stack) >= MAX_DEPTH or len(nodes) >= MAX_ELEMENTS or attrs
                    or NAME.fullmatch(name) is None):
                fail('xml_shape', 'XML nesting, names or attributes exceed the admitted grammar')
            if not stack and (nodes or name != 'textscript'):
                fail('xml_shape', 'Expected a single textscript root')
            parent = stack[-1] if stack else None
            siblings = parent['counts'] if parent else Counter()
            siblings[name] += 1
            start_at = parser.CurrentByteIndex
            if parent:
                if not parent['children']:
                    parent['first_child'] = start_at
                parent['children'] += 1
            gt = raw.find(b'>', start_at)
            if gt < 0 or gt - start_at > 110:
                fail('xml_shape', 'Invalid element opening')
            node = {'name': name, 'ordinal': siblings[name], 'counts': Counter(),
                    'parent': parent, 'children': 0, 'start': gt + 1, 'selfclosing': raw[gt-1:gt] == b'/',
                    'text': [], 'text_length': 0, 'first_child': None, 'significant_tail': False}
            stack.append(node)
            nodes.append(node)

        def chars(value):
            if stack:
                text_fragments[0] += 1
                if text_fragments[0] % 256 == 0:
                    self.cancellation.check()
                node = stack[-1]
                if (text_fragments[0] > MAX_TEXT_FRAGMENTS or len(node['text']) >= MAX_NODE_FRAGMENTS
                        or node['text_length'] + len(value) > MAX_TEXT):
                    fail('limit', 'XML character data exceeds bounded text budget')
                node['text_length'] += len(value)
                if leading_text and node['children']:
                    if value.strip():
                        node['significant_tail'] = True
                else:
                    node['text'].append(value)

        def end(name):
            self.cancellation.check()
            if not stack or stack[-1]['name'] != name:
                fail('xml_shape', 'Unexpected closing element')
            node = stack.pop()
            node['end'] = parser.CurrentByteIndex

        parser.StartElementHandler, parser.EndElementHandler = start, end
        parser.CharacterDataHandler = chars
        parser.StartDoctypeDeclHandler = reject
        parser.EntityDeclHandler = reject
        parser.ExternalEntityRefHandler = reject
        parser.ProcessingInstructionHandler = reject
        parser.XmlDeclHandler = declaration
        try:
            parser.Parse(raw, True)
        except expat.ExpatError as error:
            raise FormatError('xml', 'Malformed or unsupported XML') from error
        if stack or not nodes:
            fail('xml_shape', 'Incomplete XML')
        units, spans = [], []
        for node in nodes:
            self.cancellation.check()
            if node['selfclosing'] or (node['children'] and (not leading_text or node['significant_tail'])):
                continue
            chain, parent = [], node
            while parent is not None:
                chain.append(parent)
                parent = parent['parent']
            chain.reverse()
            if len(chain) < 3 or chain[1]['name'] not in branches:
                continue
            value = ''.join(node['text'])
            end_at = node['first_child'] if node['children'] else node['end']
            original = raw[node['start']:end_at]
            # Comments, CDATA and embedded markup are never rewritten.
            credit_field = (credit_variant and len(chain) == 4 and chain[1]['name'] == 'KScredits'
                            and (chain[2]['name'],chain[3]['name']) in CREDIT_FIELDS and not node['children'])
            if b'<' in original or not editable_text(value, multiline, scene_symbols and chain[1]['name'] == 'levels',
                                                     credit_symbols=credit_field):
                continue
            path = tuple((part['name'], part['ordinal']) for part in chain)
            key = '/' + '/'.join(f'{name}[{ordinal}]' for name, ordinal in path)
            unique = all(part['parent'] is None or part['parent']['counts'][part['name']] == 1
                         for part in chain)
            spans.append(Span(key, path, node['start'], end_at, unique))
            units.append(Unit(key, value, order=len(units)))
        return Document(self.format_id, raw, tuple(units), Snapshot(sha256(raw).hexdigest(), tuple(spans)), ())

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Expected original XML document')
        checked = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.api_version != 1
                or document.units != checked.units or document.state != checked.state
                or document.diagnostics != checked.diagnostics or not isinstance(translations, Mapping)):
            fail('snapshot', 'XML snapshot changed')
        known = {unit.key: unit.source for unit in checked.units}
        if any(type(key) is not str or key not in known for key in translations):
            fail('unknown_key', 'Unknown XML translation key')
        changes = {}
        credit_variant = config['variant'] == CREDIT_SYMBOL_VARIANT
        multiline = credit_variant or config['variant'] in (MULTILINE_VARIANT, LEADING_TEXT_VARIANT, SCENE_SYMBOL_VARIANT)
        for span in checked.state.spans:
            self.cancellation.check()
            if span.key not in translations:
                continue
            value = translations[span.key]
            previous = known[span.key]
            scene_symbols = (credit_variant or config['variant'] == SCENE_SYMBOL_VARIANT) and span.path[1][0] == 'levels'
            credit_field = (credit_variant and len(span.path) == 4 and span.path[1][0] == 'KScredits'
                            and (span.path[2][0],span.path[3][0]) in CREDIT_FIELDS)
            if (not editable_text(value, multiline, scene_symbols, credit_symbols=credit_field)
                    or value.count('\n') != previous.count('\n')
                    or (credit_field and CREDIT_SYMBOLS.findall(value) != CREDIT_SYMBOLS.findall(previous))
                    or (scene_symbols and SCENE_SYMBOLS.findall(value) != SCENE_SYMBOLS.findall(previous))):
                fail('text', 'Translated XML text is blank, unsafe or has unsupported controls')
            if value == previous:
                continue
            parts = value.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').split('\n')
            # Reuse each original LF spelling, including XML character references
            # and the native CRLF sequence normalized by Expat when reading.
            original = document.raw[span.start:span.end]
            separators = re.findall(rb'\r\n?|\n|&#0*10;|&#x0*[aA];', original)
            if len(separators) != len(parts) - 1:
                fail('text', 'Native XML line break spelling differs')
            chunks = [parts[0].encode('utf-8')]
            for separator, part in zip(separators, parts[1:], strict=True):
                chunks.extend((separator, part.encode('utf-8')))
            changes[span.key] = b''.join(chunks)
        if not changes:
            return document.raw
        result, pos = bytearray(), 0
        for span in checked.state.spans:
            self.cancellation.check()
            result.extend(document.raw[pos:span.start]); result.extend(changes.get(span.key, document.raw[span.start:span.end])); pos = span.end
        result.extend(document.raw[pos:])
        if len(result) > MAX_BYTES:
            fail('limit', 'Translated XML exceeds the size bound')
        result = bytes(result)
        new = self.parse(result, config)
        if [(u.key, u.source) for u in new.units] != [(u.key, translations.get(u.key, u.source)) for u in checked.units]:
            fail('structure', 'Translated XML changed projected structure')
        return result


def unambiguous_matches(left, right):
    """Pair only full paths unique at every level; never match reordered duplicates."""
    def candidates(document):
        if type(document) is not Document or type(document.state) is not Snapshot:
            fail('snapshot', 'Matching requires parsed XML snapshots')
        return {tuple(name for name, _ in span.path): span.key for span in document.state.spans if span.unique}
    a, b = candidates(left), candidates(right)
    return tuple((a[key], b[key]) for key in sorted(a.keys() & b.keys()))
