"""WILL's observed contextual PO dialect, retaining every non-target field.

The native reader accepts unescaped inner quotes. This is deliberately not a
general gettext implementation. SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import json
import re

from scriptneko.sdk import Document, Unit, FormatError, Diagnostic
from .simple_textasset import decode, encode, MAX_SCRIPT
from .snapshot import same
from .freeze import configuration, mapping

VARIANT = 'will-2017-contextual-po-english-v1'
PROJECTION = b'SN-WILL-ROLES-1\0'
MAX_BODY = 4 * MAX_SCRIPT
KEY = re.compile(r'[A-Za-z0-9_./?-]{1,200}')
ROLE = re.compile(r'[a-z][a-z0-9_]{0,31}')
CONTROL = re.compile(r'\[[^\[\]\r\n]{0,1024}\]|<[^<>\r\n]{0,1024}>|\{[^{}\r\n]{0,1024}\}|%[0-9]*\$?[sdf]')


def fail(code, message):
    raise FormatError(code, message)


def unquote(value):
    first, last = value.find('"'), value.rfind('"')
    if first < 0 or last <= first or value[last + 1:].strip():
        fail('po', 'Unbounded native PO quoted field')
    body = value[first + 1:last]
    # Corpus uses only backslash-n. Admit the remaining conventional escapes
    # explicitly; reject unknown escape functions rather than guessing.
    output, offset = [], 0
    escapes = {'n': '\n', 'r': '\r', 't': '\t', '"': '"', '\\': '\\'}
    while offset < len(body):
        char = body[offset]
        if char == '\\':
            offset += 1
            if offset >= len(body) or body[offset] not in escapes:
                fail('escape', 'Unknown native PO escape remains opaque')
            char = escapes[body[offset]]
        output.append(char)
        offset += 1
    return ''.join(output)


def quote(value):
    if type(value) is not str or len(value) > 65536 or any(ord(c) < 32 and c not in '\r\n\t' for c in value):
        fail('text', 'Invalid bounded PO target')
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('\r', '\\r').replace('\n', '\\n').replace('\t', '\\t') + '"'


@dataclass(frozen=True)
class Entry:
    key: str
    source: str
    start: int
    end: int


def entries(text, *, opaque_contexts=None):
    if type(text) is not str or len(text) > MAX_BODY:
        fail('limit', 'Native PO exceeds its bounded character budget')
    records, current, field, offset, opaque = [], {}, None, 0, False

    def finish():
        if not current:
            return
        if opaque:
            if opaque_contexts is not None:
                opaque_contexts.append(current.get('msgctxt', ('unknown',))[0])
            return
        if set(current) != {'msgctxt', 'msgid', 'msgstr'}:
            # Only the gettext header may lack context.
            if set(current) == {'msgid', 'msgstr'} and current['msgid'][0] == '':
                return
            fail('po', 'Unknown or incomplete contextual PO record')
        key = current['msgctxt'][0]
        if not KEY.fullmatch(key):
            fail('po', 'Native PO context is not a bounded stable identifier')
        value, start, end = current['msgstr']
        if not key.startswith(('STRINGS.FONT.', 'STRINGS.BASICDATA.CONFIG.')):
            records.append(Entry(key, value, start, end))

    for physical in text.splitlines(keepends=True):
        line = physical.rstrip('\r\n')
        if not line.strip():
            finish(); current, field, opaque = {}, None, False
        elif line.startswith('#'):
            pass
        elif line.startswith('"'):
            if field is None:
                fail('po', 'Orphan PO continuation')
            value, begin, _ = current[field]
            try:
                addition = unquote(line)
            except FormatError:
                opaque = True
                addition = ''
            current[field] = (value + addition, begin, offset + len(physical))
        else:
            matched = re.match(r'(msgctxt|msgid|msgstr)\s+', line)
            if not matched:
                fail('po', 'Unrecognized native PO record syntax')
            field = matched.group(1)
            if field == 'msgctxt' and current:
                finish(); current, opaque = {}, False
            if field in current:
                fail('po', 'Duplicate native PO field')
            current[field] = (unquote(line[matched.end():]), offset, offset + len(physical))
        offset += len(physical)
    finish()
    if len(records) > 20000 or len({r.key for r in records}) != len(records):
        fail('po', 'Duplicate or excessive native PO contexts')
    return tuple(records)


def split(raw):
    if type(raw) is not bytes or len(raw) > 5 * MAX_SCRIPT:
        fail('limit', 'Invalid WILL native projection size')
    if not raw.startswith(PROJECTION):
        return b'', raw, {}
    start = len(PROJECTION) + 4
    length = int.from_bytes(raw[len(PROJECTION):start], 'little')
    if not 2 <= length <= MAX_SCRIPT or start + length >= len(raw):
        fail('metadata', 'Invalid WILL native role projection extent')
    try:
        roles = json.loads(raw[start:start + length])
    except (ValueError, RecursionError) as error:
        raise FormatError('metadata', 'Invalid WILL native roles') from error
    if (type(roles) is not dict or len(roles) > 20000 or any(type(k) is not str or not KEY.fullmatch(k)
            or type(v) is not str or not ROLE.fullmatch(v) for k, v in roles.items())):
        fail('metadata', 'Invalid WILL native role identifiers')
    return raw[:start + length], raw[start + length:], roles


class WillPo:
    api_version = 1
    format_id = 'vn_unity_container:will-contextual-po'
    version = '1.0.0'

    def parse(self, raw, config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Unstable WILL PO configuration') from error
        if dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact WILL English contextual PO variant')
        envelope, body, roles = split(raw)
        native = decode(body, max_script=MAX_BODY)
        opaque_contexts = []
        rows = entries(native.text, opaque_contexts=opaque_contexts)
        if set(roles) - {row.key for row in rows}:
            fail('metadata', 'WILL roles reference absent localization contexts')
        units = tuple(Unit(row.key, row.source, None, roles.get(row.key), 'unknown', number)
                      for number, row in enumerate(rows))
        diagnostics = tuple(Diagnostic('opaque_context', 'Malformed original PO continuation remains unchanged', key, 'warning')
                            for key in opaque_contexts)
        return Document(self.format_id, raw, units, (envelope, native, rows), diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Expected an immutable WILL native document')
        fresh = self.parse(document.raw, config)
        if not same(document, fresh):
            fail('snapshot', 'WILL native document graph changed')
        try:
            translations = mapping(translations, 20000)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid WILL target mapping') from error
        envelope, native, rows = fresh.state
        known = {row.key for row in rows}
        if set(translations) - known:
            fail('key', 'Unknown WILL localization context')
        text = native.text
        for row in reversed(rows):
            if row.key not in translations or translations[row.key] == row.source:
                continue
            target = translations[row.key]
            encoded = quote(target)
            if CONTROL.findall(target) != CONTROL.findall(row.source):
                fail('controls', 'WILL inline controls must remain in their native order')
            original = text[row.start:row.end]
            newline = '\r\n' if original.endswith('\r\n') else '\n' if original.endswith('\n') else ''
            text = text[:row.start] + 'msgstr ' + encoded + newline + text[row.end:]
        result = envelope + encode(native, text, max_script=MAX_BODY)
        reparsed = self.parse(result, config)
        if [(u.key, u.source, u.speaker) for u in reparsed.units] != [
                (u.key, translations.get(u.key, u.source), u.speaker) for u in fresh.units]:
            fail('roundtrip', 'WILL edited contextual PO did not round-trip')
        return result
