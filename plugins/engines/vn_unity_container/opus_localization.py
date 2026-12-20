# SPDX-License-Identifier: GPL-3.0-only
"""Exact English localization literals around immutable native control tokens.

Only the reviewed table names/English fields are selected. Row identities, other
locales, inline markup, Blackboard references, placeholders and line separators
remain opaque. No graph/script interpreter or game code is executed.
"""
from dataclasses import dataclass
from hashlib import sha256
from json import JSONDecoder, dumps
import re
import unicodedata
from scriptneko.sdk import Document, Unit, FormatError
from .simple_textasset import decode, encode
from .opus_story import Cursor, UID, split_projection
from .freeze import configuration, mapping
from .snapshot import same

VARIANT = 'opus-reviewed-localization-english-literals-v1'
FORMAT = 'vn_unity_container:opus-localization-english-literals'
TABLES = {
    'StoryLocalization': ('uid', ('Text_EN',)),
    'SheetMailLocalization': ('id', ('Title_EN', 'SenderName_EN', 'ReceiverName_EN', 'Content_EN', 'SenderJob_EN')),
    'SheetIncidentLocalization': ('id', ('AsOptionTitle_EN', 'NonDT_EN')),
    'SheetLocLocalization': ('id', ('Name_EN', 'InfoDesc_EN', 'Mass_EN', 'Revolution_EN', 'ViewDesc_EN', 'Faction_EN', 'InfoSupportText_EN', 'MarkerSupportText_EN', 'ViewSupportText_EN')),
    'SheetStoreLocalization': ('id', ('EnterMsg_EN', 'SelectMsg_EN', 'BulkMsg_EN', 'RestrictMsg_EN')),
    'StringDataLocalization': ('locKey', ('EN',)),
    'SheetItemsLocalization': ('id', ('Name_EN', 'Description_EN', 'ShopDesc_EN', 'MaterialHint_EN')),
    'SheetRecipeLocalization': ('id', ('Name_EN', 'BuildDescription_EN')),
    'SheetSubLocLocalization': ('id', ('Name_EN', 'SubLocContent_EN')),
    'SheetSecretLocLocalization': ('id', ('SecretName_EN', 'SecretInfoDesc_EN', 'SecretViewDesc_EN')),
}
# Blackboard square references are documented by the NodeCanvas author. Other
# control delimiters remain native, even where their runtime role is unknown.
# Each changed literal is forbidden to introduce a new control delimiter.
TOKENS = re.compile(r'<[^<>\r\n]{1,256}>|\[[^\[\]\r\n]{1,256}\]|\{[^{}\r\n]{1,128}\}|%[A-Za-z_][A-Za-z0-9_]*%|[@#^~|][A-Za-z_][A-Za-z0-9_]*|\\(?:[A-Za-z][A-Za-z0-9_]*|.)|\r\n|\r|\n|\t|[\[\]<>\\{}%#@|^~]')
LOC_REVOLUTION_TOKENS = re.compile(TOKENS.pattern + r'|\x08')
RESERVED = frozenset('[]<>\\{}%#@|^~')
MAX_SCRIPT = 4 * 1024**2
MAX_FIELDS = 100000


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Field:
    start: int
    end: int
    value: str
    parts: tuple


@dataclass(frozen=True)
class Snapshot:
    digest: bytes
    table: str
    fields: tuple
    units: tuple


def pieces(value, *, preserve_backspace=False):
    start = 0
    result = []
    tokenizer = LOC_REVOLUTION_TOKENS if preserve_backspace else TOKENS
    for token in tokenizer.finditer(value):
        if token.start() > start:
            result.append((start, token.start()))
        start = token.end()
    if start < len(value):
        result.append((start, len(value)))
    return tuple((a, b) for a, b in result if value[a:b].strip()
                 and not any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for c in value[a:b]))


class OpusLocalizationEnglish:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def config(config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Unstable OPUS localization configuration') from error
        if set(safe) != {'variant', 'table'} or safe['variant'] != VARIANT or safe['table'] not in TABLES:
            fail('config', 'Select an explicitly reviewed OPUS English localization table')
        return safe

    def validate_config(self, config):
        self.config(config)

    def parse(self, raw, config):
        config = self.config(config)
        table = config['table']
        prefix, body, speakers = split_projection(raw)
        if prefix and table != 'StoryLocalization':
            fail('metadata', 'Only the native story table admits actor projections')
        native = decode(body, max_script=MAX_SCRIPT)
        name_length = int.from_bytes(body[:4], 'little')
        if body[4:4 + name_length].decode('utf8') != table:
            fail('native_fields', 'Native TextAsset name differs from its selected table')
        cursor = Cursor(native.text)
        decoder = JSONDecoder()
        identity_key, selected = TABLES[table]
        fields, locations, units, identities = [], [], [], set()
        cursor.expect('[')
        ordinal = 0
        while not cursor.accept(']'):
            if ordinal >= 20000:
                fail('limit', 'OPUS row count exceeds its explicit native bound')
            cursor.expect('{')
            row_keys, identity, cells = set(), None, {}
            while not cursor.accept('}'):
                key, _, _ = cursor.string()
                if key in row_keys or key not in (identity_key, 'fields'):
                    fail('json', 'Unknown or duplicate OPUS row metadata')
                row_keys.add(key)
                cursor.expect(':')
                if key == 'fields':
                    cursor.expect('{')
                    while not cursor.accept('}'):
                        field, _, _ = cursor.string()
                        if field in cells or len(cells) >= 64:
                            fail('json', 'Duplicate or excessive localization fields')
                        cursor.expect(':')
                        cursor.next()
                        start = cursor.offset
                        try:
                            value, cursor.offset = decoder.raw_decode(native.text, start)
                        except ValueError as error:
                            raise FormatError('json', 'Invalid native localization value') from error
                        if value is not None and type(value) is not str:
                            fail('json', 'Native localization cells must remain strings or null')
                        cells[field] = (value, start, cursor.offset)
                        if cursor.next() != '}':
                            cursor.expect(',')
                else:
                    cursor.next()
                    try:
                        identity, cursor.offset = decoder.raw_decode(native.text, cursor.offset)
                    except ValueError as error:
                        raise FormatError('json', 'Invalid native row identity') from error
                if cursor.next() != '}':
                    cursor.expect(',')
            if row_keys != {identity_key, 'fields'}:
                fail('json', 'Incomplete native localization row')
            if identity_key == 'id':
                valid = type(identity) is int and -(2**31) <= identity < 2**31
            else:
                valid = type(identity) is str and 0 < len(identity) <= 256
                if identity_key == 'uid':
                    valid = valid and UID.fullmatch(identity) is not None
            if not valid or identity in identities:
                fail('json', 'Native localization identities are invalid or duplicated')
            identities.add(identity)
            if not set(selected) <= set(cells):
                fail('json', 'Selected native English fields are missing')
            for field in selected:
                value, start, end = cells[field]
                if value is None:
                    continue
                if len(value) > 65536:
                    fail('limit', 'Native English localization cell exceeds its bound')
                # A reviewed typed orbital-period display cell contains U+0008.
                # Retain that scalar as an opaque separator; do not interpret
                # or drop it, and do not admit it into any replacement literal.
                parts = pieces(value, preserve_backspace=table == 'SheetLocLocalization' and field == 'Revolution_EN')
                field_index = len(fields)
                fields.append(Field(start, end, value, parts))
                for part, (a, b) in enumerate(parts):
                    key = f'row-{ordinal:05d}:{field}:part-{part:04d}'
                    locations.append((key, field_index, part))
                    units.append(Unit(key, value[a:b], speaker=speakers.get(identity), order=len(units)))
                    if len(units) > MAX_FIELDS:
                        fail('limit', 'OPUS English literal count exceeds its bound')
            ordinal += 1
            if cursor.next() != ']':
                cursor.expect(',')
        if cursor.next():
            fail('json', 'Unknown content follows the native localization array')
        return Document(FORMAT, raw, tuple(units), Snapshot(sha256(raw).digest(), table, tuple(fields), tuple(locations)))

    def render(self, document, translations, config):
        config = self.config(config)
        if type(document) is not Document or document.format_id != FORMAT:
            fail('snapshot', 'Expected the original native OPUS localization document')
        current = self.parse(document.raw, config)
        if not same(document, current):
            fail('snapshot', 'Native OPUS localization snapshot changed')
        try:
            targets = mapping(translations, MAX_FIELDS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid English literal replacement map') from error
        known = {key: (field, part) for key, field, part in current.state.units}
        changes = {}
        for key, value in targets.items():
            if key not in known or type(value) is not str:
                fail('translation', 'Unknown native literal key or non-string target')
            if len(value) > 65536 or any(c in RESERVED or unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for c in value):
                fail('controls', 'Literal edits cannot introduce markup, placeholders or native controls')
            field, part = known[key]
            changes.setdefault(field, {})[part] = value
        prefix, body, _ = split_projection(document.raw)
        native = decode(body, max_script=MAX_SCRIPT)
        edits = []
        for index, replacements in changes.items():
            field = current.state.fields[index]
            value = field.value
            for part in sorted(replacements, reverse=True):
                a, b = field.parts[part]
                value = value[:a] + replacements[part] + value[b:]
            if value != field.value:
                edits.append((field.start, field.end, dumps(value, ensure_ascii=False)))
        if not same(document, current):
            fail('snapshot', 'Native OPUS snapshot changed during caller callbacks')
        if not edits:
            return document.raw
        text = native.text
        for start, end, value in sorted(edits, reverse=True):
            text = text[:start] + value + text[end:]
        result = prefix + encode(native, text, max_script=MAX_SCRIPT)
        fresh = self.parse(result, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [(u.key, targets.get(u.key, u.source), u.speaker) for u in current.units]:
            fail('controls', 'Edited native literal identities or protected controls changed')
        if not same(document, current):
            fail('snapshot', 'Native OPUS snapshot changed during rebuild')
        return result
