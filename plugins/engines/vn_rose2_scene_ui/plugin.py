# SPDX-License-Identifier: GPL-3.0-only
"""Exact unmarked literals for one qualified Rose Guns Days 2 Unity locale."""

from collections.abc import Mapping
from dataclasses import dataclass
from struct import Struct, pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_rose2_scene_ui:language-swapper'
VARIANT = 'rose-guns-days-2-unity-ui-language-swapper-v1'
LABELS = ('en', 'jp', 'cns', 'cnt')
ELEMENTS = Struct('<iqIiqI')
MAX_TEXT_BYTES = 512
REVIEWED_GAME_OBJECTS = frozenset((6, 7, 11, 13, 18, 20, 22, 23, 28, 37, 45, 60, 63, 65, 71, 78, 105))


def valid(value):
    return type(value) is str and bool(value.strip()) and value.isprintable() and not any(char in value for char in '<>{}\\')


def encode_field(value):
    if not valid(value):
        raise FormatError('text', 'The Rose Guns Days UI field requires plain printable text')
    text = value.encode('utf-8', errors='strict')
    if not 0 < len(text) <= MAX_TEXT_BYTES:
        raise FormatError('limit', 'The Rose Guns Days UI text exceeds its native UTF-8 bound')
    return pack('<I', len(text)) + text + bytes(-len(text) % 4)


@dataclass(frozen=True, slots=True)
class UiComponent:
    header: bytes
    fields: tuple


class Rose2SceneUi:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'locale', 'game_object'}
                or config['variant'] != VARIANT or type(config['locale']) is not str or config['locale'] not in LABELS
                or type(config['game_object']) is not int or config['game_object'] not in REVIEWED_GAME_OBJECTS):
            raise FormatError('config', 'Select a reviewed Rose Guns Days 2 scene component and source language')

    def parse(self, raw, config):
        self.validate_config(config)
        if (type(raw) is not bytes or not ELEMENTS.size + 4 * 8 <= len(raw) <= ELEMENTS.size + 4 * (4 + MAX_TEXT_BYTES)
                or ELEMENTS.unpack_from(raw) != (0, config['game_object'], 1, 1, 1447, 0)):
            raise FormatError('variant', 'Rose Guns Days UI owner or language swapper binding differs')
        cursor, fields = ELEMENTS.size, []
        for _ in LABELS:
            if cursor + 4 > len(raw):
                raise FormatError('bounds', 'Missing native language field')
            size, = unpack_from('<I', raw, cursor)
            start = cursor + 4
            end = start + size
            cursor = (end + 3) & ~3
            if not 0 < size <= MAX_TEXT_BYTES or cursor > len(raw) or any(raw[end:cursor]):
                raise FormatError('bounds', 'Malformed native language field extent or alignment')
            try:
                text = raw[start:end].decode('utf-8', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'Native language field has invalid UTF-8') from error
            if not valid(text):
                raise FormatError('text', 'Native language field is outside the plain label scope')
            fields.append(text)
        if cursor != len(raw):
            raise FormatError('bounds', 'Unexpected bytes after the four native language fields')
        unit = Unit('ui-'+config['locale'], fields[LABELS.index(config['locale'])], order=0)
        return Document(ID, raw, (unit,), UiComponent(raw[:ELEMENTS.size], tuple(fields)))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping) or len(translations) > 1:
            raise FormatError('snapshot', 'Use one original Rose Guns Days serialized UI document')
        original = self.parse(document.raw, config)
        key = original.units[0].key
        frozen = dict(translations)
        if original != document or frozen.keys() - {key}:
            raise FormatError('snapshot', 'The Rose Guns Days UI snapshot or locale key changed')
        new = frozen.get(key, original.units[0].source)
        if new == original.units[0].source:
            return original.raw
        index = LABELS.index(config['locale'])
        fields = list(original.state.fields)
        fields[index] = new
        encoded = original.state.header + b''.join(encode_field(value) for value in fields)
        after = self.parse(encoded, config)
        if after.state.fields != tuple(fields):
            raise FormatError('structure', 'Native UI replacement changed a different field')
        return encoded


def setup(context):
    context.register_format(Rose2SceneUi())
