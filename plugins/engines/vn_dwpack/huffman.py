"""Bounded Divide Huffman chunks from plain DW_PACK resource archives.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections import Counter
from functools import lru_cache
from heapq import heapify, heappop, heappush
from struct import Struct

from scriptneko.sdk import GameAssetError

HEADER = Struct('<4I')
RECORD = Struct('<3I')
CHUNK = 0x20000
MAX_BYTES = 64 * 1024 * 1024
LOOKUP_BITS = 10
LOOKUP_MASK = (1 << LOOKUP_BITS) - 1


def fail(code, message):
    raise GameAssetError(code, message)


class Bits:
    def __init__(self, raw):
        self.raw = raw
        self.pos = 0

    def read(self, count):
        end = self.pos + count
        if end > len(self.raw) * 8:
            fail('huffman', 'DW_PACK bitstream ends unexpectedly')
        start = self.pos
        self.pos = end
        a, b = start // 8, (end + 7) // 8
        return (int.from_bytes(self.raw[a:b], 'big') >> (b * 8 - end)) & ((1 << count) - 1)


def tree(bits, depth=0):
    if depth >= 32:
        fail('huffman', 'DW_PACK Huffman tree exceeds its depth bound')
    if bits.read(1):
        return (tree(bits, depth + 1), tree(bits, depth + 1))
    return bits.read(8)


def codes(node, code=0, length=0):
    if type(node) is int:
        yield node, code, length
        return
    yield from codes(node[0], code << 1, length + 1)
    yield from codes(node[1], (code << 1) | 1, length + 1)


def decode_symbols(raw, edges, position, output):
    for index in range(len(output)):
        node = 0
        while node >= 0:
            if position >= len(raw) * 8:
                return False
            bit = (raw[position >> 3] >> (7 - (position & 7))) & 1
            node = edges[node, bit]
            position += 1
        output[index] = -node - 1
    return True


@lru_cache(maxsize=1)
def accelerated_decoder():
    try:
        import numpy as np
        from numba import njit
    except ImportError:
        return None
    return np, njit(nogil=True, cache=False)(decode_symbols)


def accelerated_output(data, count, root, position):
    accelerator = accelerated_decoder()
    if accelerator is None:
        return None
    np, decode = accelerator
    edges = []

    def add(node):
        if type(node) is int:
            return -node - 1
        index = len(edges)
        edges.append(None)
        edges[index] = (add(node[0]), add(node[1]))
        return index

    add(root)
    output = np.empty(count, dtype=np.uint8)
    if not decode(np.frombuffer(data, dtype=np.uint8), np.asarray(edges, dtype=np.int32), position, output):
        fail('huffman', 'DW_PACK Huffman payload is truncated')
    return output.tobytes()


def chunk_decode(data, count):
    bits = Bits(data)
    root = tree(bits)
    if type(root) is int:
        return bytes((root,)) * count
    leaves = tuple(codes(root))
    if len(leaves) > 256 or len({leaf for leaf, _, _ in leaves}) != len(leaves):
        fail('huffman', 'DW_PACK Huffman tree has duplicate or excessive leaves')
    if count >= 4096:
        output = accelerated_output(data, count, root, bits.pos)
        if output is not None:
            return output
    lookup = [None] * (1 << LOOKUP_BITS)
    for symbol, code, width in leaves:
        if width <= LOOKUP_BITS:
            stride = 1 << (LOOKUP_BITS - width)
            start = code * stride
            lookup[start:start + stride] = [(symbol, width)] * stride
    output = bytearray(count)
    data_bits = len(data) * 8
    pos = bits.pos
    padded = data + b'\0\0'
    for idx in range(count):
        if pos >= data_bits:
            fail('huffman', 'DW_PACK Huffman payload is truncated')
        byte = pos >> 3
        word = (padded[byte] << 16) | (padded[byte + 1] << 8) | padded[byte + 2]
        entry = lookup[(word >> (24 - LOOKUP_BITS - (pos & 7))) & LOOKUP_MASK]
        if entry is None:
            bits.pos = pos
            node = root
            while type(node) is tuple:
                node = node[bits.read(1)]
            symbol, pos = node, bits.pos
        else:
            symbol, consumed = entry
            pos += consumed
        if pos > data_bits:
            fail('huffman', 'DW_PACK Huffman payload is truncated')
        output[idx] = symbol
    return bytes(output)


def compression_index(raw, expected):
    if type(raw) is not bytes or len(raw) < HEADER.size or not 1 <= expected <= MAX_BYTES:
        fail('compression', 'Invalid DW_PACK compression header')
    magic, chunks, nominal, offset = HEADER.unpack_from(raw)
    if (magic != 0x1234 or nominal != CHUNK or not 1 <= chunks <= MAX_BYTES // CHUNK
            or HEADER.size + chunks * RECORD.size != offset or offset > len(raw)):
        fail('compression', 'Unsupported DW_PACK compression layout')
    rows, prior_end, total = [], 0, 0
    for index in range(chunks):
        size, packed, start = RECORD.unpack_from(raw, HEADER.size + index * RECORD.size)
        if (not 1 <= size <= nominal or not packed or start < prior_end
                or offset + start + packed > len(raw) or (index + 1 < chunks and size != nominal)):
            fail('compression', 'Invalid DW_PACK compressed chunk interval')
        prior_end = start + packed
        total += size
        rows.append((size, offset + start, offset + prior_end))
    if total != expected:
        fail('compression', 'DW_PACK expanded size differs from directory')
    return rows


def decompress(raw, expected, *, prefix=None):
    rows = compression_index(raw, expected)
    if prefix is not None:
        size, start, end = rows[0]
        if type(prefix) is not int or not 0 <= prefix <= size:
            fail('compression', 'DW_PACK prefix exceeds the first chunk')
        return chunk_decode(raw[start:end], prefix)
    return b''.join(chunk_decode(raw[start:end], size) for size, start, end in rows)


class BitWriter:
    def __init__(self):
        self.buffer = bytearray()
        self.bits = 0
        self.length = 0

    def push(self, value, width):
        self.bits = (self.bits << width) | value
        self.length += width
        while self.length >= 8:
            self.length -= 8
            self.buffer.append(self.bits >> self.length)
            self.bits &= (1 << self.length) - 1

    def finish(self):
        if self.length:
            self.buffer.append(self.bits << (8 - self.length))
        return bytes(self.buffer)


def chunk_encode(data):
    queue = [(amount, i, symbol) for i, (symbol, amount) in enumerate(sorted(Counter(data).items()))]
    heapify(queue)
    serial = len(queue)
    while len(queue) > 1:
        left, _, a = heappop(queue)
        right, _, b = heappop(queue)
        heappush(queue, (left + right, serial, (a, b)))
        serial += 1
    root = queue[0][2]
    writer = BitWriter()

    def emit(node):
        if type(node) is int:
            writer.push(node, 9)
        else:
            writer.push(1, 1)
            emit(node[0])
            emit(node[1])

    emit(root)
    key = {symbol: (code, width) for symbol, code, width in codes(root)}
    for value in data:
        writer.push(*key[value])
    return writer.finish()


def compress(raw):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
        fail('limit', 'DW_PACK replacement exceeds its compression budget')
    records, chunks, size = [], [], 0
    for offset in range(0, len(raw), CHUNK):
        data = raw[offset:offset + CHUNK]
        chunk = chunk_encode(data)
        records.append(RECORD.pack(len(data), len(chunk), size))
        chunks.append(chunk)
        size += len(chunk)
    start = HEADER.size + len(records) * RECORD.size
    return b''.join((HEADER.pack(0x1234, len(records), CHUNK, start), *records, *chunks))
