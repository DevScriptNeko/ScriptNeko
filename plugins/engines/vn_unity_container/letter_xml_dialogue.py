"""Plain spoken lines in The Letter's Unity XML TextAssets.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import re
from xml.parsers import expat
from xml.sax.saxutils import escape

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import configuration, mapping
from .simple_textasset import MAX_SCRIPT, decode, encode
from .snapshot import same

FORMAT = 'vn_unity_container:letter-xml-dialogue'
VARIANT = 'letter-vnstagedata-spoken-v1'
MAX_ITEMS = 8192
MAX_LINE = 8192
ATTRIBUTE = re.compile(rb"""\s+([A-Za-z][A-Za-z0-9]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
TAG_END = re.compile(rb'\s*/?>')
ESCAPES = {'"': '&quot;', "'": '&apos;'}
CONTROL = re.compile(r'[\x00-\x1f\x7f<>{}\\]')


@dataclass(frozen=True)
class Span:
    key: str
    start: int
    end: int


def plain(value, limit=MAX_LINE):
    return (type(value) is str and 0 < len(value) <= limit
            and bool(value.strip()) and CONTROL.search(value) is None)


def reject_declaration(*_args):
    raise FormatError('xml', 'Scenario XML cannot contain DTDs or external entities')


def text_span(raw, offset):
    if raw[offset:offset + 7] != b'<VNItem':
        raise FormatError('xml', 'Scenario entry is missing its native start tag')
    cursor = offset + 7
    found = None
    while match := ATTRIBUTE.match(raw, cursor):
        cursor = match.end()
        if match[1] == b'vntext':
            found = match.span(2 if match[2] is not None else 3)
    if found is None or TAG_END.match(raw, cursor) is None:
        raise FormatError('xml', 'Scenario entry has an unsupported attribute layout')
    return found


class LetterXmlDialogue:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def item_text(self, attrs):
        if attrs.get('id') != '1':
            return None
        source, speaker = attrs.get('vntext'), attrs.get('name')
        if not plain(source) or not plain(speaker, 256):
            return None
        return source, speaker

    def valid_target(self, unit, value):
        return plain(value)

    def validate_config(self, config):
        try:
            cfg = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid scenario configuration') from error
        if dict(cfg) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the exact spoken-line XML variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return self._parse(raw)

    def _parse(self, raw):
        asset = decode(raw)
        body = asset.bom + asset.text.encode('utf8')
        parser = expat.ParserCreate('UTF-8')
        parser.StartDoctypeDeclHandler = reject_declaration
        parser.ExternalEntityRefHandler = reject_declaration
        path, units, spans = [], [], []
        count = 0

        def start(tag, attrs):
            nonlocal count
            if len(path) >= 24 or (not path and tag != 'VNStageData'):
                raise FormatError('xml', 'Unexpected scenario root or depth')
            path.append(tag)
            if path != ['VNStageData', 'items', 'VNItem']:
                return
            count += 1
            if count > MAX_ITEMS:
                raise FormatError('limit', 'Scenario item count exceeds bound')
            selected = self.item_text(attrs)
            if selected is None:
                return
            source, speaker = selected
            key = f'item-{count:06d}'
            first, last = text_span(body, parser.CurrentByteIndex)
            spans.append(Span(key, first, last))
            units.append(Unit(key, source, speaker=speaker, order=len(units)))

        parser.StartElementHandler = start
        parser.EndElementHandler = lambda _tag: path.pop()
        try:
            parser.Parse(body, True)
        except expat.ExpatError as error:
            raise FormatError('xml', 'Invalid scenario XML') from error
        return Document(self.format_id, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, MAX_ITEMS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid scenario replacement mapping') from error
        if type(document) is not Document:
            raise FormatError('snapshot', 'Invalid scenario document')
        baseline = self._parse(document.raw)
        if not same(document, baseline):
            raise FormatError('snapshot', 'Scenario differs from its original parse')
        units = {unit.key: unit for unit in baseline.units}
        if any(key not in units or not self.valid_target(units[key], value) for key, value in changes.items()):
            raise FormatError('literal', 'Only admitted spoken lines accept plain replacement text')
        replacements = {key: value for key, value in changes.items() if value != units[key].source}
        if not replacements:
            return baseline.raw

        asset = decode(baseline.raw)
        body = asset.bom + asset.text.encode('utf8')
        parts, cursor, size = [], len(asset.bom), len(body)
        try:
            for span in baseline.state:
                if span.key in replacements:
                    encoded = escape(replacements[span.key], ESCAPES).encode('utf8')
                    size += len(encoded) - (span.end - span.start)
                    if size > MAX_SCRIPT:
                        raise FormatError('limit', 'Edited scenario exceeds its byte budget')
                    parts.extend((body[cursor:span.start], encoded))
                    cursor = span.end
            parts.append(body[cursor:])
            result = encode(asset, b''.join(parts).decode('utf8'))
        except UnicodeError as error:
            raise FormatError('literal', 'Scenario replacement must be valid Unicode') from error
        fresh = self._parse(result)
        expected = [(u.key, replacements.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            raise FormatError('xml', 'Scenario edit changed its speaker or line mapping')
        return result
