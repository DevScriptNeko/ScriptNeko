"""Root Letter English native STRL user-interface tables.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import mapping as capture
from .root_letter_dialogue import (
    COLUMN, FOOTER, MAX_BODY, MAX_STRING, QWORD, U32, literal, unpack_textasset,
)
from .snapshot import same

ID = 'vn_unity_container:root-letter-ui-strl'
CONFIG = {'variant': 'root-letter-en-ui-strl-v1'}
NAME_ROWS = {b'strMenu': 153, b'strSystem': 203}
MARKER = (b'STRL', 1, 0, 1, 8, 16, 4, 0)
KEY = re.compile(r'[A-Za-z0-9_]{1,160}')
TOKEN = re.compile(r'\{[0-9]+\}|<color=#[0-9a-f]{8}>|</color>')
ROW = Struct('<QQ')
OPAQUE_PREFIXES = ('KEYBOARD_KIND_', 'KEYBOARD_KANJI_KIND_', 'KEYBOARD_WORD_KIND_SHOT_',
                   'SYS_ZENKAKU_', 'KEYNAME_')


def fail(code, message):
    raise FormatError(code, message)


def tokens(text):
    remaining = TOKEN.sub('', text)
    if any(c in remaining for c in '{}<>\\#'):
        fail('control', 'Unexpected menu/system control syntax')
    return tuple(TOKEN.findall(text))


@dataclass(frozen=True, slots=True)
class NativeUI:
    prefix: bytes
    body: bytes
    trailer: tuple
    string_start: int
    string_end: int
    strings: tuple
    fields: tuple


def admitted_key(key):
    return not key.startswith(OPAQUE_PREFIXES) and key != 'DEFAULT_CHAPTER_NAME'


def decompose(raw):
    prefix, body = unpack_textasset(raw)
    n, = U32.unpack_from(prefix)
    name = prefix[4:4 + n]
    trailer_at = len(body) - FOOTER.size
    footer = FOOTER.unpack_from(body, trailer_at)
    table_at, count, stride, members, member_count, strings_at, string_count, encoding, *reserved = footer[8:]
    if (footer[:8] != MARKER or NAME_ROWS.get(name) != count or table_at or stride != ROW.size
            or members != count * stride or member_count != 2 or strings_at != members + 2 * COLUMN.size
            or not strings_at < trailer_at or encoding != 1 or any(reserved) or not 1 <= string_count <= 8192):
        fail('variant', 'Unexpected Root Letter UI key/value table layout')
    wanted = ((5, 8, 1, 0, 0xffffffff, 1, 1), (5, 8, 1, 8, 0xffffffff, 1, 1))
    if tuple(COLUMN.unpack_from(body, members + i*COLUMN.size) for i in range(2)) != wanted:
        fail('variant', 'Unexpected Root Letter UI column metadata')
    offset, strings = strings_at, {}
    for _ in range(string_count):
        last = body.find(b'\0', offset, min(offset + MAX_STRING, trailer_at))
        if last < offset:
            fail('bounds', 'Expected a bounded NUL-terminated UI column value')
        try:
            strings[offset - strings_at] = body[offset:last].decode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Invalid native UI UTF-8') from error
        offset = last + 1
    if not 0 <= trailer_at - offset < 16 or any(body[offset:trailer_at]):
        fail('bounds', 'Expected zero native UI alignment')
    seen, fields, units = set(), [], []
    for i in range(count):
        key_offset, value_offset = ROW.unpack_from(body, i*stride)
        if key_offset not in strings or value_offset not in strings:
            fail('bounds', 'Menu/system UI row points outside its string table')
        key, value = strings[key_offset], strings[value_offset]
        if not KEY.fullmatch(key) or key in seen:
            fail('variant', 'Invalid or duplicate native UI field key')
        seen.add(key)
        if not value.strip() or not admitted_key(key):
            continue
        if not literal(value):
            fail('encoding', 'Unsupported native UI value characters')
        controls = tokens(value)
        fields.append((key, i*stride + 8, controls))
        units.append(Unit(key, value, order=i))
    return tuple(units), NativeUI(prefix, body, footer, strings_at, offset, tuple(strings.items()), tuple(fields))


class RootLetterUIStrl:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact Root Letter English UI table')

    def parse(self, raw, config):
        self.validate_config(config)
        units, state = decompose(raw)
        return Document(ID, raw, units, state)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected the native UI table and translation mapping')
        original = self.parse(document.raw, config)
        try:
            edits = capture(translations, max(NAME_ROWS.values()))
        except ValueError as error:
            raise FormatError('mapping', 'Cannot capture Root Letter UI edits') from error
        if not same(original, document):
            fail('snapshot', 'Root Letter UI snapshot changed')
        expected = {unit.key: unit.source for unit in original.units}
        if edits.keys() - expected.keys():
            fail('key', 'Unknown or read-only menu/system UI key')
        changes = {key: value for key, value in edits.items() if value != expected[key]}
        if not changes:
            return original.raw
        state = original.state
        body = bytearray(state.body[:state.string_end])
        offsets = {value: offset for offset, value in state.strings}
        added = 0
        for key, position, controls in state.fields:
            if key not in changes:
                continue
            value = changes[key]
            if not literal(value) or tokens(value) != controls:
                fail('control', 'Preserve formatted menu/system UI controls')
            if value not in offsets:
                try:
                    raw = value.encode('utf-8', 'strict')
                except UnicodeError as error:
                    raise FormatError('encoding', 'Invalid UTF-8 UI target') from error
                if not len(raw) < MAX_STRING or len(body) + len(raw) + 16 + FOOTER.size >= MAX_BODY:
                    fail('limit', 'UI translation exceeds the native byte budget')
                offsets[value] = len(body) - state.string_start
                body.extend(raw + b'\0')
                added += 1
            QWORD.pack_into(body, position, offsets[value])
        body.extend(bytes(-len(body) % 16))
        footer = list(state.trailer)
        footer[14] += added
        body.extend(FOOTER.pack(*footer))
        raw = state.prefix + U32.pack(len(body)) + body + bytes(4)
        fresh = self.parse(raw, config)
        wanted = [(u.key, changes.get(u.key, u.source), u.order) for u in original.units]
        if wanted != [(u.key, u.source, u.order) for u in fresh.units]:
            fail('projection', 'UI translation changed its native lookup projection')
        return raw
