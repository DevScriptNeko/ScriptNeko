"""Native Root Letter place labels and conversation topic titles.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re
from struct import unpack_from

from scriptneko.sdk import ArchiveMember, Document, FormatError, GameAssetError, Unit

from .root_letter_assets import Binding
from .root_letter_dialogue import COLUMN, FOOTER, MARKER, MAX_BODY, MAX_STRING, QWORD, U32, literal, unpack_textasset
from .root_letter_ui_assets import RootLetterUIAssets, RootLetterUIDisplayText, textasset_name
from .root_letter_ui_strl import NativeUI
from .root_letter_gallery_scenario import RootLetterGalleryDispatch, RootLetterGalleryScenarioAssets
from .snapshot import same
from .freeze import mapping as capture

FORMAT = 'vn_unity_container:root-letter-area-chara'
PACKAGE = 'vn_unity_container:root-letter-area-chara-assets'
CONFIG = {'variant': 'root-letter-en-area-and-topic-columns-v1'}
SCHEMAS = {
    11573: (b'dbArea', 207, 440, 58,
            '89c390c95756aeecddbdc3934b0e2851b60ac85739d634df8043f0e834cc2e8b',
            ((8, 'area-name'), (360, 'click-01'))),
    9334: (b'dbChara', 308, 504, 63,
           '8449bb064b953d60a27c9c4126ced4113fdcd1ada569225e500a0e1f2e90a3ff',
           tuple((offset, f'hear-{i:02d}') for i, offset in enumerate(range(216, 481, 24), 1))),
}
BY_NAME = {spec[0]: spec[1:] for spec in SCHEMAS.values()}
MAX_MEMBER = 512 * 1024
MAX_COUNT = 1024
TOKEN = re.compile(r'#Name\[0\]|#4(?![0-9])')

def format_error(detail):
    raise FormatError('variant', detail)


def plain(text):
    return literal(text) and not any(c in TOKEN.sub('', text) for c in '#<>\\[]{}%')


class RootLetterAreaChara:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            format_error('Select the exact Root Letter place label or conversation topic table')

    def parse(self, raw, config):
        self.validate_config(config)
        prefix, body = unpack_textasset(raw)
        name_size, = U32.unpack_from(prefix)
        name = prefix[4:4 + name_size]
        footer_at = len(body) - FOOTER.size
        footer = FOOTER.unpack_from(body, footer_at)
        at, count, stride, columns_at, columns, start, string_count, encoding, *reserved = footer[8:]
        schema = BY_NAME.get(name)
        if schema is None:
            format_error('Unknown Root Letter place label or conversation topic table')
        expected_count, expected_stride, expected_cols, metadata_hash, exposed = schema
        if (footer[:8] != MARKER or count != expected_count or at or stride != expected_stride
                or columns_at != ((count * stride + 15) & ~15) or any(body[count*stride:columns_at])
                or columns != expected_cols or start != columns_at + columns * COLUMN.size
                or not start < footer_at or encoding != 1 or any(reserved) or not 1 <= string_count <= 8192):
            format_error('Unexpected Root Letter display table header')
        if sha256(body[columns_at:start]).hexdigest() != metadata_hash:
            format_error('Unexpected Root Letter place label or conversation topic column metadata')
        cursor, records = start, {}
        for _ in range(string_count):
            last = body.find(b'\0', cursor, min(footer_at, cursor + MAX_STRING))
            if last < cursor:
                format_error('Unterminated Root Letter script display string')
            try:
                records[cursor - start] = body[cursor:last].decode('utf8', 'strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'Invalid Root Letter script display UTF-8') from error
            cursor = last + 1
        if not 0 <= footer_at - cursor < 16 or any(body[cursor:footer_at]):
            format_error('Unexpected native Root Letter string alignment')
        seen, units, fields = set(), [], []
        for i in range(count):
            position = i * stride
            native_id, = unpack_from('<i', body, position)
            if native_id < 0 or native_id in seen:
                format_error('Unexpected Root Letter display row identity')
            seen.add(native_id)
            for offset, role in exposed:
                ref, = QWORD.unpack_from(body, position + offset)
                if ref not in records:
                    format_error('Unexpected Root Letter source column reference')
                value = records[ref]
                if not value.strip():
                    continue
                if not plain(value):
                    format_error('Unexpected Root Letter verified display value')
                key = f'{role}-{native_id}'
                units.append(Unit(key, value, order=len(units)))
                fields.append((key, position + offset, tuple(TOKEN.findall(value))))
        return Document(FORMAT, raw, tuple(units), NativeUI(prefix, body, footer, start, cursor,
                                                             tuple(records.items()), tuple(fields)))

    def render(self, document, translations, config):
        try:
            edits = capture(translations, MAX_COUNT)
        except ValueError as error:
            raise FormatError('mapping', 'Cannot capture Root Letter script text edits') from error
        if any(not plain(value) for value in edits.values()):
            format_error('Script display replacements require printable literal text')
        self.validate_config(config)
        if type(document) is not Document:
            format_error('Expected the original script display document')
        original = self.parse(document.raw, config)
        if not same(original, document):
            format_error('Script display snapshot changed before rendering')
        sources = {unit.key: unit.source for unit in original.units}
        if edits.keys() - sources.keys():
            format_error('Unknown script display row')
        changes = {key: text for key, text in edits.items() if sources[key] != text}
        if not changes:
            return original.raw

        native = original.state
        data = bytearray(native.body[:native.string_end])
        offsets = {text: at for at, text in native.strings}
        count = 0
        for name, position, tokens in native.fields:
            if name not in changes:
                continue
            value = changes[name]
            if tuple(TOKEN.findall(value)) != tokens:
                format_error('Preserve the original player-name and number tokens')
            if value not in offsets:
                encoded = value.encode('utf8')
                if len(encoded) >= MAX_STRING or len(data) + len(encoded) + 16 + FOOTER.size > MAX_BODY:
                    format_error('Script display replacement exceeds the native byte budget')
                offsets[value] = len(data) - native.string_start
                data.extend(encoded + b'\0')
                count += 1
            QWORD.pack_into(data, position, offsets[value])
        data.extend(bytes(-len(data) % 16))
        footer = list(native.trailer)
        footer[14] += count
        data.extend(FOOTER.pack(*footer))
        output = native.prefix + U32.pack(len(data)) + bytes(data) + bytes(4)
        fresh = self.parse(output, config)
        if [(u.key, u.source) for u in fresh.units] != [(u.key, edits.get(u.key, u.source)) for u in original.units]:
            format_error('Script display rebuild changed its native projection')
        return output

class RootLetterAreaCharaDispatch(RootLetterGalleryDispatch):
    def handler(self, raw):
        if textasset_name(raw) in BY_NAME:
            return RootLetterAreaChara(), CONFIG
        return super().handler(raw)


class RootLetterAreaCharaAssets(RootLetterGalleryScenarioAssets):
    codec_id = PACKAGE
    dialogue_format = RootLetterAreaCharaDispatch

    def snapshot(self, sources, config, context):
        index, native, bindings = super().snapshot(sources, config, context)
        if config.get('resource', 'resources') != 'resources':
            return index, native, bindings
        source, _ = self.native_paths(config)
        members, admitted = list(index.members), set()
        for member in native.members:
            row = member.state
            if row.path_id not in SCHEMAS or row.class_id != 49:
                continue
            start = native.state.data_offset + row.relative_offset
            if row.size > MAX_MEMBER:
                raise GameAssetError('bounds', 'Root Letter script display object exceeds its byte budget')
            name, *_ = SCHEMAS[row.path_id]
            raw = self.archive.read(sources[source], start, row.size)
            if textasset_name(raw) != name:
                raise GameAssetError('variant', 'Root Letter script display PPtr does not match its TextAsset name')
            try:
                RootLetterAreaChara().parse(raw, CONFIG)
            except FormatError as error:
                raise GameAssetError('variant', 'Root Letter script display field did not qualify') from error
            key = f'area-topic-{row.ordinal:06d}'
            members.append(ArchiveMember(key, f'display/{name.decode("ascii")}--{row.path_id}.areadb', row.size))
            bindings[key] = Binding(member.key, start, row.size, None)
            admitted.add(row.path_id)
        if admitted != SCHEMAS.keys():
            raise GameAssetError('variant', 'The pinned Root Letter edition must include both script TextAssets')
        return replace(index, members=tuple(members)), native, bindings
