# SPDX-License-Identifier: GPL-3.0-only
"""Bounded serializer for the exact Death Mark II secret effect text table."""
from dataclasses import dataclass
from struct import unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from .death_mark_ii import packed, string, valid_edit
from .freeze import mapping
from .snapshot import same


FORMAT = 'vn_unity_container:death-mark-ii-effect-text'
VARIANT = 'death-mark-ii-secret-effect-text-v1'
NATIVE_ID = -3885034499659537880
LOCALES = {'en': 0, 'ja': 1}
MAGIC = b'SN-DM2-EFFECT-TEXT-1\0'
NAME = 'SecretHorrorEffectTextDataTable'
MAX_SIZE = 64 * 1024
MAX_LITERAL = 4096


@dataclass(frozen=True)
class Field:
    start: int
    stop: int
    text: str


def read_effects(raw):
    if type(raw) is not bytes or not 64 <= len(raw) <= MAX_SIZE:
        raise FormatError('variant', 'Invalid Death Mark II secret effect text size')
    name, offset = string(raw, 28, 32)
    if name != NAME or offset + 4 > len(raw) or unpack_from('<I', raw, offset) != (6,):
        raise FormatError('variant', 'Invalid Death Mark II secret effect text table')
    offset += 4
    rows = {}
    for _ in range(6):
        if offset + 4 > len(raw):
            raise FormatError('bounds', 'Truncated Death Mark II secret effect ID')
        row_id, = unpack_from('<I', raw, offset)
        if row_id in rows:
            raise FormatError('variant', 'Duplicate Death Mark II secret effect ID')
        offset += 4
        fields = []
        for unused in range(2):
            start = offset
            text, offset = string(raw, offset, MAX_LITERAL)
            fields.append(Field(start, offset, text))
        rows[row_id] = tuple(fields)
    if offset != len(raw) or sum(not (en.text or ja.text) for en, ja in rows.values()) != 1:
        raise FormatError('variant', 'Unexpected Death Mark II secret effect table shape')
    return rows


def projected(raw, locale):
    read_effects(raw)
    return MAGIC + bytes((LOCALES[locale],)) + raw


def split(raw):
    if (type(raw) is not bytes or len(raw) <= len(MAGIC) or not raw.startswith(MAGIC)
            or raw[len(MAGIC)] not in LOCALES.values()):
        raise FormatError('variant', 'Invalid Death Mark II effect locale projection')
    return raw[len(MAGIC)], raw[len(MAGIC) + 1:]


def validate_native(old, new, active):
    prior, updated = read_effects(old), read_effects(new)
    if old[:28] != new[:28] or tuple(prior) != tuple(updated):
        raise FormatError('metadata', 'Death Mark II effect identities changed')
    for key, fields in prior.items():
        for locale, source in enumerate(fields):
            target = updated[key][locale]
            if source.text == target.text:
                continue
            if not source.text or locale != active or not valid_edit(source.text, target.text):
                raise FormatError('metadata', 'Death Mark II effect edit changed other locale, empty fields, or controls')


class DeathMarkEffects:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the exact Death Mark II effect text table')

    def parse(self, raw, config):
        self.validate_config(config)
        active, native = split(raw)
        rows = read_effects(native)
        units = tuple(Unit(str(key), fields[active].text, order=order)
                      for order, (key, fields) in enumerate(rows.items()) if fields[active].text)
        return Document(FORMAT, raw, units, (active, rows))

    def render(self, document, replacements, config):
        original = self.parse(document.raw, config)
        if not same(document, original):
            raise FormatError('snapshot', 'Native Death Mark II effect document changed')
        try:
            changes = mapping(replacements, 5)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid Death Mark II effect edit mapping') from error
        active, rows = original.state
        fields = {str(key): row[active] for key, row in rows.items() if row[active].text}
        if any(key not in fields or not valid_edit(fields[key].text, value) for key, value in changes.items()):
            raise FormatError('literal', 'Death Mark II effect edit must retain native controls')
        _, native = split(original.raw)
        chunks, cursor = [], 0
        for key, field in fields.items():
            target = changes.get(key, field.text)
            if target == field.text:
                continue
            try:
                encoded = packed(target)
            except UnicodeError as error:
                raise FormatError('encoding', 'Edited Death Mark II effect text must be UTF-8') from error
            if len(encoded) > MAX_LITERAL + 4:
                raise FormatError('limit', 'Death Mark II effect text exceeds its byte budget')
            chunks.extend((native[cursor:field.start], encoded))
            cursor = field.stop
        rebuilt = b''.join((*chunks, native[cursor:]))
        validate_native(native, rebuilt, active)
        return original.raw[:len(MAGIC) + 1] + rebuilt
