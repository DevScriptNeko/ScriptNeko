# SPDX-License-Identifier: GPL-3.0-only
"""Preserve native ICNS PNG chunks around the edited RGBA pixels."""

from struct import pack, unpack_from
from zlib import compress, crc32

from scriptneko.sdk import GameAssetError, decode_png_rgba


SIGNATURE = b'\x89PNG\r\n\x1a\n'


def chunk(kind, payload):
    body = kind + payload
    return pack('>I', len(payload)) + body + pack('>I', crc32(body))


def parts(raw, shape):
    w, h, channels, metadata = shape
    if channels != 4 or not raw.startswith(SIGNATURE):
        raise GameAssetError('image', 'Expected an ICNS RGBA PNG')
    cursor = len(SIGNATURE)
    found = []
    while cursor < len(raw):
        if len(raw) - cursor < 12:
            raise GameAssetError('image', 'Truncated ICNS PNG chunk')
        size, kind = unpack_from('>I4s', raw, cursor)
        stop = cursor + 12 + size
        if stop > len(raw) or crc32(raw[cursor + 4:stop - 4]) != unpack_from('>I', raw, stop - 4)[0]:
            raise GameAssetError('image', 'Invalid ICNS PNG chunk extent or checksum')
        found.append((kind, raw[cursor:stop]))
        cursor = stop
    prefix = (b'IHDR', *metadata)
    kinds = tuple(kind for kind, _ in found)
    if (kinds[:len(prefix)] != prefix or kinds[-1:] != (b'IEND',)
            or set(kinds[len(prefix):-1]) != {b'IDAT'}
            or found[0][1] != chunk(b'IHDR', pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            or found[-1][1] != chunk(b'IEND', b'')):
        raise GameAssetError('variant', 'Keep the inspected ICNS PNG layout')
    return found


def png_pixels(raw, shape):
    parts(raw, shape)
    return decode_png_rgba(raw)[2]


def png_replace(raw, shape, before, pixels):
    if before == pixels:
        return raw
    native = parts(raw, shape)
    stride = 4 * shape[0]
    filtered = b''.join(b'\0' + pixels[at:at + stride] for at in range(0, len(pixels), stride))
    preserved = [part for kind, part in native if kind != b'IDAT']
    preserved.insert(-1, chunk(b'IDAT', compress(filtered)))
    return SIGNATURE + b''.join(preserved)
