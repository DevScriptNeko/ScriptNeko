"""Private same-extent DivideHuffman update; reuse all unchanged native chunks.

SPDX-License-Identifier: GPL-3.0-only
The original tree is reused when it contains every changed byte value. Otherwise
the existing independent bounded encoder builds a replacement tree for one chunk.
"""
from functools import lru_cache
from struct import pack

import numpy as np

from scriptneko.sdk import GameAssetError
from plugins.vn_dwpack.huffman import (Bits, tree, codes, chunk_decode, chunk_encode,
    compression_index, MAX_BYTES, CHUNK, HEADER, RECORD)


def fail(message):
    raise GameAssetError('chunk-recompression', message)


def encode_bits(values, native_prefix, prefix_bits, code_values, widths, output):
    for i in range((prefix_bits+7)//8):
        output[i] = native_prefix[i]
    if prefix_bits % 8:
        output[prefix_bits//8] &= (255 << (8-prefix_bits % 8)) & 255
    position = prefix_bits
    for value in values:
        code = int(code_values[value])
        remaining = int(widths[value])
        while remaining:
            room = 8-(position & 7)
            take = min(room, remaining)
            remaining -= take
            output[position >> 3] |= ((code >> remaining) & ((1 << take)-1)) << (room-take)
            position += take
    return position


@lru_cache(maxsize=1)
def encoder():
    try:
        from numba import njit
    except ImportError:
        return encode_bits
    return njit(cache=False)(encode_bits)


def bit_count(raw, widths, prefix_bits):
    histogram = np.bincount(np.frombuffer(raw, np.uint8), minlength=256)
    return prefix_bits+int(np.dot(histogram, widths.astype(np.int64)))


def tree_preserving_chunk(native, original, replacement):
    bits = Bits(native)
    root = tree(bits)
    leaves = tuple(codes(root))
    if len(leaves) > 256 or len({symbol for symbol, _, _ in leaves}) != len(leaves):
        fail('Duplicate or excessive native Huffman leaves')
    widths = np.full(256, -1, dtype=np.int16)
    values = np.zeros(256, dtype=np.uint32)
    for symbol, value, width in leaves:
        widths[symbol], values[symbol] = width, value
    if np.any(widths[np.frombuffer(original, np.uint8)] < 0):
        fail('Original expanded bytes are absent from the native tree')
    consumed = bit_count(original, widths, bits.pos)
    if (consumed+7)//8 != len(native) or (consumed % 8 and native[-1] & ((1 << (8-consumed % 8))-1)):
        fail('Opaque trailing bytes or nonzero native Huffman padding')
    if np.any(widths[np.frombuffer(replacement, np.uint8)] < 0):
        return chunk_encode(replacement), False
    required = bit_count(replacement, widths, bits.pos)
    if not 1 <= (required+7)//8 <= CHUNK*4+4096:
        fail('Native chunk bitstream exceeds its bounded code budget')
    output = np.zeros((required+7)//8, np.uint8)
    position = encoder()(np.frombuffer(replacement, np.uint8),
        np.frombuffer(native, np.uint8), bits.pos, values, widths, output)
    if position != required:
        fail('Encoder emitted an inconsistent native bit count')
    return output.tobytes(), True


def recompress(native, original, replacement, *, check=None):
    if (type(native) is not bytes or type(original) is not bytes or type(replacement) is not bytes
            or not 1 <= len(original) <= MAX_BYTES or len(replacement) != len(original)):
        fail('Expected original and changed expanded bytes with identical bounded extents')
    rows = compression_index(native, len(original))
    prior, expanded = HEADER.size+len(rows)*RECORD.size, 0
    output_chunks, output_rows, offset = [], [], 0
    counts = {'unchanged_chunks': 0, 'changed_chunks': 0, 'same_tree_chunks': 0,
              'new_tree_chunks': 0}
    for size, start, end in rows:
        if check is not None:
            check()
        if start != prior:
            fail('Opaque native chunk gaps cannot be discarded')
        prior = end
        body = native[start:end]
        before, after = original[expanded:expanded+size], replacement[expanded:expanded+size]
        if chunk_decode(body, size) != before:
            fail('Original expanded bytes do not match the native source witness')
        if before == after:
            encoded = body
            counts['unchanged_chunks'] += 1
        else:
            encoded, same_tree = tree_preserving_chunk(body, before, after)
            if chunk_decode(encoded, size) != after:
                fail('Changed native chunk failed independent fresh decoding')
            counts['changed_chunks'] += 1
            counts['same_tree_chunks' if same_tree else 'new_tree_chunks'] += 1
        output_rows.append(RECORD.pack(size, len(encoded), offset))
        output_chunks.append(encoded)
        offset += len(encoded)
        expanded += size
    if prior != len(native):
        fail('Opaque native compressed tail cannot be discarded')
    if not counts['changed_chunks']:
        return native, counts
    start = HEADER.size+len(rows)*RECORD.size
    output = b''.join((HEADER.pack(0x1234, len(rows), CHUNK, start), *output_rows, *output_chunks))
    if len(output) > MAX_BYTES:
        fail('Changed native compressed member exceeds the source budget')
    return output, counts
