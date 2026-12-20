# SPDX-License-Identifier: GPL-3.0-only
"""Source-preserving Translation XML spans for Love, Money, Rock'n'Roll."""
from dataclasses import dataclass
import re
from xml.parsers import expat
from xml.sax.saxutils import escape

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import mapping
from .letter_xml_dialogue import reject_declaration
from .simple_textasset import decode, encode
from .snapshot import same


FORMAT = 'vn_unity_container:love-money-ui-en'
VARIANT = 'love-money-ui-translation-xml-en-v1'
START = re.compile(rb"""<string\s+name\s*=\s*("[^"]*"|'[^']*')\s*(/?)>""")
TOKEN = re.compile(rb'<!\[CDATA\[(.*?)\]\]>|<!--.*?-->|</?(?:br|b|em)\s*/?>', re.DOTALL)
KEY = re.compile(r'[A-Za-z0-9_./ -]{1,160}')
CONTROL = re.compile(r'<[^<>\r\n]*>|\$[A-Za-z_][A-Za-z0-9_]*|\\.|[<>{}\[\]\r\n\t]')
ENTITY = re.compile(r'&(#(?:[0-9]+|x[0-9A-Fa-f]+)|amp|apos|quot|lt|gt);')
NAMED = {'amp': '&', 'apos': "'", 'quot': '"', 'lt': '<', 'gt': '>'}
RICH_TAG = re.compile(r'<[^<>]+>')
MAX_FIELDS = 4096
MAX_VALUE = 65536


@dataclass(frozen=True)
class Span:
    key: str
    start: int
    stop: int
    cdata: bool


def bad(message):
    raise FormatError('xml', message)


def xml_text(raw):
    def substitute(match):
        name = match[1]
        if name.startswith('#x'):
            return chr(int(name[2:], 16))
        if name.startswith('#'):
            return chr(int(name[1:]))
        return NAMED[name]

    return ENTITY.sub(substitute, raw.decode('utf8'))


def pieces(body, start, stop):
    offset = start
    for token in TOKEN.finditer(body, start, stop):
        if offset < token.start():
            yield offset, token.start(), False
        if token[1] is not None:
            yield *token.span(1), True
        offset = token.end()
    if offset < stop:
        yield offset, stop, False


def parse(raw, *, source_locale="en", use_default=True):
    native = decode(raw)
    body = native.text.encode('utf8')
    parser = expat.ParserCreate('UTF-8')
    parser.StartDoctypeDeclHandler = reject_declaration
    parser.ExternalEntityRefHandler = reject_declaration
    stack = []
    current = None
    fields = {}

    def start(tag, attrs):
        nonlocal current
        parent = tuple(node[0] for node in stack)
        if not parent and (tag != 'translation' or attrs):
            bad('Unexpected native translation root')
        if parent == ('translation',) and tag == 'lang':
            if set(attrs) != {'name'} or not KEY.fullmatch(attrs['name']):
                bad('Unexpected native locale identifier')
        elif tag == 'string' and parent in (('translation',), ('translation', 'lang')):
            key = attrs.get('name', '')
            match = START.match(body, parser.CurrentByteIndex)
            if set(attrs) != {'name'} or not KEY.fullmatch(key) or match is None:
                bad('Unexpected native string identifier or tag')
            locale = stack[-1][1]['name'] if len(parent) == 2 else 'default'
            identity = (locale, key)
            if identity in fields or len(fields) >= MAX_FIELDS:
                bad('Repeated or too many native translation identifiers')
            current = identity, match.end(), bool(match[2])
        elif parent and not (current and tag in ('br', 'b', 'em') and not attrs and len(parent) <= 5):
            bad('Unexpected native translation element')
        stack.append((tag, attrs))

    def end(tag):
        nonlocal current
        stack.pop()
        if tag != 'string':
            return
        identity, start_offset, empty = current
        fields[identity] = (start_offset, start_offset if empty else parser.CurrentByteIndex)
        current = None

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(body, True)
    except expat.ExpatError as error:
        raise FormatError('xml', 'Invalid native translation XML') from error
    explicit = {key for locale, key in fields if locale == source_locale}
    spans, units = [], []
    for (locale, key), (start_offset, stop_offset) in fields.items():
        if not (locale == source_locale or use_default and locale == 'default' and key not in explicit):
            continue
        for ordinal, (left, right, cdata) in enumerate(pieces(body, start_offset, stop_offset)):
            lexical = body[left:right]
            if not cdata and b'<' in lexical:
                bad('Unrecognized inline native XML markup')
            value = lexical.decode('utf8') if cdata else xml_text(lexical)
            if not RICH_TAG.sub('', value).strip():
                continue
            identity = f'{locale}:{key}:{ordinal:03}'
            spans.append(Span(identity, left, right, cdata))
            units.append(Unit(identity, value, order=len(units)))
    return Document(FORMAT, raw, tuple(units), tuple(spans))


def render_native(document, changes, *, source_locale="en", use_default=True):
    units = {unit.key: unit.source for unit in document.units}
    for key, target in changes.items():
        original = units.get(key)
        if (original is None or type(target) is not str or not target.strip() or len(target) > MAX_VALUE
                or CONTROL.findall(original) != CONTROL.findall(target) or ']]>' in target
                or any(ord(c) < 32 and c not in '\t\r\n' for c in target)):
            bad('Keep the native control text and field structure')
    native = decode(document.raw)
    body = native.text.encode('utf8')
    cursor = 0
    output = []
    for span in document.state:
        target = changes.get(span.key, units[span.key])
        if target == units[span.key]:
            continue
        encoded = (target if span.cdata else escape(target)).encode('utf8')
        output.extend((body[cursor:span.start], encoded))
        cursor = span.stop
    if not output:
        return native.raw
    raw = encode(native, b''.join((*output, body[cursor:])).decode('utf8'))
    fresh = parse(raw, source_locale=source_locale, use_default=use_default)
    if [(u.key, u.source) for u in fresh.units] != [(u.key, changes.get(u.key, u.source)) for u in document.units]:
        bad('Native translation export changed field identities')
    return raw


def verify_replacement(original, replacement):
    source, fresh = parse(original), parse(replacement)
    if tuple(u.key for u in source.units) != tuple(u.key for u in fresh.units):
        bad('Native translation edit changed field identities')
    changed = {after.key: after.source for before, after in zip(source.units, fresh.units, strict=True)
               if before.source != after.source}
    if render_native(source, changed) != replacement:
        bad('Native translation edit changed bytes outside the exposed English spans')


class LoveMoneyUI:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if dict(config) != {'variant': VARIANT}:
            bad('Select the exact native English UI variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        original = parse(document.raw)
        if not same(document, original):
            bad('Native translation snapshot changed')
        return render_native(original, mapping(translations, MAX_FIELDS))
