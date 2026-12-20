# SPDX-License-Identifier: GPL-3.0-only
"""Compiled pixel-stream decompression, with the same bounds as the Python route."""

from functools import lru_cache


def inflate(data, length):
    import numpy as np
    return compiled()(np.frombuffer(data, dtype=np.uint8), length)


@lru_cache(maxsize=1)
def compiled():
    import numpy as np
    from numba import njit

    @njit(nogil=True)
    def bits(data, cursor, buffer, count, width):
        while count < width and cursor > 0:
            cursor -= 1
            buffer = (buffer << 8) | data[cursor]
            count += 8
        if count < width:
            return -1, cursor, buffer, count
        count -= width
        return buffer >> count, cursor, buffer & ((1 << count) - 1), count

    @njit(nogil=True)
    def decode(data, length):
        output = np.empty(length, dtype=np.uint8)
        cursor, buffer, count, position = len(data), 0, 0, 0
        while position < length:
            flag, cursor, buffer, count = bits(data, cursor, buffer, count, 1)
            if flag < 0:
                return 1, output
            if flag == 0:
                value, cursor, buffer, count = bits(data, cursor, buffer, count, 8)
                if value < 0:
                    return 1, output
                output[position] = value
                position += 1
                continue
            value, cursor, buffer, count = bits(data, cursor, buffer, count, 13)
            if value < 0:
                return 1, output
            distance = value + 3
            if distance > position:
                return 2, output
            span, width = 3, 2
            while True:
                value, cursor, buffer, count = bits(data, cursor, buffer, count, width)
                if value < 0:
                    return 1, output
                span += value
                if span > length - position:
                    return 3, output
                if value < (1 << width) - 1:
                    break
                width = 3 if width == 2 else 5 if width == 3 else 8
            for index in range(position, position + span):
                output[index] = output[index - distance]
            position += span
        if buffer:
            return 4, output
        for index in range(cursor):
            if data[index]:
                return 4, output
        return 0, output

    return decode


def inflate_lzss(data, length):
    import numpy as np
    return compiled_lzss()(np.frombuffer(data, dtype=np.uint8), length)


@lru_cache(maxsize=1)
def compiled_lzss():
    import numpy as np
    from numba import njit

    @njit(nogil=True)
    def decode(raw, size):
        ring = np.zeros(4096, dtype=np.uint8)
        result = np.empty(size, dtype=np.uint8)
        cursor, output, write = 0, 0, 4078
        while output < size:
            if cursor >= len(raw):
                return 1, result
            flags = raw[cursor]
            cursor += 1
            for bit in range(8):
                if cursor >= len(raw):
                    return 1, result
                first = raw[cursor]
                cursor += 1
                if flags & (1 << bit):
                    ring[write] = first
                    result[output] = first
                    write = (write + 1) & 4095
                    output += 1
                else:
                    if cursor >= len(raw):
                        return 1, result
                    second = raw[cursor]
                    cursor += 1
                    read = first | ((second & 240) << 4)
                    length = (second & 15) + 3
                    if length > size - output:
                        return 2, result
                    for offset in range(length):
                        value = ring[(read + offset) & 4095]
                        ring[write] = value
                        result[output] = value
                        write = (write + 1) & 4095
                        output += 1
                if output == size:
                    return 0 if cursor == len(raw) else 3, result
        return 1, result

    return decode
