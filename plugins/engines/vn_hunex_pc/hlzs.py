"""PC HuneX HLZS compression. No access-control or encryption fields.

SPDX-License-Identifier: GPL-3.0-only
"""
from functools import lru_cache
from struct import Struct

from scriptneko.sdk import GameAssetError

HEAD = Struct('<4sIII')
MAX_BYTES = 64 * 1024 * 1024
DATA = 32


def fail(code, text):
    raise GameAssetError(code, text)


def expand_stream(packed, output, ring, clip):
    read = write = 0
    flags = 0
    remaining = 0
    while write < len(output):
        if not remaining:
            if read >= len(packed):
                return -1
            flags = packed[read]
            read += 1
            remaining = 8
        if flags & 1:
            if read >= len(packed):
                return -1
            item = packed[read]
            read += 1
            output[write] = item
            ring[write & 4095] = item
            write += 1
        else:
            if read + 2 > len(packed):
                return -1
            low, high = packed[read], packed[read + 1]
            read += 2
            start = (((high & 240) << 4) | low) + 18
            length = (high & 15) + 3
            if not clip and length > len(output) - write:
                return -1
            count = min(length, len(output) - write)
            for i in range(count):
                item = ring[(start + i) & 4095]
                output[write] = item
                ring[write & 4095] = item
                write += 1
        remaining -= 1
        flags >>= 1
    return read


@lru_cache(maxsize=1)
def accelerator():
    try:
        import numpy as np
        from numba import njit
    except ImportError:
        return None
    return np, njit(nogil=True, cache=False)(expand_stream)


def unpack(raw, expected, *, prefix=None):
    if type(raw) is not bytes or not DATA <= len(raw) <= MAX_BYTES:
        fail('bounds', 'HuneX compressed member exceeds its byte budget')
    signature, version, stored, expanded = HEAD.unpack_from(raw)
    if (signature != b'HLZS' or version != 0x1000 or expanded != expected
            or not 1 <= expanded <= MAX_BYTES or not stored or stored + DATA > len(raw)):
        fail('variant', 'Unknown HuneX HLZS compression layout')
    size = expanded if prefix is None else min(expanded, prefix)
    data = raw[DATA:DATA + stored]
    fast = accelerator() if size >= 4096 else None
    if fast is not None:
        np, decode = fast
        output = np.empty(size, dtype=np.uint8)
        consumed = decode(np.frombuffer(data, dtype=np.uint8), output, np.zeros(4096, dtype=np.uint8), prefix is not None)
        result = output.tobytes()
    else:
        output = bytearray(size)
        consumed = expand_stream(data, output, bytearray(4096), prefix is not None)
        result = bytes(output)
    if consumed < 0 or (prefix is None and consumed != stored):
        fail('bounds', 'HuneX HLZS stream does not fill its declared member')
    return result


def pack(raw, original):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES or not original.startswith(b'HLZS'):
        fail('bounds', 'HuneX native replacement exceeds its compression budget')
    groups, tail = divmod(len(raw), 8)
    stored = bytearray(len(raw) + groups + bool(tail))
    stored[:groups * 9:9] = b'\xff' * groups
    for column in range(8):
        stored[column + 1:groups * 9:9] = raw[column:groups * 8:8]
    if tail:
        stored[groups * 9] = (1 << tail) - 1
        stored[groups * 9 + 1:] = raw[groups * 8:]
    if DATA + len(stored) > MAX_BYTES:
        fail('limit', 'HuneX compressed replacement exceeds its archive limit')
    return HEAD.pack(b'HLZS', 0x1000, len(stored), len(raw)) + original[16:DATA] + bytes(stored)
