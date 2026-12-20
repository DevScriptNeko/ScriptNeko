# SPDX-License-Identifier: GPL-3.0-only
"""Edit the exact empty and malformed-key English scenario CSV records."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO, StringIO
import csv
import re

from plugins.vn_unity_container.archive import _aliases, _size
from plugins.vn_unity_container.freeze import mapping
from plugins.vn_unity_container.love_money_package import LOCALIZATION, SCENARIO, LoveMoneyPackage, fail
from plugins.vn_unity_container.love_money_text import MAGIC, OBJECT_LIMIT, plain, project, unpack, valid_edit
from plugins.vn_unity_container.simple_textasset import decode, encode
from plugins.vn_unity_container.snapshot import same
from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError, NativePackageContext, Unit

from . import english_fallback as empty


ARCHIVE = 'vn_love_money_english_fallback_supplement:linked-two-english-scenario-repairs'
FORMAT = 'vn_love_money_english_fallback_supplement:two-english-scenario-repairs'
VARIANT = 'love-money-unity6-english-key-repair-and-empty-value-v1'
PADDED_SCENE = 'el/day17.csv'
PADDED_ROW = 'text17380'
PADDED_NATIVE_KEY = PADDED_ROW + '\r\n'
PADDED_PREFIX = b'\x05\0\0\0day17\0\0\0'
PADDED_LINE_PIN = '4ce0ab75a832561068391d39a8720f940565d60fbc1593c14c69a951965fce39'
PADDED_PATTERN = re.compile(r'(?m)^"text17380(\r\n)?";([^\r\n]*)(?=\r?$)')
SCENES = {empty.SCENE: empty.ROW, PADDED_SCENE: PADDED_ROW}


def configured(config):
    if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
        raise FormatError('config', 'Select the exact two English scenario CSV values')


def parse_data(raw):
    localized, scenario = unpack(raw)
    native, source = decode(localized), decode(scenario)
    if native.prefix != PADDED_PREFIX:
        native, scenario, span, fallback, current = empty.parse_data(raw)
        return empty.ROW, native, scenario, span, fallback, current
    lines = [line for line in source.text.splitlines() if line.lstrip().startswith(PADDED_ROW + ':')]
    if source.prefix != native.prefix or len(lines) != 1 or sha256(lines[0].encode()).hexdigest() != PADDED_LINE_PIN:
        raise FormatError('snapshot', 'The authored declaration for the padded key changed')
    matches = tuple(PADDED_PATTERN.finditer(native.text))
    if len(matches) != 1:
        raise FormatError('snapshot', 'Expected the exact quoted English key or its one repaired spelling')
    match, = matches
    try:
        row, = csv.reader(StringIO(match[0], newline=''), delimiter=';', strict=True)
        if len(row) != 2 or row[0] != PADDED_ROW + (match[1] or ''):
            raise FormatError('metadata', 'The padded English scenario row changed identity')
        conflicts = sum(bool(fields) and fields[0].lower().strip() == PADDED_ROW for fields in
            csv.reader(StringIO(native.text, newline=''), delimiter=';', strict=True))
    except (ValueError, csv.Error) as error:
        raise FormatError('metadata', 'Invalid English translation cell') from error
    if conflicts != 1:
        raise FormatError('metadata', 'The English CSV contains a duplicate normalized key')
    cell = row[1]
    if len(cell) < 2 or cell[0] != '"' or cell[-1] != '"' or not plain(cell[1:-1]):
        raise FormatError('literal', 'The padded English row requires one authored text value')
    return PADDED_ROW, native, scenario, match.span(2), None, cell[1:-1]


def replace_field(raw, value):
    key, native, scenario, (start, end), fallback, current = parse_data(raw)
    if key == empty.ROW:
        return empty.replace_field(raw, value)
    if len(value) > 65536 or not valid_edit(current, value):
        raise FormatError('literal', 'The localized cell must preserve the authored scenario controls')
    if value == current:
        return raw
    cell = '"' + ('"' + value + '"').replace('"', '""') + '"'
    prefix = native.text[:start]
    physical_key = '"' + PADDED_NATIVE_KEY + '";'
    if prefix.endswith(physical_key):
        prefix = prefix[:-len(physical_key)] + '"' + PADDED_ROW + '";'
    return project(encode(native, prefix + cell + native.text[end:]), scenario)


class EnglishCsvSupplementText:
    api_version, format_id, version = 1, FORMAT, '1.0.0'
    validate_config = staticmethod(configured)

    def parse(self, raw, config):
        configured(config)
        key, _, _, _, fallback, current = parse_data(raw)
        return Document(self.format_id, raw, (Unit(key, current if current is not None else fallback, order=0),), None)

    def render(self, document, translations, config):
        configured(config)
        try:
            changes = mapping(translations, 1)
        except ValueError as error:
            raise FormatError('mapping', 'Expected one bounded localized field') from error
        if type(document) is not Document or not same(self.parse(document.raw, config), document):
            raise FormatError('snapshot', 'Expected the original English exception projection')
        unit, = document.units
        if set(changes) - {unit.key}:
            raise FormatError('key', 'The requested field belongs to a different English scene')
        value = changes.get(unit.key)
        if value is None or value == unit.source:
            return document.raw
        if type(value) is not str:
            raise FormatError('literal', 'The localized field must be text')
        return replace_field(document.raw, value)


class EnglishCsvSupplementArchive(LoveMoneyPackage):
    codec_id = ARCHIVE

    @staticmethod
    def validate_config(config):
        try:
            configured(config)
        except FormatError as error:
            raise GameAssetError('config', 'Select the exact English scenario exceptions') from error

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            fail('context', 'The two sets of exceptional keys belong to English')

    def index(self, opened):
        base = super().index(opened)
        filtered = tuple(member for member in base.members if member.name in SCENES)
        if len(filtered) != len(SCENES):
            fail('scope', 'The required English exception scenes are unavailable')
        return ArchiveIndex(self.codec_id, filtered, base.state)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        self.validate_context(config, context=context)
        streams, sinks = self.streams(sources), self.streams(outputs)
        fresh, opened = self.checked(streams, index)
        try:
            wanted = mapping(replacements, len(SCENES))
        except ValueError as error:
            raise GameAssetError('mapping', 'Expected up to two bounded English scene replacements') from error
        if (set(wanted) - {member.key for member in fresh.members}
                or any(_size(sink) for sink in sinks.values())
                or any(_aliases(sink, stream) for sink in sinks.values() for stream in streams.values())):
            fail('stream', 'The reconstruction requires independent empty streams')
        edits = {}
        for key, stream in wanted.items():
            if any(_aliases(stream, other) for other in (*streams.values(), *sinks.values())):
                fail('stream', 'A replacement cannot alias a native stream')
            member = fresh.member(key)
            state = member.state
            original = self.text(opened[0], state.localized_key)
            source = self.text(opened[1], state.scenario_key)
            baseline = project(original, source)
            count = _size(stream)
            if not len(MAGIC) + 20 <= count <= len(MAGIC) + 4 + 2 * OBJECT_LIMIT:
                fail('limit', 'The localized replacement exceeds the native byte budget')
            payload = self.archive.bundle._read(stream, 0, count)
            if self.archive.bundle._read(stream, 0, count) != payload or _size(stream) != count:
                fail('snapshot', 'The English replacement changed during capture')
            if payload == baseline:
                continue
            try:
                native_key, *_unused, candidate = parse_data(payload)
                if native_key != SCENES[member.name] or candidate is None or replace_field(baseline, candidate) != payload:
                    raise FormatError('literal', 'Only the chosen CSV value may change')
                localized, _ = unpack(payload)
            except FormatError as error:
                raise GameAssetError('metadata', 'Invalid English scenario replacement') from error
            edits[state.localized_key] = BytesIO(localized)
        self.archive.rebuild(streams[LOCALIZATION], opened[0][0], edits, sinks[LOCALIZATION], self.config)
        self.archive.rebuild(streams[SCENARIO], opened[1][0], {}, sinks[SCENARIO], self.config)
        self.checked(streams, index)
