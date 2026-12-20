# SPDX-License-Identifier: GPL-3.0-only
"""Combine exact Higurashi Ch.5–8 text refresher objects with existing textures."""

from dataclasses import dataclass
from io import BytesIO
from tempfile import TemporaryFile

from plugins.vn_higurashi56_unity.native import StockTextures as MidTextures
from plugins.vn_higurashi78_unity.native import StockTextures as LateTextures
from plugins.vn_higurashi_earlier_scene_labels.labels import fields, visible
from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.corpse_factory import packed
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.snapshot import same
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit


OWNER = 'vn_higurashi_later_scene_labels'
FORMAT = OWNER + ':bilingual-label'
PACKAGE = OWNER + ':labels-and-stock-textures'
KEY = 'menu-label'


@dataclass(frozen=True, slots=True)
class Edition:
    chapter: int
    script_pointer: tuple[int, int]
    objects: frozenset[int]


EDITIONS = {
    '577480': Edition(5, (1, 301), frozenset((1272,1273,1274,1275,1294,1295,1300,1301,1306,1309,1310,1313,
        1318,1319,1436,1481,1486,1487,1492,1497,1502,1503,1504,1505))),
    '668350': Edition(6, (1, 301), frozenset((1267,1268,1269,1270,1289,1290,1295,1296,1301,1304,1305,1308,
        1313,1314,1431,1473,1478,1479,1484,1489,1494,1495,1496,1497))),
    '1034940': Edition(7, (1, 302), frozenset((1277,1278,1279,1280,1299,1300,1305,1306,1311,1314,1315,1318,
        1323,1324,1441,1483,1488,1489,1494,1499,1504,1505,1506,1507))),
    '1243670': Edition(8, (1, 318), frozenset((1405,1406,1407,1408,1427,1428,1433,1434,1439,1442,1443,1446,
        1451,1452,1569,1611,1616,1617,1622,1627,1632,1633,1634,1635,1636,1637))),
}


def locale_config(config):
    values = configuration(config)
    if set(values) != {'edition', 'language'} or values['edition'] not in EDITIONS or values['language'] not in ('en', 'ja'):
        raise ValueError('Expected an exact installed chapter and one editable language')
    return EDITIONS[values['edition']], ('en', 'ja').index(values['language'])


class MenuLabel:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def validate_config(self, config):
        try:
            locale_config(config)
        except (TypeError, ValueError, KeyError) as error:
            raise FormatError('config', 'Invalid chapter label language or edition') from error

    def parse(self, raw, config):
        self.validate_config(config)
        edition, locale = locale_config(config)
        words = fields(raw, edition)
        return Document(FORMAT, raw, (Unit(KEY, words[locale], order=0),), words)

    def render(self, document, translations, config):
        if self.parse(document.raw, config) != document or set(translations) - {KEY}:
            raise FormatError('snapshot', 'Expected the exact source menu label')
        if KEY not in translations:
            return document.raw
        if not visible(translations[KEY]):
            raise FormatError('literal', 'Enter one bounded plain-text label')
        _, locale = locale_config(config)
        words = list(document.state)
        words[locale] = translations[KEY]
        return document.raw[:32] + b''.join(map(packed, words))


class LabelTextures:
    api_version, version, codec_id = 2, '1.0.0', PACKAGE
    can_write = True

    @staticmethod
    def settings(config):
        try:
            native = dict(configuration(config))
            edition, locale = locale_config({key: native.pop(key) for key in ('edition', 'language')})
            texture = (MidTextures if edition.chapter in (5, 6) else LateTextures)()
            asset = f'HigurashiEp0{edition.chapter}_Data/sharedassets0.assets'
            if native['asset_file'] != asset or tuple(native['resource_files']) != (asset + '.resS',):
                raise ValueError('Expected the chapter shared assets and stream sidecar')
        except (TypeError, ValueError, KeyError) as error:
            raise GameAssetError('config', 'Invalid chapter menu and texture group') from error
        return texture, native, edition, locale

    def validate_config(self, config):
        texture, native, _, _ = self.settings(config)
        texture.validate_config(native)

    def validate_context(self, config, *, context):
        texture, native, _, locale = self.settings(config)
        if context.source_locale != ('en', 'ja')[locale]:
            raise GameAssetError('locale', 'Select the source language of this chapter recipe')
        texture.validate_context(native, context=context)

    @staticmethod
    def labels(archive, edition):
        chosen = {member.state.path_id: member for member in archive.members if member.state.path_id in edition.objects}
        if chosen.keys() != edition.objects or any(member.state.class_id != 114 for member in chosen.values()):
            raise GameAssetError('variant', 'Exact TextRefresher members were not found')
        return chosen

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        texture, native, edition, _ = self.settings(config)
        primary = texture.inspect(sources, native, context=context)
        archive = primary.state.asset_index
        documents = []
        for path_id, member in sorted(self.labels(archive, edition).items()):
            position = archive.state.data_offset + member.state.relative_offset
            data = texture.serialized.read(sources[native['asset_file']], position, member.size)
            fields(data, edition)
            documents.append(ArchiveMember(f'labels/{path_id}', f'labels/{path_id}.object', member.size, position))
        return ArchiveIndex(self.codec_id, (*primary.members, *documents), primary)

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if type(index) is not ArchiveIndex or not same(index, fresh):
            raise GameAssetError('conflict', 'Chapter package differs from the approved snapshot')
        return fresh

    def read_member(self, sources, index, member_key, output, config, *, context):
        texture, native, edition, _ = self.settings(config)
        fresh = self.checked(sources, index, config, context)
        member = fresh.member(member_key)
        if not member_key.startswith('labels/'):
            texture.read_member(sources, fresh.state, member_key, output, native, context=context)
            return
        source = sources[native['asset_file']]
        if _size(output) or any(_aliases(stream, output) for stream in sources.values()):
            raise GameAssetError('stream', 'Label output must be empty and distinct')
        data = texture.serialized.read(source, member.state, member.size)
        fields(data, edition)
        _write(output, data)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        texture, native, edition, locale = self.settings(config)
        try:
            sources, outputs, replacements = (mapping(value) for value in (sources, outputs, replacements))
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid chapter stream sets') from error
        fresh = self.checked(sources, index, config, context)
        asset = native['asset_file']
        if set(sources) != set(outputs) or len(replacements) > len(fresh.members):
            raise GameAssetError('sources', 'Chapter rebuild needs complete source and output groups')
        out = tuple(outputs.values())
        if any(_size(stream) for stream in out) or _aliases(*out) or any(
            _aliases(left, right) for left in sources.values() for right in out
        ):
            raise GameAssetError('stream', 'Chapter outputs must be empty and independent')
        labels, images = {}, {}
        for key, replacement in replacements.items():
            member = fresh.member(key)
            if not key.startswith('labels/'):
                images[key] = replacement
                continue
            width = _size(replacement)
            if not 48 <= width <= 2048 or any(_aliases(replacement, stream) for stream in (*sources.values(), *out)):
                raise GameAssetError('stream', 'Invalid chapter label replacement stream')
            edited = texture.serialized.read(replacement, 0, width)
            original = texture.serialized.read(sources[asset], member.state, member.size)
            before, after = fields(original, edition), fields(edited, edition)
            if edited[:32] != original[:32] or after[1-locale] != before[1-locale]:
                raise GameAssetError('metadata', 'Replacement must preserve the label binding and other language')
            if edited != original:
                labels[int(key.split('/')[-1])] = BytesIO(edited)
        if not labels:
            texture.rebuild(sources, fresh.state, images, outputs, native, context=context)
            return
        config_native = texture.serialized_config(native)
        with TemporaryFile() as intermediate:
            texture.rebuild(sources, fresh.state, images, {**outputs, asset: intermediate}, native, context=context)
            revised = texture.serialized.inspect(intermediate, config_native)
            selected = self.labels(revised, edition)
            texture.serialized.rebuild(intermediate, revised, {selected[key].key: body for key,body in labels.items()},
                                       outputs[asset], config_native)
