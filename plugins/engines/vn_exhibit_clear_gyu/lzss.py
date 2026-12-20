# SPDX-License-Identifier: GPL-3.0-only
"""Bounded, keyless LZSS streams with a little-endian output length."""

from collections import deque
import struct

from scriptneko.sdk import FormatError


MAXIMUM = 32 * 1024 * 1024
WINDOW = 4096
MASK = WINDOW - 1
INITIAL_POSITION = WINDOW - 18


def unpack(raw: bytes, *, maximum=MAXIMUM) -> bytes:
    if not isinstance(raw, bytes) or len(raw) < 6:
        raise FormatError('lzss', 'Missing native LZSS header')
    size, = struct.unpack_from('<I', raw)
    if not 0 < size <= maximum or size > (len(raw) - 4) * 9:
        raise FormatError('lzss', 'Native LZSS output length is out of bounds')
    if size > 2 * 1024**2:
        try:
            from .cri_accel import inflate_lzss
            error, result = inflate_lzss(memoryview(raw)[4:], size)
        except ImportError:
            pass
        else:
            if error:
                message = ('Truncated native LZSS record', 'Native LZSS match overruns its output',
                           'Trailing data after native LZSS stream')[error - 1]
                raise FormatError('lzss', message)
            return result.tobytes()
    ring = bytearray(WINDOW)
    result = bytearray(size)
    cursor, output, write = 4, 0, INITIAL_POSITION
    while output < size:
        if cursor >= len(raw):
            raise FormatError('lzss', 'Truncated native LZSS flag group')
        flags = raw[cursor]
        cursor += 1
        for bit in range(8):
            if cursor >= len(raw):
                raise FormatError('lzss', 'Truncated native LZSS record')
            first = raw[cursor]
            cursor += 1
            if flags & (1 << bit):
                ring[write] = first
                result[output] = first
                write = (write + 1) & MASK
                output += 1
            else:
                if cursor >= len(raw):
                    raise FormatError('lzss', 'Truncated native LZSS match')
                second = raw[cursor]
                cursor += 1
                read = first | ((second & 0xF0) << 4)
                length = (second & 0x0F) + 3
                if length > size - output:
                    raise FormatError('lzss', 'Native LZSS match overruns its output')
                for offset in range(length):
                    value = ring[(read + offset) & MASK]
                    ring[write] = value
                    result[output] = value
                    write = (write + 1) & MASK
                    output += 1
            if output == size:
                if cursor != len(raw):
                    raise FormatError('lzss', 'Trailing data after native LZSS stream')
                return bytes(result)
    raise FormatError('lzss', 'Native LZSS stream did not finish')


def pack(raw: bytes, *, maximum=MAXIMUM) -> bytes:
    if not isinstance(raw, bytes) or not 0 < len(raw) <= maximum:
        raise FormatError('lzss', 'Native LZSS input length is out of bounds')
    encoded = bytearray(struct.pack('<I', len(raw)))
    starts: dict[bytes, deque[int]] = {}
    position = 0
    while position < len(raw):
        flags_offset = len(encoded)
        encoded.append(0)
        for bit in range(8):
            remaining = len(raw) - position
            if remaining == 0:
                break
            candidates = starts.get(raw[position:position + 3], ())
            best_length, best_start = 0, 0
            for start in reversed(candidates):
                if position - start >= WINDOW:
                    break
                length = 3
                while length < min(18, remaining) and raw[start + length] == raw[position + length]:
                    length += 1
                if length > best_length:
                    best_length, best_start = length, start
                    if length == min(18, remaining):
                        break
            if best_length >= 3:
                index = (INITIAL_POSITION + best_start) & MASK
                encoded.extend((index & 0xFF, (index >> 4) & 0xF0 | (best_length - 3)))
            else:
                best_length = 1
                encoded[flags_offset] |= 1 << bit
                encoded.append(raw[position])
            for start in range(position, position + best_length):
                expired = start - WINDOW
                if expired >= 0:
                    key = raw[expired:expired + 3]
                    positions = starts[key]
                    positions.popleft()
                    if not positions:
                        del starts[key]
                key = raw[start:start + 3]
                positions = starts.setdefault(key, deque())
                positions.append(start)
            position += best_length
    return bytes(encoded)
