# SPDX-License-Identifier: GPL-3.0-only
"""Pure Unity LZ4 runtime subset reused from vn_unity_container.lz4_block."""
from scriptneko.game_patches.errors import PatchError


CHUNK = 65536


def _fail(message):
    raise PatchError('source_changed')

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
