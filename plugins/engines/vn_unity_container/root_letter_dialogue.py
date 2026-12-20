"""Explicit Root Letter localized BINL tables wrapped in Unity v15 TextAssets.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import Struct
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_unity_container:root-letter-binline'
VARIANT = 'root-letter-binl-utf8-v1'
U32 = Struct('<I')
QWORD = Struct('<Q')
FOOTER = Struct('<4sBBH4h12i')
ROW = Struct('<ii3Q')
COLUMN = Struct('<BBhIIhh')
FIELDS = ((0, 4, 0, 0, 0xffffffff, 0, 0), (5, 8, 0, 8, 0xffffffff, 0, 0),
          (5, 8, 0, 16, 0xffffffff, 0, 0), (5, 8, 0, 24, 0xffffffff, 0, 0))
MARKER = (b'BINL', 1, 0, 1, 8, 16, 4, 0)
MAX_BODY = 2 * 1024 * 1024
MAX_STRING = 64 * 1024


def fail(code, message):
    raise FormatError(code, message)


def literal(text):
    return (type(text) is str and bool(text.strip())
            and all(c == '\n' or not unicodedata.category(c).startswith('C') for c in text))


@dataclass(frozen=True, slots=True)
class BinTable:
    prefix: bytes
    body: bytes
    header: tuple
    string_at: int
    string_end: int
    strings: tuple
    fields: tuple


def unpack_textasset(raw):
    if type(raw) is not bytes or not 80 <= len(raw) <= MAX_BODY + 4096:
        fail('bounds', 'Root Letter TextAsset exceeds its bounded native envelope')
    name_len, = U32.unpack_from(raw)
    if not 1 <= name_len <= 1024:
        fail('variant', 'Root Letter TextAsset has an invalid native name')
    name_end = 4 + name_len
    prefix_end = (name_end + 3) & ~3
    if prefix_end + 8 > len(raw) or any(raw[name_end:prefix_end]):
        fail('bounds', 'Root Letter TextAsset name overlaps its payload')
    try:
        name = raw[4:name_end].decode('utf8')
    except UnicodeDecodeError:
        fail('encoding', 'Root Letter TextAsset name is not strict UTF-8')
    if not name.isprintable():
        fail('variant', 'Root Letter TextAsset name has unsupported control bytes')
    size, = U32.unpack_from(raw, prefix_end)
    start = prefix_end + 4
    end = start + size
    if not FOOTER.size <= size <= MAX_BODY or size % 16 or end + 4 != len(raw) or any(raw[end:]):
        fail('bounds', 'Root Letter TextAsset body or native empty path is invalid')
    return raw[:prefix_end], raw[start:end]


def table(raw):
    prefix, body = unpack_textasset(raw)
    end = len(body) - FOOTER.size
    header = FOOTER.unpack_from(body, end)
    start, count, stride, member_at, member_count, string_at, string_count, encoding, *reserved = header[8:]
    if (header[:8] != MARKER or start != 0 or stride != ROW.size or member_count != len(FIELDS)
            or encoding != 1 or any(reserved) or not 1 <= count <= 4096
            or not 1 <= string_count <= 16384 or member_at != count * ROW.size
            or string_at != member_at + len(FIELDS) * COLUMN.size or string_at > end):
        fail('variant', 'Expected the exact Root Letter English BINL dialogue table')
    columns = tuple(COLUMN.unpack_from(body, member_at + i * COLUMN.size) for i in range(len(FIELDS)))
    if columns != FIELDS:
        fail('variant', 'Root Letter BINL columns differ from the native id, voice, speaker and text schema')
    cursor, by_offset = string_at, {}
    for _ in range(string_count):
        terminator = body.find(b'\0', cursor, min(end, cursor + MAX_STRING))
        if terminator < cursor:
            fail('bounds', 'Root Letter BINL string table contains an unbounded field')
        try:
            by_offset[cursor - string_at] = body[cursor:terminator].decode('utf8')
        except UnicodeDecodeError:
            fail('encoding', 'Root Letter BINL string table is not strict UTF-8')
        cursor = terminator + 1
    if not 0 <= end - cursor < 16 or any(body[cursor:end]):
        fail('bounds', 'Root Letter BINL string table has invalid native alignment')
    units, fields, seen = [], [], set()
    for i in range(count):
        position = i * ROW.size
        row_id, padding, voice, speaker, text = ROW.unpack_from(body, position)
        if row_id < 0 or padding or row_id in seen or not {voice, speaker, text} <= by_offset.keys():
            fail('variant', 'Root Letter BINL row has invalid identity or string references')
        seen.add(row_id)
        value, actor = by_offset[text], by_offset[speaker]
        if not value.strip():
            continue
        if not literal(value) or (actor and (not actor.isprintable() or len(actor) > 120)):
            fail('encoding', 'Root Letter BINL row contains unsupported native text controls')
        key = f'text-{row_id}'
        fields.append((key, position + 24))
        units.append(Unit(key, value, speaker=actor or None, order=i))
    return tuple(units), BinTable(prefix, body, header, string_at, cursor, tuple(by_offset.items()), tuple(fields))


class RootLetterDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit Root Letter English BINL dialogue variant')

    def parse(self, raw, config):
        self.validate_config(config)
        units, state = table(raw)
        return Document(ID, raw, units, state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected a Root Letter native dialogue and translation mapping')
        original = self.parse(document.raw, config)
        if original != document or original.state != document.state:
            fail('snapshot', 'Root Letter dialogue differs from its original native projection')
        expected = {unit.key: unit.source for unit in original.units}
        if set(translations) - expected.keys():
            fail('key', 'Root Letter translation does not name a native dialogue row')
        changed = {key: value for key, value in translations.items() if value != expected[key]}
        if not changed:
            return original.raw
        state = original.state
        body = bytearray(state.body[:state.string_end])
        offsets = {}
        for offset, string in state.strings:
            offsets.setdefault(string, offset)
        for key, position in state.fields:
            if key not in changed:
                continue
            target = changed[key]
            if not literal(target):
                fail('encoding', 'Root Letter translations require printable UTF-8 text and optional line breaks')
            if target not in offsets:
                try:
                    encoded = target.encode('utf8')
                except UnicodeError:
                    fail('encoding', 'Root Letter translation is not valid UTF-8')
                if len(encoded) >= MAX_STRING or len(body) + len(encoded) + 16 + FOOTER.size > MAX_BODY:
                    fail('limit', 'Root Letter translation exceeds its native byte budget')
                offsets[target] = len(body) - state.string_at
                body.extend(encoded + b'\0')
            QWORD.pack_into(body, position, offsets[target])
        body.extend(bytes(-len(body) % 16))
        header = list(state.header)
        header[14] += sum(1 for value in offsets.values() if value >= state.string_end - state.string_at)
        body.extend(FOOTER.pack(*header))
        result = state.prefix + U32.pack(len(body)) + bytes(body) + bytes(4)
        fresh = self.parse(result, config)
        if tuple((unit.key, unit.source, unit.speaker) for unit in fresh.units) != tuple(
                (unit.key, changed.get(unit.key, unit.source), unit.speaker) for unit in original.units):
            fail('projection', 'Root Letter edit changed original row identity or speaker')
        return result
