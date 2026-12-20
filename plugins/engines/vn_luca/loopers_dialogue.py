"""Native LOOPERS voice attribution and position-aware English message edits.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

from .script import MAX_BYTES, MAX_RECORDS, _literal, _record_fields, _same

ID = 'vn_luca:loopers-dialogue'
VARIANT = 'loopers-english-voice-relocation-v1'
MAGIC = b'SNLOOPERS\0'
U32 = Struct('<I')
U16 = Struct('<H')
HEADER = Struct('<HBB')
SLOTS = Struct('<II')
FIXED = {0: 0, 1: 2, 3: 4}
MESSAGE = 36
LOCAL = {15, 19}
OTHER_JUMPS = {16, 17, 18, 21, 22}
MAX_VOICE_BYTES = 128 * 1024
CONTROLS = re.compile(r'(\$(?:\[|\]|b[14]?|A[02]?|d|w|e|S(?:000|040|056|060))|[<>\[\]%\n])')


def fail(code, message):
    raise FormatError(code, message)


def voice_roster(raw):
    if type(raw) is not bytes or not 4 <= len(raw) <= MAX_VOICE_BYTES:
        fail('bounds', 'LOOPERS native voice data exceeds its byte budget')
    count, = U32.unpack_from(raw)
    if not 1 <= count <= 16:
        fail('variant', 'LOOPERS voice character roster has an unexpected count')
    cursor, names = 4, []
    for _ in range(count):
        localized = []
        for _ in range(3):
            end = raw.find(b'\0', cursor, cursor + 240)
            if end <= cursor:
                fail('variant', 'LOOPERS native voice character name is missing')
            try:
                localized.append(raw[cursor:end].decode('utf8'))
            except UnicodeError:
                fail('encoding', 'LOOPERS voice character name is not UTF-8')
            cursor = end + 1
        name = localized[1]
        if len(name) > 120 or not name.isprintable():
            fail('variant', 'LOOPERS voice character label is invalid')
        names.append(name)
    if len(set(names)) != len(names) or cursor + SLOTS.size > len(raw):
        fail('variant', 'LOOPERS voice roster or table is incomplete')
    first, count = SLOTS.unpack_from(raw, cursor)
    cursor += SLOTS.size + count
    if not 1 <= first <= 65535 or not 1 <= count <= 65536 - first or cursor + 4 + 2 * count > len(raw):
        fail('bounds', 'LOOPERS native voice mask table exceeds its boundaries')
    size, = U32.unpack_from(raw, cursor)
    if size != count * 2:
        fail('variant', 'LOOPERS native voice mask count does not match its voice IDs')
    masks = tuple(mask for mask, in U16.iter_unpack(raw[cursor + 4:cursor + 4 + size]))
    if any(mask != 65535 and mask >= (1 << len(names)) for mask in masks):
        fail('variant', 'LOOPERS voice mask references a missing roster character')
    return tuple(names), first, masks


def project(scene, metadata):
    return MAGIC + U32.pack(len(metadata)) + metadata + scene


def unpack(raw):
    at = len(MAGIC)
    if (type(raw) is not bytes or not at + 12 <= len(raw) <= MAX_BYTES + MAX_VOICE_BYTES
            or not raw.startswith(MAGIC)):
        fail('variant', 'LOOPERS document requires its original voice metadata')
    size, = U32.unpack_from(raw, at)
    start = at + 4
    if not 1 <= size <= MAX_VOICE_BYTES or start + size + 4 > len(raw):
        fail('bounds', 'LOOPERS voice data overlaps its native document boundary')
    end = start + size
    return raw[:end], raw[end:], voice_roster(raw[start:end])


@dataclass(frozen=True, slots=True)
class Record:
    offset: int
    stop: int
    following: int
    opcode: int
    params: int


def records(raw, *, air=False):
    result, at = [], 0
    while at < len(raw):
        if at + HEADER.size > len(raw) or len(result) == MAX_RECORDS:
            fail('bounds', 'LOOPERS scenario record header exceeds its boundary')
        length, opcode, flag = HEADER.unpack_from(raw, at)
        stop = at + length
        following = stop + (length & 1)
        fixed = FIXED.get(flag)
        # AIR adds one header-only instruction. It cannot contain a relocation operand.
        air_marker = air and (opcode, flag, length) == (137, 0, HEADER.size)
        if fixed is None or length < HEADER.size + fixed or following > len(raw) or (opcode >= 137 and not air_marker):
            fail('variant', 'Unknown or truncated LOOPERS scenario record')
        result.append(Record(at, stop, following, opcode, at + HEADER.size + fixed))
        at = following
    return tuple(result)


def local_branches(raw, entries, *, allow_cross=False):
    starts = {row.offset for row in entries}
    branches = {}
    for row in entries:
        if row.opcode in OTHER_JUMPS and not (allow_cross and row.opcode in (21, 22)):
            fail('branch', 'LOOPERS chapter uses an unsupported inter-file or alternate jump')
        if row.opcode not in LOCAL:
            continue
        operand = row.stop - U32.size
        expected = row.params
        if row.opcode == 19:
            if operand - row.params < U16.size:
                fail('branch', 'LOOPERS conditional expression is truncated')
            length, = U16.unpack_from(raw, row.params)
            expected += 3 + (65536 - length)
        if operand != expected:
            fail('branch', 'LOOPERS local branch operand has an unsupported layout')
        target, = U32.unpack_from(raw, operand)
        if target not in starts:
            fail('branch', 'LOOPERS local branch does not target a native record boundary')
        branches[row.offset] = (operand, target)
    return branches


def editable(source, target):
    if type(target) is not str or not target:
        return False
    old, new = CONTROLS.split(source), CONTROLS.split(target)
    return (old[1::2] == new[1::2]
            and all(_literal(value) for value in (*old[::2], *new[::2]))
            and all(bool(before) == bool(after) for before, after in zip(old[::2], new[::2], strict=True)))


class LoopersDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit Windows LOOPERS English dialogue variant')

    def parse(self, raw, config):
        self.validate_config(config)
        _, native, (names, base, masks) = unpack(raw)
        entries = records(native)
        branches = local_branches(native, entries)
        fields, units = [], []
        for i, row in enumerate(entries):
            if row.opcode != MESSAGE:
                continue
            candidates = _record_fields(native, row.params, row.stop, MESSAGE)
            voice, = U16.unpack_from(native, row.params)
            if voice and not base <= voice < base + len(masks):
                fail('voice', 'LOOPERS message references a voice outside its original table')
            mask = masks[voice - base] if voice else 0
            speaker = names[mask.bit_length() - 1] if mask.bit_count() == 1 else None
            for lang, start, end, encoding, source in candidates:
                if lang == 'en' and source:
                    if encoding != 'utf-8':
                        fail('variant', 'LOOPERS English message uses an unqualified character encoding')
                    key = f'message-{i:06d}'
                    fields.append((key, i, start, end))
                    units.append(Unit(key, source, speaker=speaker, order=i))
        return Document(ID, raw, tuple(units), (entries, branches, tuple(fields)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected a LOOPERS document and its translation mapping')
        before = self.parse(document.raw, config)
        if not _same(document, before):
            fail('snapshot', 'LOOPERS scenario differs from its inspected projection')
        prefix, raw, _ = unpack(before.raw)
        entries, branches, fields = before.state
        originals = {u.key: u.source for u in before.units}
        if set(translations) - originals.keys():
            fail('key', 'LOOPERS translation does not name a native English message')
        edits = {}
        for key, i, start, end in fields:
            if key not in translations:
                continue
            target = translations[key]
            if target == originals[key]:
                continue
            if not editable(originals[key], target):
                fail('control', 'LOOPERS cannot alter or introduce an unqualified inline control')
            try:
                encoded = target.encode('utf8')
            except UnicodeError:
                fail('encoding', 'LOOPERS requires valid UTF-8 English replacements')
            if len(encoded) > 32768:
                fail('limit', 'LOOPERS translated message exceeds its native byte budget')
            edits[i] = (start, end, encoded)
        if not edits:
            return before.raw
        output, new_offsets = bytearray(), {}
        for i, row in enumerate(entries):
            new_offsets[row.offset] = len(output)
            if i not in edits:
                output.extend(raw[row.offset:row.following])
                continue
            start, end, encoded = edits[i]
            length = row.stop - row.offset + len(encoded) - (end - start)
            if length > 65535:
                fail('limit', 'LOOPERS edited record exceeds its native length field')
            output.extend(U16.pack(length))
            output.extend(raw[row.offset + 2:start - 2])
            output.extend(U16.pack(65536 - len(encoded)))
            output.extend(encoded)
            output.extend(raw[end:row.stop])
            if length & 1:
                output.extend(raw[row.stop:row.following] or b'\0')
        if len(output) > MAX_BYTES:
            fail('limit', 'LOOPERS scenario exceeds its native byte budget')
        for start, (operand, target) in branches.items():
            U32.pack_into(output, new_offsets[start] + operand - start, new_offsets[target])
        result = prefix + bytes(output)
        fresh = self.parse(result, config)
        expected = tuple((u.key, translations.get(u.key, u.source), u.speaker) for u in before.units)
        if tuple((u.key, u.source, u.speaker) for u in fresh.units) != expected:
            fail('projection', 'LOOPERS edit changed source speaker or message identity')
        return result
