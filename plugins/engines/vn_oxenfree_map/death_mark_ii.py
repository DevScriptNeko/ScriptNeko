"""Spirit Hunter: Death Mark II native English text table.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import json
import re
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from .buried_speech import native_body
from .freeze import configuration, mapping
from .snapshot import same

FORMAT = 'vn_unity_container:death-mark-ii-text'
VARIANT = 'death-mark-ii-english-textdata-v1'
MAGIC = b'SN-DEATH-MARK2-TEXT-1\0'
TEXT_LIMIT = 8 * 1024**2
SCENARIO_LIMIT = 52 * 1024**2
ROWS = 20077
HEADER = bytes.fromhex('0000000000000000000000000100000000000000232fd59c40195a57')
SPEECH_IDS = {31, 33}
# Labels must occur in a verified speech command's native ID and the official cast.
# https://shinigami.jp/
CAST = frozenset(('主人', '萌', '愛', '大門', '栄太', '翔', '広尾', '真下', '安岡', '姫子',
                  'みち', '近衛', '坂本', 'ナオ', '泉', '晴明', '早希', '角田', '人形'))
ACTOR_KEY = re.compile(r'([^\x00-\x7f]+)[A-Za-z][0-9]+(?:_[A-Za-z0-9]+)+')
CONTROLS = re.compile(r'<[^<>\r\n]*>|\{[^{}\r\n]*\}|[<>\{\}\r\n\t]')


def fail(code, message):
    raise FormatError(code, message)


def packed(value):
    body = value.encode('utf8')
    return pack('<I', len(body)) + body + bytes((-len(body)) % 4)


def string(raw, offset, maximum):
    if not 0 <= offset <= len(raw) - 4:
        fail('bounds', 'TextData string header exceeds its object')
    size, = unpack_from('<I', raw, offset)
    stop = offset + 4 + size
    end = (stop + 3) & ~3
    if size > maximum or end > len(raw) or any(raw[stop:end]):
        fail('bounds', 'TextData string exceeds its aligned field budget')
    try:
        return raw[offset + 4:stop].decode('utf8'), end
    except UnicodeError as error:
        raise FormatError('encoding', 'TextData strings must be UTF-8') from error


@dataclass(frozen=True)
class Row:
    key: str
    value: str
    start: int
    end: int


def read_table(raw):
    if type(raw) is not bytes or not 56 <= len(raw) <= TEXT_LIMIT or not raw.startswith(HEADER):
        fail('variant', 'Expected the exact Death Mark II TextData object')
    name, offset = string(raw, len(HEADER), 32)
    if name != 'JapaneseTextData' or offset + 4 > len(raw) or unpack_from('<I', raw, offset)[0] != ROWS:
        fail('variant', 'Death Mark II TextData header differs')
    offset += 4
    rows, seen = [], set()
    for _ in range(ROWS):
        key, start = string(raw, offset, 512)
        value, offset = string(raw, start, 262144)
        if not key or key in seen or not key.isprintable():
            fail('metadata', 'Death Mark II TextData keys are inconsistent')
        seen.add(key)
        rows.append(Row(key, value, start, offset))
    if offset != len(raw):
        fail('metadata', 'Unrecognized bytes follow the Death Mark II TextData table')
    return tuple(rows)


def actors(raw):
    _, serialized, _ = native_body(raw, b'ScriptDataContainer', SCENARIO_LIMIT)
    length = 0
    for index, byte in enumerate(serialized[:5]):
        length |= (byte & 127) << (index * 7)
        if byte < 128:
            break
    else:
        fail('bounds', 'Invalid BinaryReader string length in ScriptDataContainer')
    if not 1 <= length == len(serialized) - index - 1 or (index and not byte):
        fail('metadata', 'ScriptDataContainer JSON length differs from the native prefix')
    try:
        root = json.loads(serialized[index + 1:].decode('utf8'))
        pairs = root['container']['pairs']
        if type(pairs) is not list or len(pairs) != 1938:
            fail('variant', 'Unsupported Death Mark II scene index')
        result = {}
        witnessed = 0
        for scene in pairs:
            for command in scene['value']['commands']:
                if command['commandId'] not in SPEECH_IDS:
                    continue
                witnessed += 1
                params = command['parameters']
                if (len(params) != 4 or params[1]['rawType'] != 18
                        or type(params[1]['rawData']) is not str):
                    fail('variant', 'Unsupported native speech command layout')
                key = params[1]['rawData']
                match = ACTOR_KEY.fullmatch(key)
                if match and match[1] in CAST:
                    result[key] = match[1]
        if witnessed != 11359:
            fail('variant', 'Unexpected count of qualified native speech commands')
        return result
    except (TypeError, KeyError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise FormatError('metadata', 'Cannot read native Death Mark II scenario JSON') from error


def valid_edit(old, new):
    return (new == old or (bool(new.strip()) and '\0' not in new
            and CONTROLS.findall(old) == CONTROLS.findall(new)))


def validate_replacement(original, replacement):
    before, after = read_table(original), read_table(replacement)
    if any(a.key != b.key or not valid_edit(a.value, b.value) for a, b in zip(before, after, strict=True)):
        fail('metadata', 'Death Mark II replacement changed native keys or controls')


class DeathMarkText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid Death Mark II text configuration') from error
        if dict(value) != {'variant': VARIANT}:
            fail('config', 'Select the exact Death Mark II English TextData variant')

    @staticmethod
    def _parse(raw):
        offset = len(MAGIC) + 4
        if (type(raw) is not bytes or not offset < len(raw) <= offset + TEXT_LIMIT + SCENARIO_LIMIT
                or not raw.startswith(MAGIC)):
            fail('variant', 'Expected linked Death Mark II TextData')
        length, = unpack_from('<I', raw, len(MAGIC))
        if not 1 <= length <= TEXT_LIMIT or offset + length >= len(raw):
            fail('bounds', 'Linked Death Mark II TextData exceeds its projection budget')
        rows = read_table(raw[offset:offset + length])
        labels = actors(raw[offset + length:])
        units = tuple(Unit(row.key, row.value, speaker=labels.get(row.key), order=i)
                      for i, row in enumerate(rows))
        return Document(FORMAT, raw, units, (offset, length, rows))

    def parse(self, raw, config):
        self.validate_config(config)
        return self._parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid Death Mark II translation mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original Death Mark II document')
        baseline = self._parse(document.raw)
        if not same(baseline, document):
            fail('snapshot', 'Native Death Mark II document changed')
        offset, length, rows = baseline.state
        known = {row.key: row.value for row in rows}
        if any(key not in known or not valid_edit(known[key], value) for key, value in changes.items()):
            fail('literal', 'Death Mark II edits must retain control sequences and native line breaks')
        native = baseline.raw[offset:offset + length]
        parts, cursor, size = [], 0, length
        for row in rows:
            target = changes.get(row.key, row.value)
            if target == row.value:
                continue
            try:
                value = packed(target)
            except UnicodeError as error:
                raise FormatError('encoding', 'Edited Death Mark II text must be UTF-8') from error
            size += len(value) - (row.end - row.start)
            if size > TEXT_LIMIT or len(value) > 262148:
                fail('limit', 'Death Mark II translation exceeds its byte budget')
            parts.extend((native[cursor:row.start], value))
            cursor = row.end
        if not parts:
            return baseline.raw
        replacement = b''.join((*parts, native[cursor:]))
        validate_replacement(native, replacement)
        return MAGIC + pack('<I', len(replacement)) + replacement + baseline.raw[offset + length:]
