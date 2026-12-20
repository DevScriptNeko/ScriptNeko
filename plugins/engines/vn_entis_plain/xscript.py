# SPDX-License-Identifier: GPL-3.0-only
"""Literal multilingual Study Steady XScript message attributes."""
from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_entis_plain:xscript'
VARIANT = 'entis-study-steady-message-attrs-v1'
LIMIT = 8 * 1024**2
LANGUAGES = frozenset(('EN', 'JA', 'ZHTW'))
KEYS = frozenset(('@l', 'char', 'flags', 'index', 'line', 'name_EN', 'name_JA', 'name_ZHTW',
                  'text_EN', 'text_JA', 'text_ZHTW', 'timeout', 'voices'))
MENU_KEYS = frozenset(('goto', 'text', 'text_EN', 'text_JA', 'text_ZHTW'))
TOKEN = re.compile(r'<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|'
                   r'^[ \t]*<(?P<kind>msg|menu)(?P<fields>(?:[ \t\r\n]+[@A-Za-z_]+="[^"\r\n]*")+)[ \t\r\n]*/>[ \t]*(?=\r?$)',
                   re.M)
ATTRIBUTE = re.compile(r'([@A-Za-z_]+)="([^"\r\n]*)"')
ENTITY = re.compile(r'&(?:amp|quot|apos|lt|gt|#[0-9]{1,7}|#x[0-9A-Fa-f]{1,6});')
NAMED = {'&amp;': '&', '&quot;': '"', '&apos;': "'", '&lt;': '<', '&gt;': '>'}
MARK = '[[ENTIS:BS]]'
ESCAPES = re.compile(r'\[\[ENTIS:BS\]\]|\\(?:x[0-9a-fA-F]{0,4}|[^\r\n])')
XML = re.compile(r'^<\?xml version="1\.0" encoding="utf-8"\?>\r?\n[ \t]*<xscript\b')
REPLACEMENT = {'&': '&amp;', '"': '&quot;', '<': '&lt;', '>': '&gt;', ' ': '&#32;'}


def fail(code, message):
    raise FormatError(code, message)


def language(config):
    if (not isinstance(config, Mapping) or set(config) != {'variant', 'language'}
            or config['variant'] != VARIANT or config['language'] not in LANGUAGES):
        fail('config', 'Select a qualified Study Steady XScript source locale')
    return config['language']


def entity(match):
    token = match[0]
    if token in NAMED:
        return NAMED[token]
    raw = token[2:-1]
    value = int(raw[1:], 16) if raw.startswith('x') else int(raw)
    if value == 8:
        return MARK
    if value < 32 or 0xd800 <= value <= 0xdfff or value > 0x10ffff:
        fail('control', 'XScript message contains an unsupported native character entity')
    return chr(value)


def unescape(raw):
    if '&' in ENTITY.sub('', raw) or MARK in raw:
        fail('entity', 'XScript message contains an unknown entity or reserved marker')
    return ENTITY.sub(entity, raw)


def is_plain(text):
    return (bool(text.strip()) and len(text) <= 16384
            and not any(ord(ch) < 32 or ch in '\x7f\x85\u2028\u2029' for ch in text))


def escape(text):
    encoded = ''.join(REPLACEMENT.get(ch, ch) for ch in text)
    return encoded.replace(MARK, '&#8;')


class StudyXScript:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(value):
        language(value)

    def parse(self, raw, value):
        selected = language(value)
        if type(raw) is not bytes or not 1 <= len(raw) <= LIMIT:
            fail('limit', 'XScript member exceeds its native byte bound')
        try:
            text = raw.decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'XScript requires strict UTF-8') from error
        if XML.match(text) is None or not text.rstrip().endswith('</xscript>'):
            fail('layout', 'XScript lacks the qualified native UTF-8 scene envelope')
        units, spans = [], []
        ordinal = 0
        for match in TOKEN.finditer(text):
            if match['fields'] is None:
                continue
            ordinal += 1
            attributes = tuple(ATTRIBUTE.finditer(text, *match.span('fields')))
            attr = {m[1]: m for m in attributes}
            is_message = match['kind'] == 'msg'
            if len(attr) != len(attributes) or attr.keys() != (KEYS if is_message else MENU_KEYS):
                fail('layout', 'XScript message does not match the witnessed attribute schema')
            field = attr['text_' + selected]
            body = unescape(field[2])
            if not is_plain(body):
                continue
            speaker = unescape(attr['name_' + selected][2]) if is_message else ''
            units.append(Unit(f'msg-{ordinal:06d}', body, speaker=speaker if is_plain(speaker) else None,
                              order=len(units)))
            spans.append(field.span(2))
        return Document(ID, raw, tuple(units), tuple(spans))

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'XScript rebuild requires a source snapshot and replacement mapping')
        baseline = self.parse(document.raw, value)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'XScript source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'XScript replacement references an unknown message')
        source = baseline.raw.decode('utf-8')
        fragments, prior = [], 0
        for unit, (start, stop) in zip(baseline.units, baseline.state, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if (type(target) is not str or not is_plain(target)
                    or ESCAPES.findall(target) != ESCAPES.findall(unit.source)):
                fail('literal', 'XScript target must keep the original inline control sequences')
            fragments.extend((source[prior:start], escape(target)))
            prior = stop
        if not fragments:
            return baseline.raw
        fragments.append(source[prior:])
        try:
            result = ''.join(fragments).encode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'XScript target cannot be encoded as UTF-8') from error
        fresh = self.parse(result, value)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'XScript readback differs in text or speaker mapping')
        return result


