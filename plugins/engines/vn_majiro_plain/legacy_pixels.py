# SPDX-License-Identifier: GPL-3.0-only
"""Bounded decode and literal encoding of indexed RC8 and clear RCT."""
from struct import Struct

from scriptneko.sdk import GameAssetError

HEADER = Struct('<8sIII')
WORD = Struct('<H')
RC8 = b'\x98\x5a\x92\x9a8_00'
RCT = b'\x98\x5a\x92\x9aTC00'
MAX_PIXELS = 8 * 1024**2
SHIFTS = {
    RC8: (-16, -32, -48, -64, 49, 33, 17, 1, -15, -31, -47, 34, 18, 2, -14, -30),
    RCT: (-16, -32, -48, -64, -80, -96, 49, 33, 17, 1, -15, -31, -47,
          50, 34, 18, 2, -14, -30, -46, 51, 35, 19, 3, -13, -29, -45, 36, 20, 4, -12, -28),
}


def descriptor(raw):
    if type(raw) is not bytes or len(raw) <= HEADER.size:
        raise GameAssetError('image', 'Incomplete Majiro image')
    signature, width, height, body_size = HEADER.unpack_from(raw)
    if signature not in SHIFTS or not width or not height or width * height > MAX_PIXELS:
        raise GameAssetError('image', 'Unsupported Majiro image signature or geometry')
    offset = HEADER.size + (768 if signature == RC8 else 0)
    if not body_size or len(raw) != offset + body_size:
        raise GameAssetError('image', 'Majiro image payload length differs')
    return signature, width, height, offset


def decode(raw, check=lambda: None):
    signature, width, height, cursor = descriptor(raw)
    stride, bits = (1, 3) if signature == RC8 else (3, 2)
    output = bytearray()
    limit = width * height * stride
    while len(output) < limit:
        check()
        token = raw[cursor] if len(output) and cursor < len(raw) else 0
        if len(output):
            if cursor >= len(raw):
                raise GameAssetError('image', 'Missing Majiro image token')
            cursor += 1
        repeat = bool(token & 128)
        base = token & ((1 << bits) - 1) if repeat else token
        extended = base == ((1 << bits) - 1 if repeat else 127)
        if extended:
            if cursor + 2 > len(raw):
                raise GameAssetError('image', 'Incomplete Majiro repeat length')
            base += WORD.unpack_from(raw, cursor)[0]
            cursor += 2
        length = (base + (3 if signature == RC8 and repeat else 1)) * stride
        if len(output) + length > limit:
            raise GameAssetError('image', 'Majiro token crosses image extent')
        if repeat:
            shift = SHIFTS[signature][(token & 127) >> bits]
            distance = ((shift & 15) * width - (shift >> 4)) * stride
            if not 0 < distance <= len(output):
                raise GameAssetError('image', 'Majiro image references unavailable pixels')
            seed = output[-distance:]
            output.extend((seed * ((length + distance - 1) // distance))[:length])
        else:
            end = cursor + length
            if end > len(raw):
                raise GameAssetError('image', 'Short Majiro literal pixels')
            output.extend(raw[cursor:end])
            cursor = end
    if cursor != len(raw):
        raise GameAssetError('image', 'Unclassified Majiro image tail')
    return bytes(output)


def encode_literal(original, pixels):
    signature, width, height, offset = descriptor(original)
    stride = 1 if signature == RC8 else 3
    if len(pixels) != width * height * stride:
        raise GameAssetError('image', 'Majiro replacement pixel count differs')
    output = bytearray(pixels[:stride])
    for position in range(stride, len(pixels), 65536 * stride):
        chunk = pixels[position:position + 65536 * stride]
        count = len(chunk) // stride - 1
        if count >= 127:
            output.append(127)
            output.extend(WORD.pack(count - 127))
        else:
            output.append(count)
        output.extend(chunk)
    return HEADER.pack(signature, width, height, len(output)) + original[HEADER.size:offset] + output
