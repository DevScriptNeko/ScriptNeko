# SPDX-License-Identifier: GPL-3.0-only
from struct import pack, unpack_from

def string_block(data, replacements=()):
    positions, values, result = (0, {}, [])
    replaces = dict(replacements)
    for row in range(16):
        count, = unpack_from('<H', data, positions)
        start, stop = (positions + 2, positions + 2 + count * 2)
        if not stop <= len(data):
            raise ValueError('Unexpected native Iwaihime resource layout')
        value = data[start:stop].decode('utf-16le', 'strict')
        if value:
            values[row] = value
        text = replaces.get(row, value).encode('utf-16le', 'strict')
        result.append(pack('<H', len(text) // 2) + text)
        positions = stop
    if not (positions == len(data) and replaces.keys() <= values.keys()):
        raise ValueError('Unexpected native Iwaihime resource layout')
    return (values, b''.join(result))

def variable(data, position, *, ordinal):
    head, = unpack_from('<H', data, position)
    if ordinal and head == 65535:
        value, = unpack_from('<H', data, position + 2)
        return (position + 4, value)
    end = position
    while unpack_from('<H', data, end)[0]:
        end += 2
    return (end + 2, data[position:end].decode('utf-16le', 'strict'))

def dialog(data, replacements=()):
    extended = data[:4] == b'\x01\x00\xff\xff'
    if extended:
        _, _, _, _, style, count, *_ = unpack_from('<HHIIIHhhhh', data)
        cursor, item_len, font_len = (26, 24, 6)
    else:
        style, _, count, *_ = unpack_from('<IIHhhhh', data)
        cursor, item_len, font_len = (18, 18, 2)
    if not 0 < count < 40:
        raise ValueError('Unexpected native Iwaihime resource layout')
    replaced = dict(replacements)
    values = {}
    for _ in range(2):
        cursor, _ = variable(data, cursor, ordinal=True)
    end, text = variable(data, cursor, ordinal=False)
    if text:
        values['caption'] = text
    output = bytearray(data[:cursor])
    output += replaced.get('caption', text).encode('utf-16le', 'strict') + b'\x00\x00'
    cursor = end
    if style & 64:
        end, _ = variable(data, cursor + font_len, ordinal=False)
        output += data[cursor:end]
        cursor = end
    for number in range(count):
        aligned = cursor + 3 & ~3
        if not not any(data[cursor:aligned]):
            raise ValueError('Unexpected native Iwaihime resource layout')
        output += bytes(-len(output) % 4)
        cursor = aligned
        class_end, _ = variable(data, cursor + item_len, ordinal=True)
        title_end, title = variable(data, class_end, ordinal=True)
        end = title_end + 2
        if not unpack_from('<H', data, title_end)[0] == 0:
            raise ValueError('Unexpected native Iwaihime resource layout')
        output += data[cursor:class_end]
        key = f'control-{number}'
        if isinstance(title, str) and title:
            values[key] = title
            output += replaced.get(key, title).encode('utf-16le', 'strict') + b'\x00\x00'
        else:
            output += data[class_end:title_end]
        output += data[title_end:end]
        cursor = end
    if not (cursor == len(data) and replaced.keys() <= values.keys()):
        raise ValueError('Unexpected native Iwaihime resource layout')
    return (values, bytes(output))
