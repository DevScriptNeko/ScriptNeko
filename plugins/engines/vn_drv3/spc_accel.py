# SPDX-License-Identifier: GPL-3.0-only
"""Optional compiled implementation of the bounded SPC mode-2 decoder."""
from functools import lru_cache


@lru_cache(maxsize=1)
def decoder():
    import numpy as np
    from numba import njit

    @njit(nogil=True)
    def expand(raw, expected):
        result = np.empty(expected, dtype=np.uint8)
        cursor, used = 0, 0
        while cursor < len(raw):
            control = raw[cursor]
            cursor += 1
            if cursor == len(raw) and used != expected:
                return 1, result
            for bit in range(7, -1, -1):
                if cursor == len(raw):
                    break
                if control & (1 << bit):
                    if used == expected:
                        return 1, result
                    result[used] = raw[cursor]
                    cursor += 1
                    used += 1
                else:
                    if len(raw) - cursor < 2:
                        return 1, result
                    token = int(raw[cursor]) | (int(raw[cursor + 1]) << 8)
                    cursor += 2
                    length = (token >> 10) + 2
                    distance = 1024 - (token & 1023)
                    if distance > used or length > expected - used:
                        return 1, result
                    for i in range(length):
                        result[used + i] = result[used + i - distance]
                    used += length
        return int(used != expected), result

    return expand


def unpack_mode2(payload, expected):
    import numpy as np

    result, data = decoder()(np.frombuffer(payload, dtype=np.uint8), expected)
    if result:
        raise ValueError('Invalid SPC mode-2 data or decoded extent')
    return data.tobytes()
