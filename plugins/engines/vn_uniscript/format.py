"""Plain UniScript BUSTAFELLOWS text and explicit name references.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_uniscript:bustafellows-text'
VARIANT = 'bustafellows-steam-utxt-v1'
MAGIC = b'SN-UNISCRIPT-1\0'
MAX_TEXT = 12 * 1024**2
DATE = 3982128
TEXT_COUNT = 23966
SCENE_COUNT = 617
CHAR_COUNT = 3707
CHAR_OFFSET = 482961
CHAR_DIGEST = bytes.fromhex('0b7037011cc0d2dcfaa49f22549a90b3419630c38492630855e5a8bb6e045e90')
# Argument counts per opcode. Uninterpreted numeric operands are only skipped.
ARITY = {
    opcode: arity
    for arity, opcodes in enumerate((
        (0, 5, 6, 11, 12, 20, 22, 28, 29, 32, 33, 37, 38, 41, 42, 47, 52, 56, 60, 61, 63, 66, 71, 72),
        (1, 2, 3, 4, 7, 9, 10, 14, 15, 16, 17, 19, 23, 27, 30, 34, 35, 36, 46, 50, 51, 54, 62, 64, 65, 68, 69),
        (13, 18, 21, 24, 25, 26, 31, 43, 48, 49, 55, 57, 58, 67, 70),
        (39, 40, 44, 45, 53),
        (8, 59),
    ))
    for opcode in opcodes
}


def fail(code, message):
    raise FormatError(code, message)


def validate(config):
    if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
        fail('config', 'Select the exact BUSTAFELLOWS UniScript variant')


def read_var(data, cursor, *, canonical=True):
    if not 0 <= cursor < len(data):
        fail('bounds', 'Truncated UniScript integer')
    value = 0
    for width, byte in enumerate(data[cursor:cursor + 4], 1):
        if canonical and width == 1 and byte == 128:
            fail('metadata', 'Noncanonical UniScript integer')
        value = (value << 7) | (byte & 127)
        if byte < 128:
            return value, cursor + width
    fail('bounds', 'Truncated or over-budget UniScript integer')


def var(value):
    result = [value & 127]
    value >>= 7
    while value:
        result.append(128 | (value & 127))
        value >>= 7
    return bytes(reversed(result))


def members(raw, magic, trailer, count, limit):
    if type(raw) is not bytes or not 20 <= len(raw) <= limit or not raw.startswith(magic):
        fail('variant', 'Expected the exact UniScript table')
    version, date, body = unpack_from('<III', raw, 4)
    if (version, date) != (1, DATE) or not 20 <= body <= len(raw) or raw[body - 4:body] != trailer:
        fail('metadata', 'UniScript table header or footer differs')
    entries, position = read_var(raw, 16)
    if entries != count:
        fail('variant', 'Unexpected native UniScript table count')
    index_end = body - 4
    index = raw[:index_end]
    start = body
    rows = []
    for _ in range(count):
        size, position = read_var(index, position)
        end = start + size
        if end > len(raw):
            fail('bounds', 'UniScript member exceeds its table')
        rows.append(raw[start:end])
        start = end
    if position != index_end or start != len(raw):
        fail('metadata', 'UniScript table lengths do not close')
    return tuple(rows)


def charset_data(assembly):
    data = assembly[CHAR_OFFSET:CHAR_OFFSET + CHAR_COUNT * 2]
    if (assembly[CHAR_OFFSET - 2:CHAR_OFFSET] != b'\x9c\xf7'
            or sha256(data).digest() != CHAR_DIGEST):
        fail('variant', 'The local UniScript character map differs from its pinned build')
    return data


def chars(data):
    if len(data) != CHAR_COUNT * 2 or sha256(data).digest() != CHAR_DIGEST:
        fail('metadata', 'Invalid native UniScript character map')
    try:
        return data.decode('utf-16-le')
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid native character map encoding') from error


def values(raw, charset):
    rows = members(raw, b'UTXT', b'TEND', TEXT_COUNT, MAX_TEXT)
    texts = []
    for row in rows:
        cursor, pieces = 0, []
        while cursor < len(row):
            glyph, cursor = read_var(row, cursor)
            if glyph > len(charset):
                fail('metadata', 'UniScript glyph is absent from the native character map')
            pieces.append(charset[glyph - 1] if glyph else '\n')
        texts.append(''.join(pieces))
    return rows, tuple(texts)


def references(script, names_raw):
    try:
        names = names_raw.decode('utf-8-sig').splitlines()
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid UniScript name table') from error
    if len(names) != 165 or any(not name or not name.isprintable() for name in names):
        fail('variant', 'Unexpected native UniScript name table')
    rows = members(script, b'\x18\x22\x03\x0a', b'\x00\x2b\x01\x05', SCENE_COUNT, 1024**2)
    labels = {}
    reserved = set()
    for scene in rows:
        cursor, pending = 0, 0
        while cursor < len(scene):
            opcode, cursor = read_var(scene, cursor)
            if opcode not in ARITY:
                fail('variant', 'Unexpected UniScript scenario opcode')
            operands = []
            for _ in range(ARITY[opcode]):
                operand, cursor = read_var(scene, cursor, canonical=opcode in (10, 17))
                operands.append(operand)
            if opcode == 17:
                pending, = operands
                if pending > len(names):
                    fail('metadata', 'UniScript name reference exceeds the native table')
            elif opcode == 10:
                key = operands[0] - 1
                if key in labels or not 0 <= key < TEXT_COUNT:
                    fail('metadata', 'Invalid or duplicate native UniScript message reference')
                labels[key] = names[pending - 1] if pending else None
                pending = 0
            elif opcode in (55, 57, 58) or (opcode == 70 and operands[0] in (10, 38, 71, 72)):
                reserved.add(operands[1] - 1)
        if pending:
            fail('metadata', 'Incomplete native UniScript name command')
    if len(labels) != 23300:
        fail('variant', 'Unexpected count of native UniScript message references')
    if len(reserved) != 433 or reserved.intersection(labels) or not 0 <= min(reserved) <= max(reserved) < TEXT_COUNT:
        fail('variant', 'Expected the complete, disjoint reserved key set')
    return labels, reserved


def speakers(script, names_raw):
    return references(script, names_raw)[0]


def check_controls(script, names_raw, texts):
    labels, reserved = references(script, names_raw)
    control_digest = sha256(b''.join(texts[i].encode('utf-8') + bytes(1) for i in sorted(reserved)))
    if control_digest.hexdigest() != 'daf6e1cdd70c39bbd709f1c581f58de91abb657ebb14a4c57e5963fcbeaacb1d':
        fail('metadata', 'A protected phone, menu or system key has changed')
    return labels, reserved


def project(text, script, names, charset):
    return MAGIC + pack('<4I', len(text), len(script), len(names), len(charset)) + text + script + names + charset


def unpack_projection(raw):
    start = len(MAGIC) + 16
    if type(raw) is not bytes or len(raw) < start or not raw.startswith(MAGIC):
        fail('variant', 'Expected an exact linked UniScript text projection')
    a, b, c, d = unpack_from('<4I', raw, len(MAGIC))
    if (not 20 <= a <= MAX_TEXT or not 20 <= b <= 1024**2 or not 1 <= c <= 8192
            or d != CHAR_COUNT * 2 or start + a + b + c + d != len(raw)):
        fail('bounds', 'Linked UniScript text projection exceeds its budget')
    return (raw[start:start + a], raw[start + a:start + a + b],
            raw[start + a + b:start + a + b + c], raw[-d:])


@dataclass(frozen=True)
class Snapshot:
    texts: tuple
    rows: tuple
    source_parts: tuple


def parse(raw):
    text, script, names, charset = unpack_projection(raw)
    rows, texts = values(text, chars(charset))
    labels, reserved = check_controls(script, names, texts)
    units = tuple(Unit(f'text-{i:05d}', value, speaker=labels.get(i), order=i)
                  for i, value in enumerate(texts) if value.strip() and i not in reserved)
    from dataclasses import replace
    from .voice_roles import editor_attribution
    story = Document(FORMAT, raw, units, Snapshot(texts, rows, (text, script, names, charset)))
    return replace(story, units=editor_attribution(story))


def valid_edit(old, new):
    return (new == old or (type(new) is str and bool(new.strip()) and '\0' not in new
            and old.count('\n') == new.count('\n') and old.count('\\') == new.count('\\')))


class BustafellowsText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        validate(config)

    def parse(self, raw, config):
        validate(config)
        return parse(raw)

    def render(self, document, translations, config):
        validate(config)
        if type(document) is not Document or not isinstance(translations, Mapping) or len(translations) > TEXT_COUNT:
            fail('mapping', 'Invalid native UniScript edit input')
        changes = dict(translations)
        baseline = parse(document.raw)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'Native UniScript document changed')
        known = {unit.key: unit for unit in baseline.units}
        if any(key not in known or not valid_edit(known[key].source, value) for key, value in changes.items()):
            fail('literal', 'UniScript edits must retain the native line breaks and escape count')
        original, script, names, charset = baseline.state.source_parts
        codes = {}
        for index, glyph in enumerate(chars(charset), 1):
            codes.setdefault(glyph, var(index))
        codes['\n'] = b'\0'
        rows = list(baseline.state.rows)
        total, changed = len(original), False
        for key, value in changes.items():
            unit = known[key]
            if value == unit.source:
                continue
            if len(value) > 262144:
                fail('limit', 'Edited UniScript line exceeds its byte budget')
            try:
                encoded = b''.join(codes[glyph] for glyph in value)
            except KeyError as error:
                raise FormatError('glyph', 'Edited text uses a character absent from the game character map') from error
            total += len(encoded) - len(rows[unit.order])
            if total > MAX_TEXT:
                fail('limit', 'Edited UniScript table exceeds its byte budget')
            rows[unit.order] = encoded
            changed = True
        if not changed:
            return baseline.raw
        index = var(TEXT_COUNT) + b''.join(var(len(row)) for row in rows) + b'TEND'
        native = original[:12] + pack('<I', 16 + len(index)) + index + b''.join(rows)
        if len(native) > MAX_TEXT:
            fail('limit', 'Edited UniScript table exceeds its byte budget')
        _, fresh = values(native, chars(charset))
        if any(fresh[u.order] != changes.get(u.key, u.source) for u in baseline.units):
            fail('metadata', 'Edited UniScript text differs from the intended literals')
        return project(native, script, names, charset)
