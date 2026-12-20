"""Own bounded LZ4 grammar with optional, already installed LZ4 acceleration.

Format facts: Yann Collet's lz4_Block_format.md, fe68cd55b6aeeccee18f8f90f75a2809e088f2d9.
Raw blocks have no frame header, embedded checksum or external dictionary here.
"""
from scriptneko.sdk import GameAssetError

CHUNK = 65536


def _fail(message):
    raise GameAssetError('compression', message)


def _validate(raw, expected, limit, check):
    """Validate the same independent-block grammar without copying match pixels."""
    if (type(raw) is not bytes or type(expected) is not int or type(limit) is not int
            or not 0 <= expected <= limit or not raw or expected > len(raw) * 1024):
        _fail('LZ4 block length exceeds its explicit budget')
    position, produced, last_match = 0, 0, None

    def length(value):
        nonlocal position
        if value == 15:
            while True:
                check()
                if position >= len(raw):
                    _fail('LZ4 length extension is truncated')
                part = raw[position]
                position += 1
                value += part
                if value > expected:
                    _fail('LZ4 sequence exceeds the declared output')
                if part != 255:
                    break
        return value

    while position < len(raw):
        check()
        token = raw[position]
        position += 1
        count = length(token >> 4)
        if count > len(raw) - position or count > expected - produced:
            _fail('LZ4 literals exceed their input or output boundary')
        position += count
        produced += count
        if position == len(raw):
            if (produced != expected or last_match is not None
                    and (count < 5 or last_match > expected - 12)):
                _fail('LZ4 final literal sequence or exact output length is invalid')
            return
        if len(raw) - position < 2:
            _fail('LZ4 match offset is truncated')
        offset = raw[position] | raw[position + 1] << 8
        position += 2
        if not 1 <= offset <= produced:
            _fail('LZ4 match references bytes outside its independent block')
        count = length(token & 15) + 4
        if count > expected - produced:
            _fail('LZ4 match exceeds the declared output length')
        last_match = produced
        produced += count
    _fail('LZ4 block lacks its final literal sequence')


def decode(raw, expected, limit, check):
    # Reuse the already declared optional game-assets dependency. Ordinary
    # installations retain the independent Python implementation below.
    try:
        from lz4.block import LZ4BlockError, decompress
    except ImportError:
        return _decode_python(raw, expected, limit, check)
    _validate(raw, expected, limit, check)
    if expected == 0:
        return b''
    check()
    try:
        output = decompress(raw, uncompressed_size=expected)
    except LZ4BlockError:
        # Preserve the existing grammar if a library version is more strict.
        return _decode_python(raw, expected, limit, check)
    check()
    if len(output) != expected:
        _fail('LZ4 exact output length differs')
    return output


def _decode_python(raw, expected, limit, check):
    if (type(raw) is not bytes or type(expected) is not int or type(limit) is not int
            or not 0 <= expected <= limit or not raw or expected > len(raw) * 1024):
        _fail('LZ4 block length exceeds its explicit budget')
    position, output, last_match = 0, bytearray(), None

    def length(value):
        nonlocal position
        if value == 15:
            while True:
                check()
                if position >= len(raw):
                    _fail('LZ4 length extension is truncated')
                part = raw[position]
                position += 1
                value += part
                if value > expected:
                    _fail('LZ4 sequence exceeds the declared output')
                if part != 255:
                    break
        return value

    while position < len(raw):
        check()
        token = raw[position]
        position += 1
        literals = length(token >> 4)
        if literals > len(raw) - position or literals > expected - len(output):
            _fail('LZ4 literals exceed their input or output boundary')
        for start in range(position, position + literals, CHUNK):
            check()
            output += raw[start:min(start + CHUNK, position + literals)]
        position += literals
        if position == len(raw):
            if (len(output) != expected or last_match is not None
                    and (literals < 5 or last_match > expected - 12)):
                _fail('LZ4 final literal sequence or exact output length is invalid')
            return bytes(output)
        if len(raw) - position < 2:
            _fail('LZ4 match offset is truncated')
        offset = raw[position] | raw[position + 1] << 8
        position += 2
        if not 1 <= offset <= len(output):
            _fail('LZ4 match references bytes outside its independent block')
        count = length(token & 15) + 4
        if count > expected - len(output):
            _fail('LZ4 match exceeds the declared output length')
        last_match = len(output)
        if count <= offset:
            # A non-overlapping match needs only its own bytes, not a copy of
            # the entire preceding window (often 64 KiB for a four-byte match).
            start = len(output) - offset
            for part in range(0, count, CHUNK):
                check()
                output += output[start + part:start + min(part + CHUNK, count)]
            continue
        pattern = bytes(output[-offset:])
        while count:
            check()
            take = min(count, CHUNK)
            output += (pattern * (take // len(pattern) + 1))[:take]
            # Keep the phase when a long repeating match crosses a chunk.
            count -= take
            if count:
                rotation = take % len(pattern)
                if rotation:
                    pattern = pattern[rotation:] + pattern[:rotation]
    _fail('LZ4 block lacks its final literal sequence')


def literals(raw):
    """Emit one standard final literal sequence, including the empty block."""
    size = len(raw)
    if size < 15:
        return bytes([size << 4]) + raw
    extra = size - 15
    return b'\xf0' + b'\xff' * (extra // 255) + bytes([extra % 255]) + raw
