"""Bounded Buried Stars English speech table with native scenario labels.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections import defaultdict
import re
from struct import pack, pack_into, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import configuration, mapping
from .snapshot import same

FORMAT = 'vn_unity_container:buried-speech'
VARIANT = 'buried-stars-steam-en-speech-v1'
BASE_SIZE = 14354542
MAX_SIZE = 24 * 1024**2
TABLE_BASE = 1478
TABLE_START = TABLE_BASE + 82688
POOL_START = TABLE_BASE + 786000
POOL_END = TABLE_BASE + 8874462
ROWS = 25118
COLUMNS = 7
ENGLISH = 2
ENGLISH_OFFSETS = TABLE_START + 8 + ENGLISH * ROWS * 4
NAMED = {'PrintTalk', 'AddPrintTalk', 'PrintTalkShutUp', 'PrintTalkForce'}
MAGIC = b'SN-BURIED-SPEECH-1\0'
CONTROLS = re.compile(r'<[^<>\r\n]*>|[<>\r\n\t]')


def fail(code, message):
    raise FormatError(code, message)


class Reader:
    def __init__(self, data, position=0, end=None):
        self.data = data
        self.position = position
        self.end = len(data) if end is None else end

    def take(self, length):
        end = self.position + length
        if not 0 <= length <= self.end - self.position:
            fail('bounds', 'Native speech field exceeds its container')
        value = self.data[self.position:end]
        self.position = end
        return value

    def number(self, kind='<i'):
        return unpack_from(kind, self.take(8 if kind == '<q' else 4))[0]

    def count(self, limit):
        n = self.number()
        if not 0 <= n <= limit:
            fail('limit', 'Native speech count exceeds its field budget')
        return n

    def string(self):
        length = self.count(1024**2)
        try:
            return self.take(length).decode('utf-16-le')
        except UnicodeError as error:
            raise FormatError('encoding', 'Native speech field must be UTF-16LE') from error


def native_body(raw, name, maximum):
    reader = Reader(raw)
    name_len = reader.count(32)
    if reader.take(name_len) != name or any(reader.take((-name_len) % 4)):
        fail('variant', 'Unexpected native speech TextAsset name')
    prefix = raw[:reader.position]
    length = reader.count(maximum)
    data = reader.take(length)
    padding = reader.end - reader.position
    if padding not in (0, (-length) % 4) or any(reader.take(padding)):
        fail('metadata', 'Unexpected native speech TextAsset trailer')
    return prefix, data, bool(padding)


def scenario_names(raw):
    _, data, _ = native_body(raw, b'ContiData', 8 * 1024**2)
    reader = Reader(data)
    if reader.count(3000) != 2792:
        fail('variant', 'Unexpected native ContiData scene count')
    names = defaultdict(set)
    for _ in range(2792):
        reader.string()
        for _ in range(reader.count(50000)):
            command = reader.string()
            arguments = tuple(reader.string() for _ in range(reader.count(128)))
            if command in NAMED and len(arguments) == 2:
                label, key = arguments
                if 0 < len(label) <= 80 and label.isprintable():
                    names[key].add(label)
        reader.take(8 * reader.count(50000))
    if reader.position != reader.end:
        fail('metadata', 'Unexpected trailing bytes in native ContiData')
    return {key: next(iter(labels)) for key, labels in names.items() if len(labels) == 1}


def table(data):
    if not BASE_SIZE <= len(data) <= MAX_SIZE:
        fail('limit', 'Native speech table exceeds its byte budget')
    reader = Reader(data, end=TABLE_BASE)
    if (reader.number('<q'), reader.number()) != (TABLE_BASE, 40):
        fail('variant', 'Unexpected native workbook header')
    entries = [(reader.string(), reader.number('<q')) for _ in range(40)]
    if (reader.position != TABLE_BASE or len({name for name, _ in entries}) != 40
            or sorted(set(offset for _, offset in entries)) != [offset for _, offset in entries]
            or not all(0 <= offset < BASE_SIZE - TABLE_BASE for _, offset in entries)):
        fail('metadata', 'Native workbook index is inconsistent')
    speech = next((i for i, (name, _) in enumerate(entries) if name == 'SpeechData'), -1)
    if not 0 <= speech < 39 or (entries[speech][1], entries[speech + 1][1]) != (82688, 8874462):
        fail('variant', 'Unexpected native speech table location')
    if unpack_from('<II', data, TABLE_START) != (ROWS, POOL_START - TABLE_BASE):
        fail('variant', 'Unexpected native speech table layout')
    columns = [unpack_from(f'<{ROWS}i', data, TABLE_START + 8 + col * ROWS * 4)
               for col in range(COLUMNS)]
    records = {}
    for start, end in ((POOL_START, POOL_END), (BASE_SIZE, len(data))):
        reader = Reader(data, start, end)
        while reader.position < reader.end:
            offset = reader.position - POOL_START
            records[offset] = reader.string()
    for col, offsets in enumerate(columns):
        if any(offset not in records or (col != ENGLISH and offset >= BASE_SIZE - POOL_START)
               for offset in offsets):
            fail('metadata', 'Native speech column contains an invalid literal offset')
    keys = [records[offset] for offset in columns[0]]
    if len(set(keys)) != ROWS or any(not key.startswith('talk_') or not key.isascii() for key in keys):
        fail('metadata', 'Native speech IDs are invalid')
    return keys, tuple(records[offset] for offset in columns[ENGLISH])


def validate_native_replacement(original, replacement):
    prefix, before, padded = native_body(original, b'xls', MAX_SIZE)
    new_prefix, after, new_padded = native_body(replacement, b'xls', MAX_SIZE)
    end = ENGLISH_OFFSETS + ROWS * 4
    if (prefix != new_prefix or padded != new_padded or len(after) < len(before)
            or before[:ENGLISH_OFFSETS] != after[:ENGLISH_OFFSETS]
            or before[end:] != after[end:len(before)]):
        fail('metadata', 'Speech replacement changed bytes outside the English column and append area')
    _, original_text = table(before)
    _, replacement_text = table(after)
    if any(not valid_edit(old, new) for old, new in zip(original_text, replacement_text, strict=True)):
        fail('literal', 'Speech replacement changed the native control sequence')


def valid_edit(original, replacement):
    return (replacement == original or (bool(replacement.strip()) and '\0' not in replacement
            and CONTROLS.findall(original) == CONTROLS.findall(replacement)))


class BuriedSpeech:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid native speech configuration') from error
        if dict(value) != {'variant': VARIANT}:
            fail('config', 'Select the exact English speech variant')

    @staticmethod
    def _parse(raw):
        if type(raw) is not bytes or not raw.startswith(MAGIC) or len(raw) > MAX_SIZE + 8 * 1024**2 + 64:
            fail('variant', 'Expected linked native Buried Stars speech')
        reader = Reader(raw, len(MAGIC))
        native = reader.take(reader.count(MAX_SIZE + 32))
        actors = scenario_names(reader.take(reader.end - reader.position))
        prefix, body, padded = native_body(native, b'xls', MAX_SIZE)
        keys, english = table(body)
        units = tuple(Unit(key, text, speaker=actors.get(key), order=i)
                      for i, (key, text) in enumerate(zip(keys, english, strict=True)))
        return Document(FORMAT, raw, units, (prefix, body, padded, len(native)))

    def parse(self, raw, config):
        self.validate_config(config)
        return self._parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid native speech replacement mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original speech document')
        baseline = self._parse(document.raw)
        if not same(document, baseline):
            fail('snapshot', 'Native speech document changed')
        known = {unit.key: unit.source for unit in baseline.units}
        if any(key not in known or not valid_edit(known[key], value) for key, value in changes.items()):
            fail('literal', 'Speech edits require nonempty text and the original control sequence')
        prefix, body, padded, original_size = baseline.state
        result = bytearray(body)
        for i, unit in enumerate(baseline.units):
            value = changes.get(unit.key, unit.source)
            if value == unit.source:
                continue
            try:
                literal = value.encode('utf-16-le')
            except UnicodeError as error:
                raise FormatError('encoding', 'Edited speech must be UTF-16LE') from error
            if len(literal) > 1024**2 or len(result) + 4 + len(literal) > MAX_SIZE:
                fail('limit', 'Edited speech exceeds its byte budget')
            pack_into('<i', result, ENGLISH_OFFSETS + i * 4, len(result) - POOL_START)
            result.extend(pack('<i', len(literal)))
            result.extend(literal)
        if len(result) == len(body):
            return baseline.raw
        native = prefix + pack('<I', len(result)) + result + bytes((-len(result)) % 4 if padded else 0)
        result = MAGIC + pack('<I', len(native)) + native + baseline.raw[len(MAGIC) + 4 + original_size:]
        fresh = self._parse(result)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units
        ]:
            fail('metadata', 'Native speech export changed literal identity or speaker mapping')
        return result
