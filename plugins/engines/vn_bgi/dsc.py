# SPDX-License-Identifier: GPL-3.0-only
"""Independent strict DSC1 compression helper, without script interpretation.

Facts: morkt/GARbro ArcFormats/Ethornell/ArcBGI.cs at commit
9d13e023a2116fb04f5295ddd9c8b0d5568508b5 (per-file MIT).
Only format facts are used; no external implementation is incorporated.
The self-contained seed represents Huffman metadata, not an external key.
No BSE, executable, credential, filter or registry integration is provided.
"""
from dataclasses import dataclass
import struct

from scriptneko.sdk import GameAssetError

MAGIC = b'DSC FORMAT 1.00\0'
MAX_NATIVE = 128 * 1024**2
MAX_EXPANDED = 64 * 1024**2
TABLE_START = 32
PAYLOAD_START = 544


def _fail(code, message):
    raise GameAssetError(code, message)


def _check(cancellation):
    if cancellation is not None:
        cancellation.check()


def _representation(values, seed, encode):
    result = bytearray()
    constant = int.from_bytes(MAGIC[:2], 'little') << 16
    for value in values:
        product = 20021 * (seed & 65535)
        high = ((constant | (seed >> 16)) * 20021 + seed * 346 + (product >> 16)) & 65535
        seed = ((high << 16) + (product & 65535) + 1) & 0xffffffff
        result.append((value + high if encode else value - high) & 255)
    return bytes(result)


def _prefix(lengths):
    counts = [0] * 33
    for depth in lengths:
        if depth > 32:
            _fail('compression', 'DSC1 Huffman depth exceeds32')
        counts[depth] += 1
    if not 2 <= 512 - counts[0] <= 512:
        _fail('compression', 'DSC1 requires at least two Huffman symbols')
    slots = 1
    for depth in range(1, 33):
        slots = 2 * slots - counts[depth]
        if slots < 0:
            _fail('compression', 'DSC1 Huffman prefixes overlap')
    if slots:
        _fail('compression', 'DSC1 requires a complete Huffman prefix tree')
    first, code = [0] * 33, 0
    for depth in range(1, 33):
        code = (code + (counts[depth - 1] if depth > 1 else 0)) << 1
        first[depth] = code
    by_depth = [{} for _ in range(33)]
    lookup = [None] * 1024
    for symbol, depth in enumerate(lengths):
        if not depth:
            continue
        code = first[depth]
        first[depth] += 1
        by_depth[depth][code] = symbol
        if depth <= 10:
            start = code << (10 - depth)
            lookup[start:start + (1 << (10 - depth))] = [(symbol, depth)] * (1 << (10 - depth))
    return by_depth, lookup


class _Bits:
    def __init__(self, raw):
        self.raw, self.position = raw, 0

    @property
    def remaining(self):
        return len(self.raw) * 8 - self.position

    def peek(self, amount):
        if amount > self.remaining:
            _fail('truncated', 'DSC1 bitstream is truncated')
        if not amount:
            return 0
        start = self.position // 8
        end = (self.position + amount + 7) // 8
        value = int.from_bytes(self.raw[start:end], 'big')
        return (value >> (end * 8 - self.position - amount)) & ((1 << amount) - 1)

    def take(self, amount):
        result = self.peek(amount)
        self.position += amount
        return result


@dataclass(frozen=True)
class Snapshot:
    raw: bytes
    data: bytes
    token_count: int


def decode(raw, cancellation=None):
    """Return immutable original/enlarged bytes for exactly the DSC1 subset."""
    _check(cancellation)
    if type(raw) is not bytes or not PAYLOAD_START <= len(raw) <= MAX_NATIVE:
        _fail('limit', 'DSC1 source length is outside its native budget')
    if raw[:16] != MAGIC:
        _fail('variant', 'Only exact DSC FORMAT1.00 framing is supported')
    seed, expected, tokens = struct.unpack_from('<III', raw, 16)
    if expected > MAX_EXPANDED or tokens > expected or tokens > (len(raw) - PAYLOAD_START) * 8:
        _fail('limit', 'DSC1 output or token count is outside its bounds')
    if bool(expected) != bool(tokens) or expected > tokens * 257:
        _fail('compression', 'DSC1 output and token counts disagree')
    lengths = _representation(raw[TABLE_START:PAYLOAD_START], seed, False)
    tables, lookup = _prefix(lengths)
    _check(cancellation)
    bits, output, position = _Bits(raw[PAYLOAD_START:]), bytearray(expected), 0
    for ordinal in range(tokens):
        if ordinal % 1024 == 0:
            _check(cancellation)
        found = lookup[bits.peek(10)] if bits.remaining >= 10 else None
        if found is not None:
            symbol, depth = found
            bits.position += depth
        else:
            symbol, code = None, 0
            for depth in range(1, 33):
                code = code * 2 + bits.take(1)
                symbol = tables[depth].get(code)
                if symbol is not None:
                    break
            if symbol is None:
                _fail('compression', 'DSC1 Huffman symbol is absent')
        if symbol < 256:
            if position == expected:
                _fail('compression', 'DSC1 literal exceeds its output count')
            output[position] = symbol
            position += 1
        else:
            count, distance = symbol - 254, bits.take(12) + 2
            if distance > position or count > expected - position:
                _fail('compression', 'DSC1 LZ extent is outside prior output or canvas')
            for _ in range(count):
                output[position] = output[position - distance]
                position += 1
    if position != expected:
        _fail('compression', 'DSC1 tokens do not fill the exact output count')
    if bits.remaining > 31 or bits.take(bits.remaining):
        _fail('trailing', 'DSC1 has nonzero or oversized trailing data')
    _check(cancellation)
    return Snapshot(raw, bytes(output), tokens)


def encode(snapshot, data, cancellation=None):
    """Keep no-op bytes or emit a complete literal-only DSC1 representation."""
    if type(snapshot) is not Snapshot or type(data) is not bytes:
        _fail('snapshot', 'DSC1 encoding needs its original snapshot and immutable data')
    canonical = decode(snapshot.raw, cancellation)
    if (type(snapshot.data) is not bytes or snapshot.data != canonical.data
            or type(snapshot.token_count) is not int or snapshot.token_count != canonical.token_count):
        _fail('snapshot', 'DSC1 snapshot fields differ from original native bytes')
    if len(data) > MAX_EXPANDED:
        _fail('limit', 'DSC1 changed output exceeds64MiB')
    if data == canonical.data:
        return canonical.raw
    header = bytearray(canonical.raw[:TABLE_START])
    struct.pack_into('<II', header, 20, len(data), len(data))
    seed = struct.unpack_from('<I', header, 16)[0]
    lengths = bytes([8]) * 256 + bytes(256)
    result = bytes(header) + _representation(lengths, seed, True) + data
    _check(cancellation)
    return result
