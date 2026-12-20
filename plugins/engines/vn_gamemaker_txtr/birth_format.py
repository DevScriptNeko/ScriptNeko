# SPDX-License-Identifier: GPL-3.0-only
"""Stable local projection of qualified Birth ME Code STRG windows."""

from collections.abc import Mapping
import json
from struct import Struct

from scriptneko.sdk import Document, FormatError, GameAssetError, Unit

from .birth_code import CONTROL, MAX_STRINGS, U32, strg

ID = 'vn_gamemaker_txtr:birth-vngen'
CONFIG = {'variant': 'gamemaker17-birth-vngen-fixed-utf8-v1'}
MAGIC = b'SNBIRTH1'
HEADER = Struct('<8sIII')
MAX_FILE = 4 * 1024**2


def fail(code, message):
    raise FormatError(code, message)


def projection(base, selections, raw):
    metadata = json.dumps(selections, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(metadata) + len(raw) + HEADER.size > MAX_FILE:
        fail('limit', 'Birth ME Code text projection exceeds its safe bound')
    return HEADER.pack(MAGIC, base, len(metadata), len(raw)) + metadata + raw


def text_body(value):
    return bool(value.strip()) and not any((ord(c) < 32 and c not in '\n\r\t') or c == '\x7f' for c in value)


class BirthVngen:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact fixed-window Birth ME Code VNgen projection')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not HEADER.size < len(raw) <= MAX_FILE:
            fail('limit', 'Birth ME Code requires a bounded local text projection')
        magic, base, index_size, table_size = HEADER.unpack_from(raw)
        start = HEADER.size + index_size
        if magic != MAGIC or not index_size or not table_size or start + table_size != len(raw):
            fail('layout', 'Birth ME Code text projection envelope differs')
        try:
            entries = json.loads(raw[HEADER.size:start].decode('utf-8'))
            table = strg(raw[start:], base)
        except (ValueError, RecursionError, GameAssetError) as error:
            raise FormatError('layout', 'Birth ME Code local projection metadata is malformed') from error
        if type(entries) is not list or not 1 <= len(entries) <= MAX_STRINGS:
            fail('layout', 'Birth ME Code text projection index exceeds its bounds')
        slots, units = [], []
        previous = -1
        for item in entries:
            if type(item) is not list or len(item) != 3:
                fail('layout', 'Birth ME Code text projection record is malformed')
            index, capacity, speaker = item
            if (type(index) is not int or not previous < index < len(table) or type(capacity) is not int
                    or not 1 <= capacity <= 65536 or (speaker is not None and
                        (type(speaker) is not str or not 1 <= len(speaker) <= 128 or not speaker.isprintable()))):
                fail('layout', 'Birth ME Code text projection record exceeds its bounds')
            offset, end, text = table[index]
            if capacity != end - offset - 5 or not text_body(text):
                fail('layout', 'Birth ME Code text window differs from its native slot')
            previous = index
            slots.append((start + offset, capacity))
            units.append(Unit(f'strg-{index:05d}', text, speaker=speaker, order=len(units)))
        return Document(ID, raw, tuple(units), (start, tuple(slots)))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'Birth ME Code rebuild requires a source snapshot and replacement mapping')
        original = self.parse(document.raw, config)
        if document != original or document.state != original.state:
            fail('snapshot', 'Birth ME Code text projection changed')
        changes = dict(replacements)
        if changes.keys() - {u.key for u in original.units}:
            fail('key', 'Birth ME Code replacement references an unknown text window')
        if not changes:
            return original.raw
        result = bytearray(original.raw)
        for unit, (offset, capacity) in zip(original.units, original.state[1], strict=True):
            new = changes.get(unit.key, unit.source)
            if new == unit.source:
                continue
            if (type(new) is not str or not text_body(new) or not any(c.isalpha() for c in CONTROL.sub('', new))
                    or CONTROL.findall(new) != CONTROL.findall(unit.source)):
                fail('literal', 'Birth ME Code targets must preserve native inline controls')
            if '||' in new:
                fail('literal', 'Birth ME Code uses || to set the speaker from dialogue text')
            try:
                target = new.encode('utf-8', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'Birth ME Code replacement must be valid UTF-8') from error
            if len(target) > capacity:
                fail('nonrepresentable', f'Birth ME Code target exceeds its {capacity}-byte UTF-8 window')
            U32.pack_into(result, offset, len(target))
            result[offset + 4:offset + 5 + capacity] = target.ljust(capacity + 1, b'\0')
        return bytes(result)
