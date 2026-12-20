"""Bounded native Circus MES story editing for two explicit Windows builds.

SPDX-License-Identifier: GPL-3.0-only
"""
from bisect import bisect_right
from dataclasses import dataclass, replace
import re
from struct import pack_into, unpack_from

from scriptneko.sdk import Document, FormatError, Unit
from scriptneko.sdk import decode_nightshade_shifted, encode_nightshade_shifted

FORMAT = 'vn_circus_crx:nightshade-mes'
VARIANT = 'nightshade-mes-0871-v1'
MAX_BYTES = 8 * 1024**2
CONTROLS = re.compile(r'@[ib-]|@|\$[A-Za-z]|[\x00-\x1f\x7f]')
DAL_SEGNO_FORMAT = 'vn_circus_crx:dal-segno-mes'
DAL_SEGNO_VARIANT = 'dal-segno-mes-a29a-v1'
DAL_SEGNO_CONTROLS = re.compile(r'@[A-Za-z][0-9]*|@|&[A-Za-z]|&|[\x00-\x1f\x7f]')


@dataclass(frozen=True)
class Wire:
    format_id: str
    signature: bytes
    last_fixed_short: int
    last_prefixed_string: int
    last_string: int
    name_opcode: int
    line_opcode: int
    shift: int
    speaker_symbol: str
    protagonist: str
    controls: re.Pattern
    voice_opcode: int = -1
    whitespace_envelope: bool = False
    choice_opcode: int = -1
    raw_menu_opcode: int = -1
    private_polish: bool = False

    @property
    def decode_bytes(self):
        return _TRANSLATIONS[self.shift][0]

    @property
    def encode_bytes(self):
        return _TRANSLATIONS[self.shift][1]


_TRANSLATIONS = {
    shift: (bytes((value + shift) % 256 for value in range(256)),
            bytes((value - shift) % 256 for value in range(256)))
    for shift in (1, 32)
}
NIGHTSHADE = Wire(FORMAT, b'\x71\x08\0', 0x2b, 0x33, 0x52, 0x4f, 0x50,
                  1, '$n', 'Enju', CONTROLS)
NIGHTSHADE_CHOICE_FORMAT = 'vn_circus_crx:nightshade-mes-choices'
NIGHTSHADE_CHOICES = Wire(NIGHTSHADE_CHOICE_FORMAT, b'\x71\x08\0', 0x2b, 0x33, 0x52, 0x4f, 0x50,
                          1, '$n', 'Enju', CONTROLS, choice_opcode=0x51)
NIGHTSHADE_MENU_FORMAT = 'vn_circus_crx:nightshade-mes-menu'
NIGHTSHADE_MENU = Wire(NIGHTSHADE_MENU_FORMAT, NIGHTSHADE.signature, 0x2b, 0x33, 0x52, 0x4f, 0x50,
                       1, '$n', 'Enju', CONTROLS, choice_opcode=0x51, raw_menu_opcode=0x43)
DAL_SEGNO = Wire(DAL_SEGNO_FORMAT, b'\x9a\xa2\0', 0x38, 0x4a, 0x62, 0x60, 0x61,
                32, '&n', 'Protagonist', DAL_SEGNO_CONTROLS, 0x46, True)
DAL_SEGNO_DISPLAY_FORMAT = 'vn_circus_crx:dal-segno-source-ui-and-choices'
DAL_SEGNO_DISPLAY_VARIANT = 'dal-segno-mes-a29a-source-ui-v1'
DAL_SEGNO_DISPLAY = replace(DAL_SEGNO, format_id=DAL_SEGNO_DISPLAY_FORMAT, choice_opcode=0x62, raw_menu_opcode=0x54)



@dataclass(frozen=True)
class State:
    origin: int
    labels: tuple
    spans: tuple


def fail(code, message):
    raise FormatError(code, message)


def text(raw, wire):
    try:
        decoded = raw.translate(wire.decode_bytes)
        return decode_nightshade_shifted(decoded) if wire.private_polish else decoded.decode('cp932', 'strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid Circus MES message encoding') from error


def parse(raw, wire=NIGHTSHADE):
    if type(raw) is not bytes or not 13 <= len(raw) <= MAX_BYTES:
        fail('bounds', 'Circus MES script exceeds the supported byte range')
    count = unpack_from('<I', raw)[0]
    origin = 7 + 6 * count
    if (not 0 < count <= 65535 or origin >= len(raw)
            or raw[origin - 3:origin] != wire.signature):
        fail('variant', 'Expected the selected Circus MES variant')
    labels = unpack_from(f'<{count}I', raw, 4)
    if any(label >> 24 not in (0, 128) for label in labels):
        fail('metadata', 'Unknown Circus MES label flags')

    units, spans, boundaries = [], [], [3]
    ordinal, choice, menu, speaker, position = 0, 0, 0, None, origin
    while position < len(raw):
        opcode = raw[position]
        if opcode <= wire.last_fixed_short or opcode > wire.last_string:
            end = position + (3 if opcode <= wire.last_fixed_short else 9)
            if end > len(raw):
                fail('bounds', 'Truncated Circus MES instruction')
        else:
            payload = position + (2 if opcode <= wire.last_prefixed_string else 1)
            terminator = raw.find(b'\0', payload)
            if terminator == -1:
                fail('bounds', 'Unterminated Circus MES operand')
            end = terminator + 1

        if opcode in (3, 4):
            if unpack_from('<H', raw, position + 1)[0] != len(boundaries):
                fail('metadata', 'Circus MES label ID does not match the native directory')
            boundaries.append(end - origin + 3)
        if opcode == wire.line_opcode:
            ordinal += 1
            value = text(raw[position + 1:end - 1], wire)
            if wire.whitespace_envelope:
                if not value.startswith('$') or not value.endswith('$'):
                    fail('metadata', 'Expected a Dal Segno message envelope')
                value = value[1:-1].replace('$', ' ')
            if value.strip():
                units.append(Unit(f'line-{ordinal:06d}', value, speaker=speaker, order=len(units)))
                spans.append((position + 1, end - 1))
        if opcode == wire.choice_opcode:
            choice += 1
            value = text(raw[position + 1:end - 1], wire)
            if wire.whitespace_envelope:
                if not value.startswith('$') or not value.endswith('$'):
                    fail('metadata', 'Expected a Dal Segno choice envelope')
                value = value[1:-1].replace('$', ' ')
            if value.strip():
                units.append(Unit(f'choice-{choice:06d}', value, order=len(units)))
                spans.append((position + 1, end - 1))
        if opcode == wire.raw_menu_opcode:
            menu += 1
            try:
                value = raw[position + 1:end - 1].decode('cp932', 'strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'Invalid unshifted Circus menu literal') from error
            if value.strip():
                units.append(Unit(f'menu-{menu:06d}', value, order=len(units)))
                spans.append((position + 1, end - 1))
        if opcode == wire.name_opcode:
            label = text(raw[position + 1:end - 1], wire).strip()
            if wire.whitespace_envelope:
                label = label.replace('$', ' ')
            if label == wire.speaker_symbol:
                speaker = wire.protagonist
            else:
                speaker = label if label and label not in ('???', '？？？') else None
        elif opcode != wire.voice_opcode:
            speaker = None
        position = end

    if tuple(boundaries) != tuple(label & 0xffffff for label in labels):
        fail('metadata', 'Circus MES label pointers do not match native instruction boundaries')
    return Document(wire.format_id, raw, tuple(units), State(origin, labels, tuple(spans)))


def encode(value, wire=NIGHTSHADE):
    if wire.whitespace_envelope:
        if '$' in value:
            fail('encoding', 'Dal Segno reserves the dollar sign for its native spacing')
        value = '$' + value.replace(' ', '$') + '$'
    try:
        unshifted = encode_nightshade_shifted(value) if wire.private_polish else value.encode('cp932', 'strict')
        raw = unshifted.translate(wire.encode_bytes)
    except UnicodeError as error:
        raise FormatError('encoding', 'Edited text must be representable in the native CP932 charset') from error
    if not raw or len(raw) > 65535 or b'\0' in raw or text(raw, wire) != value:
        fail('encoding', 'Edited Circus MES text has no exact native representation')
    return raw


class CircusMes:
    api_version = 1
    version = '1.0.0'

    @classmethod
    def validate_config(cls, config):
        if dict(config) != {'variant': cls.variant}:
            fail('config', 'Select the exact Circus MES profile')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw, self.wire)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail('snapshot', 'Expected an original Circus MES script')
        baseline = parse(document.raw, self.wire)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'Circus MES snapshot changed')
        edits = dict(translations)
        if not edits.keys() <= {unit.key for unit in baseline.units}:
            fail('literal', 'Unknown Circus MES dialogue identity')
        parts, ends, deltas = [], [], [0]
        state = baseline.state
        cursor = state.origin
        for unit, (start, end) in zip(baseline.units, state.spans, strict=True):
            value = edits.get(unit.key, unit.source)
            if (type(value) is not str or not value.strip()
                    or self.wire.controls.findall(value) != self.wire.controls.findall(unit.source)):
                fail('literal', 'Circus MES dialogue edits must preserve native controls')
            if value == unit.source:
                continue
            if unit.key.startswith('menu-'):
                try:
                    raw = value.encode('cp932', 'strict')
                except UnicodeError as error:
                    raise FormatError('encoding', 'Edited menu text must use CP932') from error
                if not raw or b'\0' in raw or len(raw) > 65535 or raw.decode('cp932') != value:
                    fail('encoding', 'Edited Circus menu text has no exact native representation')
            else:
                raw = encode(value, self.wire)
            parts.extend((baseline.raw[cursor:start], raw))
            cursor = end
            ends.append(end)
            deltas.append(deltas[-1] + len(raw) - (end - start))
        if not parts:
            return baseline.raw
        if len(baseline.raw) + deltas[-1] > MAX_BYTES:
            fail('limit', 'Edited Circus MES script exceeds its byte budget')
        header = bytearray(baseline.raw[:state.origin])
        for index, label in enumerate(state.labels):
            offset = label & 0xffffff
            delta = deltas[bisect_right(ends, state.origin + offset - 3)]
            pack_into('<I', header, 4 + 4 * index, (label & 0xff000000) | (offset + delta))
        rebuilt = b''.join((header, *parts, baseline.raw[cursor:]))
        fresh = parse(rebuilt, self.wire)
        expected = [(unit.key, edits.get(unit.key, unit.source), unit.speaker) for unit in baseline.units]
        if [(unit.key, unit.source, unit.speaker) for unit in fresh.units] != expected:
            fail('metadata', 'Native Circus MES write changed a dialogue identity')
        return rebuilt


class NightshadeMes(CircusMes):
    format_id = FORMAT
    variant = VARIANT
    wire = NIGHTSHADE


class NightshadeMesChoices(NightshadeMes):
    format_id = NIGHTSHADE_CHOICE_FORMAT
    variant = 'nightshade-mes-0871-story-and-choices-v2'
    wire = NIGHTSHADE_CHOICES


class NightshadeMesMenu(CircusMes):
    format_id = NIGHTSHADE_MENU_FORMAT
    variant = 'nightshade-mes-0871-shared-menus-v1'
    wire = NIGHTSHADE_MENU


class DalSegnoMes(CircusMes):
    format_id = DAL_SEGNO_FORMAT
    variant = DAL_SEGNO_VARIANT
    wire = DAL_SEGNO

class DalSegnoSourceUiAndChoices(DalSegnoMes):
    format_id = DAL_SEGNO_DISPLAY_FORMAT
    variant = DAL_SEGNO_DISPLAY_VARIANT
    wire = DAL_SEGNO_DISPLAY


class NightshadePolishChoices(NightshadeMesChoices):
    format_id = 'vn_circus_crx:nightshade-mes-choices-pl'
    variant = 'nightshade-story-and-choices-pl-v1'
    wire = replace(NIGHTSHADE_CHOICES, format_id=format_id, private_polish=True)

class NightshadePolishMenu(NightshadeMesMenu):
    format_id = 'vn_circus_crx:nightshade-mes-menu-pl'
    variant = 'nightshade-menu-pl-v1'
    wire = replace(NIGHTSHADE_MENU, format_id=format_id, private_polish=True)
