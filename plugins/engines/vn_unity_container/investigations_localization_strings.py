# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Unity Localization StringTable values for the reviewed Collection."""
from dataclasses import dataclass
import re
from struct import pack

from scriptneko.sdk import Document, FormatError, GameAssetError, Unit
from .freeze import configuration, mapping
from .serialized import Reader
from .snapshot import same

FORMAT = 'vn_unity_container:investigations-en-localization-strings'
VARIANT = 'investigations-unity-localization-en-v1'
CONFIG = {'variant': VARIANT}
MAX_BYTES = 1024 * 1024
MAX_VALUE = 65536
TAIL = b'\x02\0\0\0\0\0\0\0'
NAME = re.compile(r'[A-Za-z0-9_]{1,128}_en')
FONT_TABLE = 'FontTable_en'
LINK = r'(?i:https?|file|ftp)://[^\s<>"\[\]{}]+'
RUNTIME_REFERENCE = re.compile(r'(?i)(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|'
    r'[A-Za-z0-9_./\\ ()-]+\.(?:otf|ttf|asset|png|jpe?g|wav|mp3|bundle|unity|bytes|json|dll))')
TOKENS = re.compile(LINK + r'|<[^<>\r\n]+>|\{[^{}\r\n]*\}|\[[^\[\]\r\n]*\]|&(?:#[xX][0-9A-Fa-f]+|#\d+|[A-Za-z][A-Za-z0-9]+);|[<>\[\]{}%\\\r\n\t]')


def require(condition, message):
    if not condition:
        raise FormatError('layout', message)


def string(reader):
    count = reader.count(MAX_VALUE)
    raw = reader.take(count)
    require(not any(reader.take((-count) % 4)), 'Unexpected nonzero native string alignment')
    value = raw.decode('utf8','strict')
    require('\0' not in value, 'Native localized string contains NUL')
    return value


@dataclass(frozen=True)
class Row:
    key: int
    start: int
    end: int
    source: str

    @property
    def unit(self):
        return f'key-{self.key:016x}'


@dataclass(frozen=True)
class Table:
    name: str
    file_id: int
    shared_path_id: int
    rows: tuple


def object_table(raw):
    require(type(raw) is bytes and 56 <= len(raw) <= MAX_BYTES,'Expected bounded native StringTable object')
    reader = Reader(raw, 0)
    try:
        prefix = reader.take(28)
        require(prefix[12:16] == b'\x01\x00\x00\x00', 'Native StringTable header changed')
        name = string(reader)
        require(NAME.fullmatch(name) and string(reader) == 'en', 'Expected a native English StringTable')
        file_id, path = reader.number('i'), reader.number('q')
        require(file_id == 1 and path != 0 and reader.count() == 0,'Unknown StringTable shared pointer or metadata')
        count = reader.count(4096)
        rows = []
        keys = set()
        for _ in range(count):
            key = reader.number('q')
            start = reader.pos
            value = string(reader)
            end = reader.pos
            require(key > 0 and key not in keys and reader.count() == 0,'Unknown native key IDs or entry metadata')
            keys.add(key)
            rows.append(Row(key,start,end,value))
        require(reader.take(len(raw)-reader.pos) == TAIL,'Unknown English StringTable serialization tail')
    except (GameAssetError,UnicodeError,ValueError) as error:
        raise FormatError('layout','Unknown or truncated Unity Localization table') from error
    return Table(name,file_id,path,tuple(rows))


def masked(raw, table):
    result = bytearray()
    stop = 0
    for row in table.rows:
        result.extend(raw[stop:row.start])
        stop = row.end
    result.extend(raw[stop:])
    return bytes(result)


def editable(name, value):
    return (name != FONT_TABLE and bool(value) and not RUNTIME_REFERENCE.fullmatch(value.strip())
            and any(character.isalpha() for character in TOKENS.sub('',value)))


class StringTableText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise FormatError('config','Expected a stable English StringTable configuration') from error
        if dict(safe) != CONFIG:
            raise FormatError('config','Select the exact Collection English localization format')

    def parse(self, raw, config):
        self.validate_config(config)
        table = object_table(raw)
        units = tuple(Unit(row.unit,row.source,order=ordinal) for ordinal,row in enumerate(table.rows)
                      if editable(table.name,row.source))
        return Document(self.format_id,raw,units,table)

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError('snapshot','Expected the original English StringTable document')
        before = self.parse(document.raw,config)
        require(same(document,before),'Original StringTable snapshot changed')
        try:
            replacements = mapping(translations,4096)
        except ValueError as error:
            raise FormatError('mapping','StringTable replacements must be bounded') from error
        allowed = {row.unit:row for row in before.state.rows if editable(before.state.name,row.source)}
        require(same(document,before) and not set(replacements)-set(allowed),'Original StringTable or known field keys changed')
        changes = {}
        for key,target in replacements.items():
            row = allowed[key]
            require(type(target) is str and editable(before.state.name,target) and TOKENS.findall(target)==TOKENS.findall(row.source)
                    and all(ord(ch)>=32 or ch in '\r\n\t' for ch in target),'Targets must retain nonempty text and native formatting controls')
            if target == row.source:
                continue
            try:
                encoded = target.encode('utf8','strict')
            except UnicodeError as error:
                raise FormatError('encoding','StringTable targets require UTF-8 scalars') from error
            require(len(encoded)<=MAX_VALUE,'Localized value exceeds its byte limit')
            changes[key] = pack('<I',len(encoded))+encoded+bytes((-len(encoded)) % 4)
        if not changes:
            return before.raw
        out,start = bytearray(),0
        for row in before.state.rows:
            if row.unit not in changes:
                continue
            out.extend(before.raw[start:row.start])
            out.extend(changes[row.unit])
            start=row.end
        out.extend(before.raw[start:])
        require(len(out)<=MAX_BYTES,'Rebuilt StringTable exceeds its byte limit')
        result = bytes(out)
        fresh = self.parse(result,config)
        require(masked(before.raw,before.state)==masked(result,fresh.state)
                and [(u.key,u.source) for u in fresh.units]==[(u.key,replacements.get(u.key,u.source)) for u in before.units]
                and same(document,before),'Localized values or protected native table data differ on reopen')
        return result
