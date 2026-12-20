"""Root Letter scenario-gallery native text, keyed by display row ordinal.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
import re

from scriptneko.sdk import ArchiveMember, Document, FormatError, GameAssetError, Unit

from .freeze import mapping as capture
from .root_letter_assets import Binding
from .root_letter_dialogue import COLUMN, FOOTER, MARKER, MAX_BODY, MAX_STRING, QWORD, U32, unpack_textasset
from .root_letter_ui_assets import textasset_name
from .snapshot import same
from .root_letter_column_display import RootLetterColumnDispatch, RootLetterColumnDisplayAssets

FORMAT = 'vn_unity_container:root-letter-gallery-scenarios'
PACKAGE = 'vn_unity_container:root-letter-gallery-scenario-assets'
CONFIG = {'variant': 'root-letter-en-gallery-scenario-binl-v1'}
DATASETS = {
    6224: (1, 1580), 2476: (2, 1215), 2311: (3, 1028), 11078: (4, 1182), 6280: (5, 1112),
    7957: (6, 1096), 5826: (7, 1174), 7135: (8, 1044), 5653: (9, 1040), 3724: (10, 1055),
    3256: (11, 725), 10575: (12, 543), 12324: (13, 691), 8756: (14, 463), 1736: (15, 737),
    9671: (16, 443), 2961: (17, 608), 6666: (18, 454), 12653: (19, 574), 7355: (20, 300),
}
SCHEMAS = {f'dbGalleryScenario_{i:02d}'.encode('ascii'): n for i, n in DATASETS.values()}
COLUMN_METADATA = (5, 8, 0, 0, 0xffffffff, 0, 0)
MAX_OBJECT = 512 * 1024
PREFIX = re.compile(r'([^":\r\n]{1,55}): (?=["(])')
# These exact native display prefixes explicitly denote an individual. Keep their source spelling.
SPEAKERS = frozenset(('Protagonist', '◆Protagonist', 'Yukari', 'Watanabe', 'Tanaka', 'Shiori',
    'Misaki', 'Nozu', 'Riko', 'Omori', 'Professor Fumino', 'Kogumo', 'Tomoko', 'Genkichi',
    'Yuka', 'Haruka', 'Yoko', 'Sanpei', 'Bestie', 'Morita', 'Fatty', 'Four-Eyes',
    'Snappy', 'Aya', 'Shorty', 'Sugari', 'Yoshie', 'Captain', 'Nakamura', 'Kurai',
    'Receptionist', 'Marukoshi Auntie', 'Middle-Aged Woman', 'Matsui', 'Monkey', 'Old Woman',
    'Manager', 'Natsui', 'Sato', 'Hiroshi', 'Female Shop Assistant', 'Male Staff', 'Young Woman',
    "Misaki's Boss", 'Arisa', 'Bartender', 'Librarian', 'Mailman', 'Matsui', 'Michiko',
    'Onagi', 'Photographer', 'Shrine Maiden', 'Skipper', 'Teacher', 'Yuki', 'Waiter', 'Waitress'))
SPECIAL = {(3, 415): '#4', (7, 70): '#End'}


def fail(detail):
    raise FormatError('variant', detail)


def visible(text):
    return (type(text) is str and bool(text.strip())
            and all(c.isprintable() or c.isspace() and ord(c) >= 32 for c in text)
            and not any(c in text for c in '\\{}[]<>%'))


@dataclass(frozen=True, slots=True)
class Field:
    key: str
    position: int
    speaker: str | None
    prefix: str
    token: str


@dataclass(frozen=True, slots=True)
class Gallery:
    prefix: bytes
    body: bytes
    footer: tuple
    strings_at: int
    strings_end: int
    strings: tuple
    fields: tuple[Field, ...]


class RootLetterGalleryScenarios:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('Select the exact Root Letter English scenario gallery format')

    def parse(self, raw, config):
        self.validate_config(config)
        prefix, body = unpack_textasset(raw)
        name = textasset_name(raw)
        expected_rows = SCHEMAS.get(name)
        footer_at = len(body) - FOOTER.size
        footer = FOOTER.unpack_from(body, footer_at)
        at, count, stride, columns_at, columns, start, pool_count, encoding, *reserved = footer[8:]
        aligned = (count * 8 + 15) & ~15
        if (footer[:8] != MARKER or count != expected_rows or at or stride != 8 or columns_at != aligned
                or columns != 1 or start != columns_at + COLUMN.size or not start < footer_at
                or encoding != 1 or any(reserved) or not 1 <= pool_count <= 8192
                or any(body[count * stride:columns_at])):
            fail('Unexpected Root Letter scenario gallery table layout')
        if COLUMN.unpack_from(body, columns_at) != COLUMN_METADATA:
            fail('Unexpected Root Letter single-column descriptor')
        sequence = int(name[-2:])
        cursor, offsets = start, {}
        for _ in range(pool_count):
            last = body.find(b'\0', cursor, min(footer_at, cursor + MAX_STRING))
            if last < cursor:
                fail('Unterminated Root Letter gallery string')
            try:
                offsets[cursor-start] = body[cursor:last].decode('utf8', 'strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'Invalid UTF-8 gallery text') from error
            cursor = last + 1
        if not 0 <= footer_at - cursor < 16 or any(body[cursor:footer_at]):
            fail('Unexpected native gallery alignment')
        units, fields = [], []
        for i in range(1, count + 1):
            pos = (i - 1) * stride
            off, = QWORD.unpack_from(body, pos)
            if off not in offsets:
                fail('Gallery row points outside its native string table')
            text = offsets[off]
            if not text.strip():
                if not all(c.isprintable() or ord(c) >= 32 for c in text):
                    fail('Unexpected control in blank gallery row')
                continue
            token = SPECIAL.get((sequence, i), '')
            if not visible(text) or text.count('#') != bool(token) or (token and token not in text):
                fail('Unexpected Root Letter gallery control syntax')
            if token == '#End' and not text.endswith(token):
                fail('Preserve the native gallery end marker at the row suffix')
            match = PREFIX.match(text)
            actor = match[1] if match and match[1] in SPEAKERS else None
            display_prefix = match[0] if actor else ''
            key = f'row-{i}'
            units.append(Unit(key, text, speaker=actor, order=i-1))
            fields.append(Field(key, pos, actor, display_prefix, token))
        state = Gallery(prefix, body, footer, start, cursor, tuple(offsets.items()), tuple(fields))
        return Document(FORMAT, raw, tuple(units), state)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail('Expected a native gallery document')
        try:
            targets = capture(translations, max(SCHEMAS.values()))
        except ValueError as error:
            raise FormatError('mapping', 'Cannot capture the gallery replacements') from error
        original = self.parse(document.raw, config)
        if not same(original, document):
            fail('Gallery document snapshot changed')
        expected = {unit.key: unit.source for unit in original.units}
        if targets.keys() - expected.keys():
            fail('Unknown or blank gallery row')
        edits = {key: value for key, value in targets.items() if value != expected[key]}
        if not edits:
            return original.raw
        data = original.state
        output = bytearray(data.body[:data.strings_end])
        offsets = {text: off for off, text in data.strings}
        added = 0
        for field in data.fields:
            if field.key not in edits:
                continue
            value = edits[field.key]
            if not visible(value) or not value.startswith(field.prefix) or value.count('#') != bool(field.token):
                fail('Preserve the original gallery prefix and marker')
            if (field.token == '#End' and not value.endswith(field.token)) or (field.token and field.token not in value):
                fail('Preserve the original native gallery storage token')
            if value not in offsets:
                encoded = value.encode('utf8')
                if len(encoded) >= MAX_STRING or len(output) + len(encoded) + 16 + FOOTER.size > MAX_BODY:
                    fail('Gallery replacement exceeds its native byte budget')
                offsets[value] = len(output) - data.strings_at
                output.extend(encoded + b'\0')
                added += 1
            QWORD.pack_into(output, field.position, offsets[value])
        output.extend(bytes(-len(output) % 16))
        footer = list(data.footer)
        footer[14] += added
        output.extend(FOOTER.pack(*footer))
        raw = data.prefix + U32.pack(len(output)) + bytes(output) + bytes(4)
        actual = self.parse(raw, config)
        projection = [(u.key, edits.get(u.key, u.source), u.speaker) for u in original.units]
        if [(u.key,u.source,u.speaker) for u in actual.units] != projection:
            fail('Gallery edits changed the stable row projection or source speaker')
        return raw


class RootLetterGalleryDispatch(RootLetterColumnDispatch):
    def handler(self, raw):
        if textasset_name(raw) in SCHEMAS:
            return RootLetterGalleryScenarios(), CONFIG
        return super().handler(raw)


class RootLetterGalleryScenarioAssets(RootLetterColumnDisplayAssets):
    codec_id = PACKAGE
    dialogue_format = RootLetterGalleryDispatch

    def snapshot(self, sources, config, context):
        index, native, bindings = super().snapshot(sources, config, context)
        if config.get('resource', 'resources') != 'resources':
            return index, native, bindings
        source, _ = self.native_paths(config)
        members, admitted = list(index.members), set()
        for entry in native.members:
            row = entry.state
            if row.path_id not in DATASETS or row.class_id != 49:
                continue
            if row.size > MAX_OBJECT:
                raise GameAssetError('bounds', 'Native gallery object exceeds its byte budget')
            sequence, _ = DATASETS[row.path_id]
            name = f'dbGalleryScenario_{sequence:02d}'
            start = native.state.data_offset + row.relative_offset
            raw = self.archive.read(sources[source], start, row.size)
            if textasset_name(raw) != name.encode('ascii'):
                raise GameAssetError('variant', 'Native gallery PPtr has an unexpected object name')
            try:
                RootLetterGalleryScenarios().parse(raw, CONFIG)
            except FormatError as error:
                raise GameAssetError('variant', 'Native gallery object does not qualify') from error
            key = f'gallery-scenario-{row.ordinal:06d}'
            members.append(ArchiveMember(key, f'display/{name}--{row.path_id}.gallerybinl', row.size))
            bindings[key] = Binding(entry.key, start, row.size, None)
            admitted.add(row.path_id)
        if admitted != DATASETS.keys():
            raise GameAssetError('variant', 'The pinned Root Letter edition must include all 20 gallery objects')
        return replace(index, members=tuple(members)), native, bindings
