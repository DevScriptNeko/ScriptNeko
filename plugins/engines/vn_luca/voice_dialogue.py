"""Voice-linked English dialogue in the current LUCA Steam script editions.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document

from .loopers_dialogue import (MAGIC, MAX_VOICE_BYTES, MESSAGE, SLOTS, U16, U32,
                               editable, fail, local_branches, records)
from .script import MAX_BYTES, VARIANT as PLAIN, LucaScript, _read_string, _same

ID = 'vn_luca:voice-dialogue'
EDITIONS = {'air': (13, 2, ((65000, 13), (1, 25099), (55001, 9))),
            'kanon': (15, 2, ((65000, 15), (1, 15289), (55001, 33))),
            'lunaria': (6, 1, ((1, 3920),))}
PLAIN_CONFIG = {'variant': PLAIN, 'language': 'en'}
VARIANT = 'luca-english-voice-relocation-v1'


def voice_names(raw, edition):
    count, width, groups = EDITIONS[edition]
    if (type(raw) is not bytes or not 8 <= len(raw) <= MAX_VOICE_BYTES
            or SLOTS.unpack_from(raw) != (count, 3)):
        fail('variant', 'Unexpected native LUCA localized voice table')
    names, pos = [], 8
    for _ in range(count):
        localized = []
        for _ in range(3):
            end = raw.find(b'\0', pos, pos + 240)
            if end < pos:
                fail('bounds', 'LUCA original voice roster is truncated')
            try:
                localized.append(raw[pos:end].decode('utf8'))
            except UnicodeError:
                fail('encoding', 'LUCA original voice name requires UTF-8')
            pos = end + 1
        label = localized[1] or localized[0] or localized[2]
        if label and (len(label) > 120 or not label.isprintable()):
            fail('variant', 'LUCA native voice name is unqualified')
        names.append(label or None)
    linked = {}
    for expected in groups:
        if pos + SLOTS.size > len(raw) or SLOTS.unpack_from(raw, pos) != expected:
            fail('variant', 'Unexpected native LUCA voice ID range')
        base, amount = expected
        pos += SLOTS.size + amount
        size = amount * width
        if pos + 8 + size > len(raw) or U32.unpack_from(raw, pos)[0] != size:
            fail('bounds', 'LUCA voice mask plane exceeds its declared extent')
        pos += 4
        for i in range(amount):
            mask = int.from_bytes(raw[pos + i*width:pos + (i+1)*width], 'little')
            if mask not in (255, 65535) and mask >= 1 << count:
                fail('variant', 'LUCA native voice mask references an absent name')
            linked[base + i] = names[mask.bit_length() - 1] if mask.bit_count() == 1 else None
        pos += size
        extra, = U32.unpack_from(raw, pos)
        if extra != amount * 2:
            fail('variant', 'LUCA voice side table has unqualified length')
        pos += 4 + extra
    if pos > len(raw):
        fail('bounds', 'LUCA voice side table exceeds its native file')
    return linked


def split_project(raw):
    start = len(MAGIC) + U32.size
    if (type(raw) is not bytes or not start + 12 <= len(raw) <= MAX_BYTES + MAX_VOICE_BYTES
            or not raw.startswith(MAGIC)):
        fail('variant', 'LUCA linked scene requires its original voice table')
    length, = U32.unpack_from(raw, len(MAGIC))
    if not 8 <= length <= MAX_VOICE_BYTES or start + length + 4 > len(raw):
        fail('bounds', 'LUCA voice table crosses the native script boundary')
    stop = start + length
    return raw[:stop], raw[start:stop], raw[stop:]


def cross_calls(raw, entries):
    for row in entries:
        if row.opcode not in (21, 22):
            continue
        start = row.params + (2 if row.opcode == 22 else 0)
        end, field = _read_string(raw, start, row.stop, 'utf-8', 'filename')
        width = row.stop - end
        if width not in (0, 4) or not field[-1]:
            fail('branch', 'LUCA external script call has an unknown address layout')
        if width:
            yield end, field[-1], U32.unpack_from(raw, end)[0]
        else:
            yield None, field[-1], 0


def air_editable(source, target):
    """Keep the original AIR $n markers without interpreting them."""
    if type(target) is not str or not target:
        return False
    old, new = source.split('$n'), target.split('$n')
    return len(old) == len(new) and all(
        (not before and not after) or editable(before, after)
        for before, after in zip(old, new)
    )


class LucaVoiceDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'
    variant = VARIANT
    language = PLAIN_CONFIG['language']
    editions = EDITIONS

    def __init__(self):
        self.native = LucaScript()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'edition'}
                or config['variant'] != self.variant or type(config['edition']) is not str
                or config['edition'] not in self.editions):
            fail('config', 'Select an explicit English LUCA linked scenario edition')

    def parse(self, raw, config):
        self.validate_config(config)
        _, voice_data, native = split_project(raw)
        roster = voice_names(voice_data, config['edition'])
        special = self.parse_special(raw, native)
        if special is not None:
            return special
        scene = self.native.parse(native, {'variant': PLAIN, 'language': self.language})
        entries = records(native, air=config['edition'] == 'air')
        local = local_branches(native, entries, allow_cross=True)
        tuple(cross_calls(native, entries))
        units = []
        for unit in scene.units:
            row = entries[unit.order]
            speaker = roster.get(U16.unpack_from(native, row.params)[0]) if row.opcode == MESSAGE else None
            units.append(replace(unit, speaker=speaker))
        return Document(self.format_id, raw, tuple(units), (entries, local, scene.state.spans))

    def parse_special(self, raw, native):
        return None

    editable = staticmethod(editable)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected a LUCA linked document and its translation mapping')
        original = self.parse(document.raw, config)
        if not _same(document, original):
            fail('snapshot', 'LUCA linked document differs from its inspected projection')
        prefix, _, raw = split_project(original.raw)
        entries, local, fields = original.state
        units = {unit.key: unit for unit in original.units}
        if set(translations) - units.keys():
            fail('key', 'LUCA translation does not name a selected original text field')
        edits = {}
        for field in fields:
            if field.key not in translations:
                continue
            target = translations[field.key]
            if target == field.text:
                continue
            admit = air_editable if config['edition'] == 'air' else self.editable
            if not admit(field.text, target):
                fail('control', 'LUCA translation must preserve original inline controls')
            try:
                encoded = target.encode(field.encoding)
            except UnicodeError:
                fail('encoding', 'LUCA translation requires valid native Unicode')
            if len(encoded) > 32768:
                fail('limit', 'LUCA text exceeds its native byte budget')
            length = len(encoded) // 2 if field.encoding == 'utf-16-le' else 65536 - len(encoded)
            edits[units[field.key].order] = (field, U16.pack(length) + encoded)
        if not edits:
            return original.raw
        output, shifted = bytearray(), {}
        for i, row in enumerate(entries):
            shifted[row.offset] = len(output)
            if i not in edits:
                output.extend(raw[row.offset:row.following])
                continue
            field, replacement = edits[i]
            size = row.stop - row.offset + len(replacement) - 2 - (field.end - field.start)
            if size > 65535:
                fail('limit', 'LUCA edited record exceeds its native length')
            output.extend(U16.pack(size))
            output.extend(raw[row.offset + 2:field.start - 2])
            output.extend(replacement)
            output.extend(raw[field.end:row.stop])
            if size & 1:
                output.extend(raw[row.stop:row.following] or b'\0')
        if len(output) > MAX_BYTES:
            fail('limit', 'LUCA edited scenario exceeds its native byte budget')
        for start, (operand, target) in local.items():
            U32.pack_into(output, shifted[start] + operand - start, shifted[target])
        result = prefix + bytes(output)
        checked = self.parse(result, config)
        expected = tuple((u.key, translations.get(u.key, u.source), u.speaker) for u in original.units)
        if tuple((u.key, u.source, u.speaker) for u in checked.units) != expected:
            fail('projection', 'LUCA edit changed text identity or source attribution')
        return result
