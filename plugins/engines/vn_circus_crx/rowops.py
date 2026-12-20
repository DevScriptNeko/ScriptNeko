# SPDX-License-Identifier: GPL-3.0-only
"""Original bounded row math using the host's public Pillow C operations.

No game-format detection or decoder fallback. PNG is an internal byte-vector
carrier only: its native channel order is deliberately not converted to RGBA.
"""
from io import BytesIO
import re
import struct
import zlib

from PIL import Image, ImageChops

MAX_WIDTH = 65535
MAX_ROW = MAX_WIDTH * 4
LITERAL_WINDOW = 4096
_REPEAT = re.compile(rb'(.)\1', re.DOTALL)
_SIGNATURE = b'\x89PNG\r\n\x1a\n'


def _shape(data, channels, fail):
    if (type(data) not in (bytes, bytearray) or type(channels) is not int
            or channels not in (3, 4) or not channels <= len(data) <= MAX_ROW
            or len(data) % channels or len(data) // channels > MAX_WIDTH):
        fail('row', 'CRX native row vector exceeds its explicit shape')


def _chunk(kind, body):
    return (struct.pack('>I', len(body)) + kind + body
            + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff))


def _stored_zlib(data):
    # RFC1950, no preset dictionary. RFC1951 BTYPE00 blocks are byte-aligned;
    # each has literal LEN/NLEN and at most65535 bytes. No compression work.
    pieces = [b'\x78\x01']
    for position in range(0, len(data), 65535):
        body = data[position:position + 65535]
        final = position + len(body) == len(data)
        pieces.append(bytes((int(final),)) + struct.pack('<HH', len(body), len(body) ^ 0xffff) + body)
    pieces.append(struct.pack('>I', zlib.adler32(data) & 0xffffffff))
    return b''.join(pieces)


def sub_prefix(encoded, channels, check, fail):
    """Reconstruct per-channel left-prefix sums modulo256 through PNG Sub."""
    _shape(encoded, channels, fail)
    check()
    width = len(encoded) // channels
    mode = 'RGB' if channels == 3 else 'RGBA'
    header = struct.pack('>IIBBBBB', width, 1, 8, 2 if channels == 3 else 6, 0, 0, 0)
    blob = (_SIGNATURE + _chunk(b'IHDR', header)
            + _chunk(b'IDAT', _stored_zlib(b'\1' + bytes(encoded))) + _chunk(b'IEND', b''))
    with Image.open(BytesIO(blob)) as image:
        if image.format != 'PNG' or image.mode != mode or image.size != (width, 1) or getattr(image, 'n_frames', 1) != 1:
            fail('row', 'Internal native byte carrier changed mode or size')
        image.load()
        result = image.tobytes()
    if len(result) != len(encoded):
        fail('row', 'Internal native byte carrier returned a different extent')
    check()
    return bytearray(result)


def _modulo(left, right, subtract, check, fail):
    if (type(left) not in (bytes, bytearray) or type(right) not in (bytes, bytearray)
            or len(left) != len(right) or len(left) > MAX_ROW):
        fail('row', 'CRX predictor vectors have inconsistent extents')
    if not left:
        return b''
    check()
    shape = (len(left), 1)
    with Image.frombytes('L', shape, bytes(left)) as a, Image.frombytes('L', shape, bytes(right)) as b:
        operation = ImageChops.subtract_modulo if subtract else ImageChops.add_modulo
        with operation(a, b) as output:
            if output.mode != 'L' or output.size != shape:
                fail('row', 'CRX predictor operation changed its vector shape')
            result = output.tobytes()
    if len(result) != len(left):
        fail('row', 'CRX predictor operation returned a different extent')
    check()
    return result


def predicted(control, encoded, previous, channels, check, fail):
    _shape(encoded, channels, fail)
    if control == 0:
        return sub_prefix(encoded, channels, check, fail)
    amount = len(encoded)
    if control == 1:
        if previous is None:
            fail('row', 'CRX vertical predictor has no preceding row')
        _shape(previous, channels, fail)
        return bytearray(_modulo(encoded, previous, False, check, fail))
    if control not in (2, 3):
        fail('row', 'CRX predictor control is outside the admitted grammar')
    if amount == channels:
        check()
        return bytearray(encoded)
    if previous is None:
        fail('row', 'CRX diagonal predictor has no preceding row')
    _shape(previous, channels, fail)
    if len(previous) != amount:
        fail('row', 'CRX preceding row has another extent')
    if control == 2:
        return bytearray(bytes(encoded[:channels]) + _modulo(encoded[channels:], previous[:-channels], False, check, fail))
    return bytearray(_modulo(encoded[:-channels], previous[channels:], False, check, fail) + bytes(encoded[-channels:]))


def horizontal_delta(row, channels, check, fail):
    _shape(row, channels, fail)
    return bytes(row[:channels]) + _modulo(row[channels:], row[:-channels], True, check, fail)


def channel_runs(stream, width, check, fail):
    """Exact control4 one-channel grammar, with bounded literal bulk copies."""
    if type(width) is not int or not 1 <= width <= MAX_WIDTH:
        fail('row', 'CRX channel width exceeds its explicit bound')
    output = bytearray(width)
    value, position = stream.byte(), 0
    while position < width:
        check()
        remaining = width - position
        if remaining == 1:
            output[position] = value
            break  # Never consume a following marker after the final pixel.
        maximum = min(remaining - 1, LITERAL_WINDOW - 1)
        following = stream.peek(maximum)
        if type(following) is not bytes or not 0 < len(following) <= maximum:
            fail('truncated', 'CRX channel ended before its next literal or run')
        sequence = bytes((value,)) + following
        repeat = _REPEAT.search(sequence)
        if repeat is not None:
            count_literals = repeat.start() + 1
            output[position:position + count_literals] = sequence[:count_literals]
            stream.take(count_literals)  # Includes the repeated marker byte.
            position += count_literals
            count = stream.byte()
            if count > width - position:
                fail('row', 'CRX channel run exceeds the current row')
            output[position:position + count] = bytes((sequence[repeat.start()],)) * count
            position += count
            if position < width:
                value = stream.byte()
        elif len(sequence) == remaining:
            output[position:position + remaining] = sequence
            stream.take(remaining - 1)
            break
        else:
            count_literals = len(sequence) - 1
            output[position:position + count_literals] = sequence[:-1]
            stream.take(count_literals)
            position += count_literals
            value = sequence[-1]  # Preserve the cross-buffer comparison byte.
    return bytes(output)
