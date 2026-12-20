# SPDX-License-Identifier: GPL-3.0-only
"""Read and replace one channel of an installed RGB PSD v1 layer."""

from dataclasses import dataclass
from struct import pack, pack_into, unpack_from

@dataclass(frozen=True)
class Plane:
    layer: int
    channel: int
    width: int
    height: int
    size_field: int
    start: int
    end: int


@dataclass(frozen=True)
class Document:
    section: int
    layer_end: int
    data_end: int
    merged: int
    planes: tuple[Plane, ...]


def packbits(row, width):
    result = bytearray()
    offset = 0
    while offset < len(row):
        value = row[offset]
        offset += 1
        if value < 128:
            count = value + 1
            if offset + count > len(row):
                raise ValueError('Truncated PackBits literal')
            result.extend(row[offset:offset + count])
            offset += count
        elif value > 128:
            if offset == len(row):
                raise ValueError('Truncated PackBits run')
            result.extend(row[offset:offset + 1] * (257 - value))
            offset += 1
        if len(result) > width:
            raise ValueError('PackBits row exceeds its declared width')
    if len(result) != width:
        raise ValueError('PackBits row does not match the declared width')
    return result


def inspect(raw):
    signature, version, channels, height, width, bits, mode = unpack_from('>4sH6xHIIHH', raw)
    if ((signature, version, bits, mode) != (b'8BPS', 1, 8, 3) or channels not in (3, 4)
            or not (1 <= width <= 4096 and 1 <= height <= 4096 and width * height <= 2_000_000)):
        raise ValueError('Expected an RGB PSD v1 document with 8-bit channels')
    section = 26
    for _ in range(2):
        section += 4 + unpack_from('>I', raw, section)[0]
    outer, inner, count = unpack_from('>IIh', raw, section)
    layer_end, merged = section + 8 + inner, section + 4 + outer
    if not (section + 10 <= layer_end <= merged <= len(raw) - 2 and 0 < abs(count) <= 64):
        raise ValueError('Invalid or unsupported PSD layer section')
    offset = section + 10
    pending = []
    for layer in range(abs(count)):
        top, left, bottom, right, channel_count = unpack_from('>4iH', raw, offset)
        offset += 18
        if not (0 <= left < right <= width and 0 <= top < bottom <= height and channel_count == 4):
            raise ValueError('Unexpected layer geometry or channel count')
        ids = set()
        for _ in range(channel_count):
            channel, extent = unpack_from('>hI', raw, offset)
            ids.add(channel)
            pending.append((layer, channel, right - left, bottom - top, offset + 2, extent))
            offset += 6
        if ids != {-1, 0, 1, 2} or raw[offset:offset + 8] != b'8BIMnorm':
            raise ValueError('Unsupported PSD channel layout or blending mode')
        offset += 16 + unpack_from('>I', raw, offset + 12)[0]
        if offset > layer_end:
            raise ValueError('PSD layer records exceed their section')
    planes = []
    for layer, channel, width, height, size_field, extent in pending:
        if extent < 2 or offset + extent > layer_end:
            raise ValueError('Invalid PSD layer channel extent')
        planes.append(Plane(layer, channel, width, height, size_field, offset, offset + extent))
        offset += extent
    if layer_end - offset > 3 or any(raw[offset:layer_end]):
        raise ValueError('Unsupported PSD layer padding')
    return Document(section, layer_end, offset, merged, tuple(planes))


def encoded_rows(raw, plane):
    compression, = unpack_from('>H', raw, plane.start)
    offset = plane.start + 2
    if compression == 0:
        if plane.end - offset != plane.width * plane.height:
            raise ValueError('Unexpected raw PSD channel length')
        return compression, [raw[at:at + plane.width] for at in range(offset, plane.end, plane.width)]
    if compression != 1 or offset + plane.height * 2 > plane.end:
        raise ValueError('Unsupported PSD channel compression or row table')
    lengths = unpack_from(f'>{plane.height}H', raw, offset)
    offset += 2 * plane.height
    if offset + sum(lengths) != plane.end or not all(lengths):
        raise ValueError('Invalid PSD PackBits row lengths')
    rows = []
    for length in lengths:
        rows.append(raw[offset:offset + length])
        offset += length
    return compression, rows


def read_channel(raw, plane):
    compression, rows = encoded_rows(raw, plane)
    if compression == 0:
        return b''.join(rows)
    return b''.join(packbits(row, plane.width) for row in rows)


def encode_literals(row):
    output = bytearray()
    for offset in range(0, len(row), 128):
        run = row[offset:offset + 128]
        output.append(len(run) - 1)
        output.extend(run)
    return bytes(output)


def replace_channel(raw, document, plane, pixels):
    if len(pixels) != plane.width * plane.height or plane not in document.planes:
        raise ValueError('Replacement must match an existing PSD layer channel')
    compression, rows = encoded_rows(raw, plane)
    changed = False
    for index, stock in enumerate(rows):
        replacement = pixels[index * plane.width:(index + 1) * plane.width]
        original = packbits(stock, plane.width) if compression else stock
        if original != replacement:
            rows[index] = encode_literals(replacement) if compression else replacement
            changed = True
    if not changed:
        return raw
    payload = pack('>H', compression)
    if compression:
        payload += pack(f'>{len(rows)}H', *(len(row) for row in rows))
    payload += b''.join(rows)
    delta = len(payload) - (plane.end - plane.start)
    old_inner = document.layer_end - (document.section + 8)
    expected_alignment = 4 if align(old_inner - (document.layer_end - document.data_end), 4) == old_inner else 2
    unpadded = document.data_end - (document.section + 8) + delta
    new_inner = align(unpadded, expected_alignment)
    padding = bytes(new_inner - unpadded)
    prefix = bytearray(raw[:plane.start])
    delta_section = new_inner - old_inner
    old_outer = document.merged - (document.section + 4)
    pack_into('>II', prefix, document.section, old_outer + delta_section, new_inner)
    pack_into('>I', prefix, plane.size_field, len(payload))
    return (bytes(prefix) + payload + raw[plane.end:document.data_end] + padding
            + raw[document.layer_end:])


def align(size, boundary):
    return (size + boundary - 1) // boundary * boundary
