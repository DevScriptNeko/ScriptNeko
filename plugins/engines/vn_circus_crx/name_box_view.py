# SPDX-License-Identifier: GPL-3.0-only
"""Optional exact-edition Nightshade dialogue and literal name-box authoring."""

from bisect import bisect_right
from dataclasses import dataclass, replace
import re
from struct import pack_into
from unicodedata import category

from . import mes
from scriptneko.sdk import FormatError, Unit


FORMAT_ID = 'vn_circus_crx:nightshade-mes-literal-name-boxes'
VERSION = '1.0.0'
NAME_PREFIX = 'name-box-'
MAX_NAME_BYTES = 64
BASE_CODECS = {
    codec.variant: codec
    for codec in (
        mes.NightshadeMesChoices(), mes.NightshadeMesMenu(),
        mes.NightshadePolishChoices(), mes.NightshadePolishMenu(),
    )
}
SAFE_PUNCTUATION = frozenset(" '-’·・")


@dataclass(frozen=True)
class NameSlot:
    value: str
    start: int
    end: int


def _supported_name(value, wire):
    if (type(value) is not str or not value or value.strip() != value
            or not any(category(character)[0] == 'L' for character in value)
            or any(character not in SAFE_PUNCTUATION and category(character)[0] not in 'LMN'
                   for character in value)):
        return None
    try:
        native = mes.encode(value, wire)
    except FormatError:
        return None
    return native if len(native) <= MAX_NAME_BYTES else None


def instructions(raw, origin, wire):
    position = origin
    while position < len(raw):
        opcode = raw[position]
        if opcode <= wire.last_fixed_short or opcode > wire.last_string:
            start = position + 1
            end = position + (3 if opcode <= wire.last_fixed_short else 9)
            yield position, opcode, start, end, end
        else:
            start = position + (2 if opcode <= wire.last_prefixed_string else 1)
            end = raw.index(0, start)
            yield position, opcode, start, end, end + 1
            end += 1
        position = end


def _literal_slots(document, wire):
    dialogue_keys = {unit.key for unit in document.units if unit.key.startswith('line-')}
    slots = {}
    previous = None
    ordinal = 0
    for _, opcode, start, end, _ in instructions(document.raw, document.state.origin, wire):
        if opcode == wire.line_opcode:
            ordinal += 1
            line_key = f'line-{ordinal:06d}'
            if previous is not None and line_key in dialogue_keys:
                if _supported_name(previous.value, wire) is not None:
                    slots[f'{NAME_PREFIX}{ordinal:06d}'] = previous
        previous = (
            NameSlot(mes.text(document.raw[start:end], wire), start, end)
            if opcode == wire.name_opcode else None
        )
    return slots


def _format_settings(config):
    fields = dict(config)
    variant = fields.get('base_variant')
    stock = fields.get('stock_sha256')
    if (fields.keys() != {'base_variant', 'stock_sha256'} or type(variant) is not str
            or variant not in BASE_CODECS or type(stock) is not str
            or re.fullmatch('[0-9a-f]{64}', stock) is None):
        raise FormatError('config', 'Select an exact-source Nightshade name-box recipe')
    return BASE_CODECS[variant], stock, {'variant': variant}


class NightshadeNameBoxes:
    api_version = 1
    version = VERSION
    format_id = FORMAT_ID

    @staticmethod
    def validate_config(config):
        _format_settings(config)

    def parse(self, raw, config):
        codec, _, base_config = _format_settings(config)
        original = codec.parse(raw, base_config)
        units = original.units
        slots = _literal_slots(original, codec.wire)
        names = tuple(
            Unit(key, slot.value, order=len(units) + index)
            for index, (key, slot) in enumerate(slots.items())
        )
        return replace(original, format_id=FORMAT_ID, units=units + names)

    def render(self, document, translations, config):
        codec, stock, base_config = _format_settings(config)
        original = self.parse(document.raw, config)
        if original.digest != stock:
            raise FormatError('snapshot', 'Name-box authoring requires the original Nightshade source')

        if document != original or document.state != original.state:
            raise FormatError('snapshot', 'Nightshade name-box source snapshot changed')
        edits = dict(translations)
        if not edits.keys() <= {unit.key for unit in original.units}:
            raise FormatError('literal', 'Unknown Nightshade dialogue or name-box identity')
        base = codec.parse(document.raw, base_config)
        text_raw = codec.render(
            base, {key: value for key, value in edits.items() if not key.startswith(NAME_PREFIX)}, base_config,
        )
        current = codec.parse(text_raw, base_config)
        slots = _literal_slots(current, codec.wire)
        changes = {
            key: value for key, value in edits.items()
            if key.startswith(NAME_PREFIX) and value != slots[key].value
        }
        if not changes:
            return text_raw
        parts, ends, deltas = [], [], [0]
        cursor = current.state.origin
        for key, value in sorted(changes.items(), key=lambda record: slots[record[0]].start):
            slot = slots[key]
            encoded = _supported_name(value, codec.wire)
            if encoded is None:
                raise FormatError('literal', 'Use a plain native name of up to 64 encoded bytes')
            parts.extend((text_raw[cursor:slot.start], encoded))
            ends.append(slot.end)
            deltas.append(deltas[-1] + len(encoded) - (slot.end - slot.start))
            cursor = slot.end
        if len(text_raw) + deltas[-1] > mes.MAX_BYTES:
            raise FormatError('limit', 'Edited Nightshade script exceeds its byte budget')
        header = bytearray(text_raw[:current.state.origin])
        for index, label in enumerate(current.state.labels):
            offset = label & 0xffffff
            delta = deltas[bisect_right(ends, current.state.origin + offset - 3)]
            if not 0 <= offset + delta <= 0xffffff:
                raise FormatError('limit', 'Nightshade script jump offset exceeds its native field width')
            pack_into('<I', header, 4 + 4 * index, (label & 0xff000000) | (offset + delta))
        rebuilt = b''.join((header, *parts, text_raw[cursor:]))
        fresh = codec.parse(rebuilt, base_config)
        observed = _literal_slots(fresh, codec.wire)
        expected = {key: changes.get(key, slot.value) for key, slot in slots.items()}
        if {key: slot.value for key, slot in observed.items()} != expected:
            raise FormatError('metadata', 'Native Nightshade name-box readback differs')
        changed_roles = {key.replace(NAME_PREFIX, 'line-', 1): value for key, value in changes.items()}
        expected_lines = [
            replace(unit, speaker=changed_roles.get(unit.key, unit.speaker))
            for unit in current.units
        ]
        if tuple(expected_lines) != fresh.units:
            raise FormatError('metadata', 'Native Nightshade dialogue layout or unrelated role changed')
        return rebuilt
