# SPDX-License-Identifier: GPL-3.0-only
"""Read extent-bounded Matroska elements without interpreting unknown payloads."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Element:
    code: int
    start: int
    size_start: int
    body: int
    end: int
    unknown: bool


def vint(data, start, stop, *, ident=False):
    if not 0 <= start < stop <= len(data) or not data[start]:
        raise ValueError('Invalid EBML variable-length integer')
    width = 9 - data[start].bit_length()
    end = start + width
    if end > stop or (ident and width > 4):
        raise ValueError('Truncated or oversized EBML variable-length integer')
    value = int.from_bytes(data[start:end], 'big')
    if not ident:
        value ^= 1 << (7 * width)
    return value, end


def elements(data, start, stop, *, unknown_allowed=()):
    while start < stop:
        code, size_start = vint(data, start, stop, ident=True)
        size, body = vint(data, size_start, stop)
        unknown = size == (1 << (7 * (body - size_start))) - 1
        if unknown and code not in unknown_allowed:
            raise ValueError(f'Unsupported unknown-sized EBML element {code:x}')
        end = stop if unknown else body + size
        if end > stop:
            raise ValueError('EBML element extends beyond its parent')
        yield Element(code, start, size_start, body, end, unknown)
        start = end


def size_bytes(value, width):
    if value < 0 or value >= (1 << (7 * width)) - 1:
        raise ValueError('Replacement exceeds the existing EBML size field')
    return (value | (1 << (7 * width))).to_bytes(width, 'big')


def element_with_body(data, item, body):
    width = item.body - item.size_start
    if item.unknown:
        size = data[item.size_start:item.body]
    else:
        while width < 8 and len(body) >= (1 << (7 * width)) - 1:
            width += 1
        size = size_bytes(len(body), width)
    return bytes(data[item.start:item.size_start]) + bytes(size) + body


def unsigned(data, item):
    if not 1 <= item.end - item.body <= 8:
        raise ValueError('Unsupported EBML unsigned integer width')
    return int.from_bytes(data[item.body:item.end], 'big')


def overwrite_unsigned(output, offset, item, value):
    width = item.end - item.body
    output[item.body-offset:item.end-offset] = value.to_bytes(width, 'big')


def blocks(data, cluster):
    for element in elements(data, cluster.body, cluster.end):
        if element.code == 0xa3:
            yield element
        elif element.code == 0xa0:
            block, = (item for item in elements(data, element.body, element.end) if item.code == 0xa1)
            yield block
