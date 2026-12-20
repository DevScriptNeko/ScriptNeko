# SPDX-License-Identifier: GPL-3.0-only
"""Read the native CharaId enumeration from the user's IL2CPP metadata."""

from struct import Struct

from scriptneko.sdk import GameAssetError

HEADER = Struct('<II')
TYPES = Struct('<16I8H2I')
FIELD = Struct('<III')
MAX_BYTES = 64 * 1024**2
MAX_ACTORS = 1024


def fail(message):
    raise GameAssetError('variant', message)


def compressed_integer(raw, position, limit):
    if not 0 <= position < limit <= len(raw):
        fail('CharaId default is outside the native data section')
    lead = raw[position]
    if lead < 0x80:
        value = lead
    elif lead < 0xc0 and position + 2 <= limit:
        value = ((lead & 0x3f) << 8) | raw[position + 1]
    elif lead < 0xe0 and position + 4 <= limit:
        value = ((lead & 0x1f) << 24) | int.from_bytes(raw[position + 1:position + 4], 'big')
    elif lead == 0xf0 and position + 5 <= limit:
        value = int.from_bytes(raw[position + 1:position + 5], 'little')
    else:
        fail('CharaId default does not use a bounded integer encoding')
    return (value >> 1) ^ -(value & 1)


def actors(raw):
    if type(raw) is not bytes or not 256 <= len(raw) <= MAX_BYTES or HEADER.unpack_from(raw) != (0xfab11baf, 31):
        fail('Select the plain native IL2CPP v31 CharaId metadata')
    def section(n, unit=1):
        start, count = HEADER.unpack_from(raw, 8 + n * 8)
        if not 256 <= start <= len(raw) - count or count % unit:
            fail('CharaId metadata section exceeds its native bounds')
        return start, count

    string_at, string_count = section(2)
    defaults_at, defaults_size = section(7, FIELD.size)
    data_at, data_size = section(8)
    fields_at, fields_size = section(11, FIELD.size)
    types_at, types_size = section(19, TYPES.size)
    string_end = string_at + string_count

    def name(index):
        at = string_at + index
        end = raw.find(b'\0', at, min(at + 512, string_end))
        if at >= string_end or end < at:
            fail('CharaId metadata name has no bounded terminator')
        try:
            return raw[at:end].decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise GameAssetError('encoding', 'CharaId metadata name is not UTF-8') from error

    matches = []
    for row in TYPES.iter_unpack(memoryview(raw)[types_at:types_at + types_size]):
        n = string_at + row[0]
        if n + 8 <= string_end and raw[n:n + 8] == b'CharaId\0' and row[-2] & 2:
            matches.append((row[8], row[18]))
    if len(matches) != 1:
        fail('Native metadata requires one exact CharaId enum')
    first, count = matches[0]
    if not 2 <= count <= MAX_ACTORS or first + count > fields_size // FIELD.size:
        fail('CharaId enum fields exceed the native table')
    original, _, _ = FIELD.unpack_from(raw, fields_at + first * FIELD.size)
    if name(original) != 'value__':
        fail('CharaId enum lacks its native backing field')
    defaults = {}
    for field, kind, index in FIELD.iter_unpack(memoryview(raw)[defaults_at:defaults_at + defaults_size]):
        if first < field < first + count:
            if field in defaults:
                fail('CharaId enum has duplicate defaults')
            defaults[field] = kind, index
    if len(defaults) != count - 1 or len({kind for kind, _ in defaults.values()}) != 1:
        fail('CharaId enum defaults do not share one native scalar type')
    result = {}
    for field, (_, index) in defaults.items():
        label, _, _ = FIELD.unpack_from(raw, fields_at + field * FIELD.size)
        label = name(label)
        value = compressed_integer(raw, data_at + index, data_at + data_size)
        if (not 0 <= value <= 65535 or value in result or not 1 <= len(label) <= 128
                or not label.isprintable()):
            fail('CharaId label or native value is ambiguous')
        result[value] = label
    if result.get(0) != 'Null':
        fail('CharaId native null sentinel is missing')
    return result
