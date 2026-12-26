# SPDX-License-Identifier: GPL-3.0-only
"""Bounded LenZu 1.0, 7-bit dense frequency table used by PC CTD scripts."""
import heapq
import struct

from scriptneko.sdk import FormatError

MAGIC = b"LenZuCompressor\0" + b"1\0\0\0" + b"0" + bytes(11)
_OPTIONS = bytes((6, 7, 7, 14, 7, 2, 128))
_OFFSET = 55 + 128 * 4
MAX_TEXT = 4 * 1024**2
_MAX_PACKED = _OFFSET + MAX_TEXT + MAX_TEXT // 128


def _check(condition):
    if not condition:
        raise FormatError("format", "Invalid or unsupported LenZu script")


def _checksum(data):
    multipliers = (233, 277, 311, 433)
    value = 0
    for pos, byte in enumerate(data):
        value = (value + byte) * multipliers[pos & 3] & 0xffffffffffffffff
    return value >> 32, value & 0xffffffff


def _tree(weights):
    # A stable (weight, node number) queue resolves equal frequencies in
    # native order. Lower priority by weight is the one branch.
    nodes = [(weight, n) for n, weight in enumerate(weights) if weight]
    _check(len(nodes) >= 2 and sum(weights) < 2**31)
    heapq.heapify(nodes)
    children = [None] * 128
    heights = [0] * 128
    while len(nodes) > 1:
        a, one = heapq.heappop(nodes)
        b, zero = heapq.heappop(nodes)
        height = 1 + max(heights[zero], heights[one])
        _check(height <= 13)
        heights.append(height)
        heapq.heappush(nodes, (a + b, len(children)))
        children.append((zero, one))
    return children


def expand(raw):
    _check(type(raw) is bytes and _OFFSET < len(raw) <= _MAX_PACKED)
    _check(raw.startswith(MAGIC) and raw[48:55] == _OPTIONS)
    size, high, low = struct.unpack_from("<3I", raw, 32)
    _check(0 < size <= MAX_TEXT)
    tree = _tree(struct.unpack_from("<128I", raw, 55))
    end = len(raw) * 8
    bit = _OFFSET * 8
    body = bytearray()

    def symbol():
        nonlocal bit
        state = len(tree) - 1
        while state >= 128:
            _check(bit < end)
            state = tree[state][(raw[bit >> 3] >> (7 - (bit & 7))) & 1]
            bit += 1
        return state

    def take(width):
        nonlocal bit
        _check(bit + width <= end)
        index, shift = divmod(bit, 8)
        bit += width
        pair = raw[index] << 8
        if shift + width > 8:
            pair |= raw[index + 1]
        return (pair >> (16 - shift - width)) & ((1 << width) - 1)

    while len(body) < size:
        copy = take(1)
        n = 1 + copy + symbol()
        _check(len(body) + n <= size)
        if copy:
            back = 2 + symbol() * 128 + take(7)
            _check(n <= back <= len(body))
            start = len(body) - back
            body.extend(body[start:start + n])
        elif bit % 8 == 0:
            _check(bit + 8 * n <= end)
            body.extend(raw[bit // 8:bit // 8 + n])
            bit += 8 * n
        else:
            body.extend(take(8) for _ in range(n))
    _check(end - bit < 8 and raw[-1] & ((1 << (end - bit)) - 1) == 0)
    _check((high, low) == _checksum(body))
    return bytes(body)


def pack(data):
    """Use a full, uniform code tree. Every literal run starts on a byte."""
    _check(type(data) is bytes and 0 < len(data) <= MAX_TEXT)
    # With equal frequencies each leaf has width seven and the first
    # (lower numbered) leaf takes the one edge at every level.
    payload = bytearray()
    for pos in range(0, len(data), 128):
        block = data[pos:pos + 128]
        payload.append(128 - len(block))
        payload.extend(block)
    header = MAGIC + struct.pack("<4I", len(data), *_checksum(data), 0)
    return header + _OPTIONS + struct.pack("<I", 1) * 128 + payload
