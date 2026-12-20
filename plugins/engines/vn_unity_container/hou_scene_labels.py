# SPDX-License-Identifier: GPL-3.0-only
"""Exact Hou+ TextRefresher locale fields in the streamed texture container."""

from io import BytesIO
from struct import unpack_from
from unicodedata import category

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, Unit
from .archive import _aliases, _size
from .coffee2_stream_package import Coffee2StreamPackage, TextRecord, fail
from .corpse_factory import packed, string
from .freeze import configuration, mapping
from .mixed_package import MixedSerializedTexturePackageCodec, VARIANT


ASSET = 'HigurashiEp10_Data/sharedassets0.assets'
SIDECAR = ASSET + '.resS'
UNITY = '2019.4.40f1'
FORMAT = 'vn_unity_container:hou-plus-ui-label'
SCHEMA = 'hou-plus-2019-text-refresher-v1'
SCRIPT_ID = 231
KEY = 'menu-label'
LIMIT = 2048
LABEL_IDS = (1460, 1461, 1462, 1463, 1464, 1465, 1482, 1483, 1484, 1485, 1486, 1487, 1488, 1489, 1490, 1491,
             1601, 1641, 1642, 1643, 1644, 1645, 1649, 1650, 1651, 1652, 1838, 1854, 1880, 1892, 1909, 1910,
             1926, 1935, 1962, 1965, 1970, 1972, 1973, 1976)
MEMBERS = frozenset(f'class-114/path-p{key}.object' for key in LABEL_IDS)


def locale_index(locale):
    if locale not in ('en', 'ja'):
        raise FormatError('config', 'Select the exact English or Japanese menu field')
    return ('en', 'ja').index(locale)


def legitimate(value):
    return (type(value) is str and bool(value.strip()) and len(value.encode('utf-8', 'surrogatepass')) <= 768
            and all(character not in '<>{}' and not category(character).startswith('C') for character in value))


def parse_label(raw):
    if (type(raw) is not bytes or not 48 <= len(raw) <= LIMIT or unpack_from('<IiqI', raw, 12) != (1, 1, SCRIPT_ID, 0)
            or unpack_from('<iq', raw, 0)[0] != 0 or unpack_from('<q', raw, 4)[0] <= 0):
        raise FormatError('variant', 'Expected an exact Hou+ bilingual TextRefresher object')
    english, middle = string(raw, 32, 768)
    japanese, end = string(raw, middle, 768)
    if end != len(raw) or not all(map(legitimate, (english, japanese))):
        raise FormatError('literal', 'The label must be a complete plain native string')
    if raw != raw[:32] + packed(english) + packed(japanese):
        raise FormatError('variant', 'Expected canonical Unity string alignment')
    return (english, japanese)


class HouPlusLabel:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid Hou+ label configuration') from error
        if set(value) != {'variant', 'language'} or value['variant'] != SCHEMA:
            raise FormatError('config', 'Requires an exact Hou+ TextRefresher locale')
        locale_index(value['language'])

    def parse(self, raw, config):
        self.validate_config(config)
        index = locale_index(config['language'])
        values = parse_label(raw)
        return Document(FORMAT, raw, (Unit(KEY, values[index], order=0),), values)

    def render(self, document, translations, config):
        self.validate_config(config)
        index = locale_index(config['language'])
        if self.parse(document.raw, config) != document:
            raise FormatError('snapshot', 'The native bilingual label differs from the captured document')
        if any(key != KEY for key in translations):
            raise FormatError('keys', 'Select the original menu label key')
        if KEY not in translations:
            return document.raw
        translation = translations[KEY]
        if not legitimate(translation):
            raise FormatError('literal', 'A translated label must remain bounded plain text')
        values = list(document.state)
        values[index] = translation
        return document.raw[:32] + b''.join(map(packed, values))


class HouPlusLabelTexturePackage(Coffee2StreamPackage, MixedSerializedTexturePackageCodec):
    codec_id = 'vn_unity_container:hou-plus-labels-and-textures'
    version = '1.0.0'
    unity_versions, offset_format = (UNITY,), 'I'

    @staticmethod
    def validate_config(config):
        MixedSerializedTexturePackageCodec.validate_config(config)
        if dict(configuration(config)) != {'variant': VARIANT, 'unity_version': UNITY, 'asset_file': ASSET, 'resource_files': (SIDECAR,)}:
            fail('config', 'Select the exact Hou+ TextRefresher and texture group')

    def inspect(self, sources, config, *, context):
        try:
            config, sources = configuration(config), mapping(sources, 2)
            locale_index(context.source_locale)
        except (ValueError, FormatError) as error:
            fail('config', f'Invalid Hou+ native group: {error}')
        index = super().inspect(sources, config, context=context)
        assets = index.state.asset_index
        labels = []
        for member in assets.members:
            if member.name not in MEMBERS:
                continue
            offset = assets.state.data_offset + member.state.relative_offset
            if not 48 <= member.size <= LIMIT or member.state.class_id != 114:
                fail('variant', 'A declared Hou+ label differs from its original type or extent')
            try:
                parse_label(self.serialized.read(sources[ASSET], offset, member.size))
            except FormatError as error:
                fail('variant', f'The Hou+ object is not an exact bilingual label: {error}')
            labels.append(ArchiveMember(member.key, member.name, member.size, TextRecord(ASSET, offset, b'', b'')))
        if len(labels) != len(MEMBERS):
            fail('sources', 'A declared Hou+ bilingual label is missing')
        return ArchiveIndex(self.codec_id, index.members + tuple(labels), index.state)

    def max_text_replacement_size(self, entry):
        return LIMIT

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        selected = locale_index(context.source_locale)
        try:
            config = configuration(config)
            sources, outputs = mapping(sources, 2), mapping(outputs, 2)
            captured = dict(mapping(replacements))
        except ValueError as error:
            fail('mapping', f'Invalid Hou+ native rebuild: {error}')
        fresh = self.checked(sources, index, config, context)
        for key, incoming in captured.items():
            member = fresh.member(key)
            if type(member.state) is not TextRecord:
                continue
            if any(_aliases(incoming, other) for other in (*sources.values(), *outputs.values())):
                fail('stream', 'A native replacement cannot alias an input or output')
            size = _size(incoming)
            if not 48 <= size <= LIMIT:
                fail('limit', 'The translated Hou+ label exceeds its native byte bounds')
            old = self.serialized.read(sources[ASSET], member.state.offset, member.size)
            replacement = self.serialized.read(incoming, 0, size)
            self.check_label_replacement(old, replacement, selected)
            captured[key] = BytesIO(replacement)
        return super().rebuild(sources, index, captured, outputs, config, context=context)

    @staticmethod
    def check_label_replacement(old, new, selected):
        try:
            before, after = map(parse_label, (old, new))
        except FormatError as error:
            fail('metadata', f'Invalid edited Hou+ label: {error}')
        if old[:32] != new[:32] or (selected is not None and before[1-selected] != after[1-selected]):
            fail('metadata', 'A label edit cannot change its scene binding or other language')

    def validate_text_replacement(self, entry, original, raw):
        self.check_label_replacement(original, raw, None)
