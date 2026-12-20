# SPDX-License-Identifier: GPL-3.0-only
"""Indexed Iwaihime dialogue and authored speaker references."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
import re
import struct

from scriptneko.sdk import Document, FormatError, Unit

from . import lzss


FORMAT = 'vn_cri_iwaihime:message-table'
VARIANT = 'iwaihime-steam-locale-offset-table-v1'
LOCALES = {'ja': (0, 'cp932'), 'en': (1, 'utf-8'), 'zh-Hans': (2, 'utf-8'), 'zh-Hant': (3, 'utf-8')}
WRAPPER = b'SNIWAI1\x00'
TABLE_COUNTS = (10240, 10240, 328)
NAME_COUNT = 92
FINAL = b'\x4a\xff\xff\x6a\xff\xff\xff\xff\x49\xff\xff\xff\xff'
MESSAGE = rb'\x45\xff\xff..(..)\x00\x00' + re.escape(FINAL)
SPEAKER = re.compile(rb'\x4f\x0d\x00\x01\x00\x47\x0d\x00(....)\x44.....' + MESSAGE, re.S)
MESSAGE = re.compile(MESSAGE, re.S)
CONTROL = re.compile(r'[\x00-\x1f\x7f\u2460-\u2473\u2028\u2029]')


@dataclass(frozen=True)
class Table:
    strings: tuple[bytes, ...]
    tail: bytes


@dataclass(frozen=True)
class Language:
    header: bytes
    tables: tuple[Table, ...]


def fail(code, message, where=''):
    raise FormatError(code, message, where)


def word(data, position=0):
    return int.from_bytes(data[position:position + 2], 'little')


def script_links(raw):
    script = lzss.unpack(raw)
    if len(script) < 240 or script[:4] != b'\xf0\x00\x00\x00':
        fail('variant', 'Iwaihime scenario requires its bounded chapter directory')
    offsets = struct.unpack_from('<' + 'I12x' * 15, script)
    if offsets != tuple(sorted(set(offsets))) or offsets[-1] >= len(script):
        fail('variant', 'Invalid Iwaihime scenario chapter directory')
    eligible, names = set(), defaultdict(set)
    for start, end in zip(offsets, (*offsets[1:], len(script))):
        chapter = script[start:end]
        for match in MESSAGE.finditer(chapter):
            index = word(match[1])
            if NAME_COUNT <= index < sum(TABLE_COUNTS):
                eligible.add(index)
        for match in SPEAKER.finditer(chapter):
            name = int.from_bytes(match[1], 'little')
            index = word(match[2])
            if name < NAME_COUNT and index in eligible:
                names[index].add(name)
    return tuple((index, next(iter(names[index])) if len(names[index]) == 1 else None) for index in sorted(eligible))


def language(raw):
    data = lzss.unpack(raw)
    if len(data) < 144 or data[:4] != b'\x40\x00\x00\x00' or data[-17:] != b'\x01\xff\xff\xff\xff' + bytes(12):
        fail('variant', 'Iwaihime language stream lacks its qualified header or suffix')
    offsets = struct.unpack_from('<' + 'I12x' * 4, data)
    if offsets != tuple(sorted(set(offsets))) or any(x % 16 for x in offsets) or offsets[-1] != len(data) - 80:
        fail('variant', 'Invalid Iwaihime language stream section directory')
    tables = []
    for start, end, count in zip(offsets[:3], (*offsets[1:3], len(data)), TABLE_COUNTS):
        if end - start < count * 4:
            fail('variant', 'Truncated Iwaihime text table')
        directory = struct.unpack_from(f'<{count}I', data, start)
        if directory[0] != count * 4 or any(a >= b for a, b in zip(directory, directory[1:])) or directory[-1] >= end - start:
            fail('variant', 'Invalid Iwaihime message offset directory')
        strings = []
        for i, offset in enumerate(directory):
            limit = start + directory[i + 1] if i + 1 < count else end
            terminator = data.find(b'\x00', start + offset, limit)
            if terminator < 0 or (i + 1 < count and terminator != limit - 1):
                fail('variant', 'Invalid Iwaihime text terminator')
            strings.append(data[start + offset:terminator])
        tail = data[terminator + 1:end]
        if len(tables) < 2 and (len(tail) > 15 or any(tail)):
            fail('variant', 'Invalid Iwaihime text table alignment')
        tables.append(Table(tuple(strings), tail))
    return Language(data[:64], tuple(tables))


def projection(raw, links, locale):
    if locale not in LOCALES:
        fail('locale', 'Select a qualified native Iwaihime source language')
    head = bytearray(WRAPPER + struct.pack('<BI', LOCALES[locale][0], len(links)))
    for index, name in links:
        head.extend(struct.pack('<HH', index, 0xFFFF if name is None else name))
    return bytes(head) + raw


def unwrap(raw):
    if not isinstance(raw, bytes) or not raw.startswith(WRAPPER) or len(raw) < 13:
        fail('projection', 'Missing native Iwaihime dialogue projection')
    slot, size = struct.unpack_from('<BI', raw, len(WRAPPER))
    start = len(WRAPPER) + 5
    end = start + size * 4
    if not 0 < size <= sum(TABLE_COUNTS) - NAME_COUNT or slot >= len(LOCALES) or end >= len(raw):
        fail('projection', 'Invalid native Iwaihime projection extent')
    rows = tuple(struct.iter_unpack('<HH', raw[start:end]))
    if (any(not NAME_COUNT <= index < sum(TABLE_COUNTS) or not (0 <= name < NAME_COUNT or name == 0xFFFF) for index, name in rows)
            or any(a[0] >= b[0] for a, b in zip(rows, rows[1:]))):
        fail('projection', 'Invalid Iwaihime message and speaker references')
    return raw[:end], rows, tuple(LOCALES.values())[slot][1], raw[end:]


def rebuild(original, updates):
    header = bytearray(original.header)
    chunks = [header]
    cursor = len(header)
    index = 0
    for table_id, table in enumerate(original.tables):
        struct.pack_into('<I', header, table_id * 16, cursor)
        directory = bytearray(len(table.strings) * 4)
        strings = bytearray()
        for local_index, old in enumerate(table.strings):
            value = updates.get(index, old)
            struct.pack_into('<I', directory, local_index * 4, len(directory) + len(strings))
            strings.extend(value)
            strings.append(0)
            index += 1
        cursor += len(directory) + len(strings)
        if table_id < 2:
            tail = bytes((-cursor) % 16)
        else:
            # The last two directory entries bracket an opaque suffix. Keep the
            # suffix intact and preserve the fourth entry's distance from EOF.
            tail = bytes((-len(table.tail) - cursor) % 16) + table.tail
            struct.pack_into('<I', header, 48, cursor + len(tail) - 80)
        chunks.extend((directory, strings, tail))
        cursor += len(tail)
    return lzss.pack(b''.join(chunks))


class IwaihimeMessageTable:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the native Iwaihime message table revision')

    def parse(self, raw, config):
        self.validate_config(config)
        _, rows, encoding, packed = unwrap(raw)
        original = language(packed)
        native = tuple(value for table in original.tables for value in table.strings)
        names, units = {}, []
        try:
            for index, label in rows:
                if label != 0xFFFF and label not in names:
                    label_text = native[label].decode(encoding).strip()
                    if label_text.startswith('[') and label_text.endswith(']'):
                        label_text = label_text[1:-1].strip()
                    if not label_text or len(label_text) > 100 or CONTROL.search(label_text):
                        fail('speaker', 'Invalid Iwaihime authored speaker operand')
                    names[label] = label_text
                source = native[index].decode(encoding)
                if source.strip():
                    units.append(Unit(f'message-{index:05d}', source, speaker=names.get(label), order=len(units)))
        except UnicodeError as error:
            raise FormatError('encoding', 'Invalid text in the selected Iwaihime language stream') from error
        return Document(self.format_id, raw, tuple(units), None)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            fail('contract', 'Expected the original Iwaihime document and a translation mapping')
        baseline = self.parse(document.raw, config)
        if baseline.units != document.units:
            fail('conflict', 'Iwaihime dialogue projection differs from its original snapshot')
        prefix, _, encoding, packed = unwrap(document.raw)
        units = {unit.key: unit.source for unit in baseline.units}
        if not set(translations) <= units.keys():
            fail('key', 'Unknown Iwaihime message ID')
        updates = {}
        for key, value in translations.items():
            if value == units[key]:
                continue
            if (type(value) is not str or not value.strip() or len(value) > 4000 or '\x00' in value
                    or CONTROL.findall(value) != CONTROL.findall(units[key])):
                fail('controls', 'Keep the native Iwaihime formatting tokens in the message', key)
            try:
                updates[int(key[8:])] = value.encode(encoding)
            except UnicodeError as error:
                raise FormatError('encoding', 'The translation cannot be represented in this native language slot', key) from error
        return prefix + rebuild(language(packed), updates) if updates else document.raw
