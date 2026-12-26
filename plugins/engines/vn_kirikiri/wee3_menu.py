# SPDX-License-Identifier: GPL-3.0-only
"""Visible English KAGMenuItem labels in one reviewed WEE3 Override.tjs.

The enabled branch and four hidden items are fixed by the scanner's source
digest. Mask only the visible label before each shortcut. The full remaining
UTF-16LE source, including keys, whitespace and accelerators, is pinned.
"""
from collections.abc import Mapping
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit


MEMBER = 'main/Override.tjs'
CONFIG = {'variant': 'wee3-tjs-menu-en-v1'}
ARCHIVE = 'wee3-legacy-unprotected-pinned-iend-menu-v1'
LIMIT = 1024**2
_TEMPLATE = '30c29c1e1ba02bc8606d290d53f3a50873a9576defb87384d7ef8fe161181a8c'
_LINES = (259, 261, 262, 264, 266, 269, 283, 284, 286, 291, 293, 300, 302, 307)
_ITEM = re.compile(r'\bthis\.(\w{1,80}) += new KAGMenuItem\(this, "([^"\\()\r\n]{1,120}?) ?\((?:&[A-Z]|F\d)\) *"')


def _literal(value):
    if (type(value) is not str or not 0 < len(value) <= 120 or value != value.strip()
            or not value.isprintable() or not any(c.isalnum() for c in value)
            or any(c in value for c in '"\\()&%$@{}[]\x60;')):
        raise FormatError('literal', 'Enter one printable WEE3 menu label without code or a shortcut')


def parse(raw, format_id):
    if type(raw) is not bytes or len(raw) > LIMIT or not raw.startswith(b'\xff\xfe'):
        raise FormatError('variant', 'Expected the reviewed WEE3 UTF-16LE menu')
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid UTF-16LE menu') from exc
    if '\0' in text:
        raise FormatError('literal', 'Unexpected NUL in WEE3 menu')
    spans, units, keys = [], [], set()
    offset = 0
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        if number in _LINES:
            item = _ITEM.search(line)
            if item is None or item[1] in keys:
                raise FormatError('structure', 'Unexpected WEE3 menu row')
            _literal(item[2])
            keys.add(item[1])
            key = 'menu.en.' + item[1]
            units.append(Unit(key, item[2], order=len(units)))
            spans.append((key, offset + item.start(2), offset + item.end(2)))
        offset += len(line)
        if number == _LINES[-1]:
            break
    masked = text
    for _, start, end in reversed(spans):
        masked = masked[:start] + '\0' + masked[end:]
    if len(units) != len(_LINES) or sha256(masked.encode('utf-16-le')).hexdigest() != _TEMPLATE:
        raise FormatError('verification', 'WEE3 menu contains unsupported code, controls or hidden labels')
    return Document(format_id, raw, tuple(units), tuple(spans))


def render(document, translations, format_id):
    if type(document) is not Document or not isinstance(translations, Mapping):
        raise FormatError('contract', 'Expected a WEE3 menu document and text mapping')
    original = parse(document.raw, format_id)
    if document != original or document.state != original.state:
        raise FormatError('snapshot', 'WEE3 menu projection changed')
    expected = {unit.key: unit.source for unit in original.units}
    edits = dict(translations)
    if edits.keys() - expected.keys():
        raise FormatError('key', 'Unknown WEE3 menu label')
    text = original.raw[2:].decode('utf-16-le')
    for key, start, end in reversed(original.state):
        if key in edits:
            _literal(edits[key])
            text = text[:start] + edits[key] + text[end:]
    result = b'\xff\xfe' + text.encode('utf-16-le')
    fresh = parse(result, format_id)
    if {u.key: u.source for u in fresh.units} != expected | edits:
        raise FormatError('verification', 'WEE3 menu labels changed on readback')
    return result
