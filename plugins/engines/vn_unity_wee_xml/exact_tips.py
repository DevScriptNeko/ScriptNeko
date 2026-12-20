# SPDX-License-Identifier: GPL-3.0-only
"""Exact WEE HD tooltip display spans with immutable native line escapes."""
from dataclasses import dataclass
import re
from xml.etree import ElementTree

from scriptneko.sdk import FormatError
from . import wee_xml
from .percent_rows import tokens
from .route_rows import WeeHdLocaleRows
from .textasset_v17 import decode, encode
def fragment(data):
    return ElementTree.fromstring(b'<literal>' + data + b'</literal>').text or ''


ESCAPE = re.compile(rb'\\[nr]')
ESCAPE_OR_LITERAL = re.compile(rb'\\[nr]|\\')
RAW_NAME = b'\x08\x00\x00\x00tipsdata'
SCRIPT = {'en': 'tipsdata', 'ja': 'tipsdata.tjs'}


@dataclass(frozen=True)
class TipSpan:
    start: int
    end: int
    text: str
    cents: int


@dataclass(frozen=True)
class Tip:
    row: str
    immutable: tuple[bytes, ...]
    spans: tuple[TipSpan, ...]


def canonical(text):
    if type(text) is str and bool(text) and text == text.strip(' \t') and bool(text.strip()):
        retained = tokens(text.replace('$', 'D'))
        if retained is not None:
            return retained, text.count('$')
    return None


def project(raw, *, episode3=False):
    normalized, witness, settings = WeeHdLocaleRows.normalize(raw)
    carrier = decode(normalized)
    routes = SCRIPT | {'fr': 'tipsdata'} if episode3 else SCRIPT
    if carrier.prefix != RAW_NAME or witness.locale not in routes:
        return ()
    xml = carrier.text.encode('utf8')
    parsed = ElementTree.fromstring(carrier.text)
    if parsed.attrib.get('script') != routes[witness.locale]:
        return ()
    selectors = {f'row-{index:06d}'
                 for index, node in enumerate(parsed.findall('row'), 1)
                 if node.attrib.get('line', '').endswith('|data') and not (node.findtext('character') or '').strip()}
    rows = wee_xml.parse(xml, settings['language'], admit=lambda text: '\\' in text)
    admitted = []
    for row in rows:
        if row.key not in selectors:
            continue
        content = xml[row.start:row.end]
        newlines = tuple((ESCAPE_OR_LITERAL if episode3 else ESCAPE).finditer(content))
        if not newlines:
            continue
        boundaries, cursor = [], 0
        for newline in newlines:
            boundaries.append((cursor, newline.start()))
            cursor = newline.end()
        boundaries.append((cursor, len(content)))
        skeleton, spans, cursor = [], [], 0
        for left, right in boundaries:
            part = content[left:right]
            if not part.strip():
                continue
            begin = left + len(part) - len(part.lstrip(b' \t'))
            end = left + len(part.rstrip(b' \t'))
            text = fragment(content[begin:end])
            check = canonical(text)
            if check is None:
                break
            skeleton.append(content[cursor:begin])
            spans.append(TipSpan(row.start+begin, row.start+end, text, check[1]))
            cursor = end
        else:
            skeleton.append(content[cursor:])
            assert spans
            admitted.append(Tip(row.key, tuple(skeleton), tuple(spans)))
    return tuple(admitted)


def render(raw, translations):
    original = decode(raw)
    xml = original.text.encode('utf8')
    rows = project(raw)
    if set(translations) - {(row.row, index) for row in rows for index in range(len(row.spans))}:
        raise FormatError('key', 'Only qualified WEE HD tip spans are editable')
    parts, cursor = [], 0
    for row in rows:
        for i, span in enumerate(row.spans):
            value = translations.get((row.row, i), span.text)
            if value == span.text:
                continue
            if canonical(value) != canonical(span.text):
                raise FormatError('controls', 'Preserve tip escapes and original quantitative markers')
            parts.extend((xml[cursor:span.start], value.replace('&', '&amp;').encode('utf8')))
            cursor = span.end
    if not parts:
        return raw
    parts.append(xml[cursor:])
    edited = encode(original, b''.join(parts).decode('utf8'))
    fresh = project(edited)
    if tuple((row.row, row.immutable, tuple(part.text for part in row.spans)) for row in fresh) != tuple(
            (row.row, row.immutable, tuple(translations.get((row.row, i), part.text) for i, part in enumerate(row.spans)))
            for row in rows):
        raise FormatError('projection', 'Tip replacement changed its immutable display controls')
    return edited
