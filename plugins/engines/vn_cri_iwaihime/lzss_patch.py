# SPDX-License-Identifier: GPL-3.0-only
"""Retain a valid native LZSS stream and replace only affected tokens."""

from importlib import import_module
from functools import lru_cache

from . import lzss
from scriptneko.sdk import FormatError


@lru_cache(maxsize=1)
def accelerator():
    np = import_module('numpy')
    njit = import_module('numba').njit

    @njit(nogil=True)
    def rewrite(raw, new):
        ring = np.zeros(4096, dtype=np.uint8)
        count = len(new)
        result = np.empty(4 + count + ((count + 7) // 8), dtype=np.uint8)
        for off in range(4):
            result[off] = raw[off]
        cursor, position, write = 4, 0, 4078
        target, flags_at, out_bit = 4, 0, 0
        while position < count:
            flags = raw[cursor]
            cursor += 1
            for bit in range(8):
                value = raw[cursor]
                cursor += 1
                literals = (flags & (1 << bit)) != 0
                width = 1
                ref, second = 0, 0
                if not literals:
                    second = raw[cursor]
                    cursor += 1
                    ref = value | ((second & 240) << 4)
                    width = (second & 15) + 3
                matches = not literals
                if matches:
                    for i in range(width):
                        source = (ref + i) & 4095
                        getting = (source - write) & 4095
                        item = new[position + getting] if getting < i else ring[source]
                        if item != new[position + i]:
                            matches = False
                            break
                if matches:
                    if not out_bit:
                        flags_at = target
                        result[target] = 0
                        target += 1
                    result[target] = value
                    result[target + 1] = second
                    target += 2
                    out_bit = (out_bit + 1) & 7
                else:
                    for i in range(width):
                        if not out_bit:
                            flags_at = target
                            result[target] = 0
                            target += 1
                        result[flags_at] |= 1 << out_bit
                        result[target] = new[position + i]
                        target += 1
                        out_bit = (out_bit + 1) & 7
                for i in range(width):
                    ring[write] = new[position + i]
                    write = (write + 1) & 4095
                position += width
                if position == count:
                    return result[:target]
        return result[:target]

    return np, rewrite


def rewrite(raw, edited, check, *, maximum):
    if not 0 < len(edited) <= maximum or raw[:4] != len(edited).to_bytes(4, 'little'):
        return lzss.pack(edited, maximum=maximum)
    # Banks are read from an already parsed archive. Validate the compressed
    # stream before the compiled bounded rewrite uses its original token spans.
    lzss.unpack(raw, maximum=maximum)
    try:
        np, compiled = accelerator()
    except ImportError:
        return lzss.pack(edited, maximum=maximum)
    check()
    result = compiled(np.frombuffer(raw, np.uint8), np.frombuffer(edited, np.uint8)).tobytes()
    check()
    if lzss.unpack(result, maximum=maximum) != edited:
        raise FormatError('lzss', 'Iwaihime local compressed update failed native validation')
    return result
