# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative shrink into a nonempty sub-block destination."""

from gzip import compress
from hashlib import sha256
from struct import Struct
from zlib import decompressobj, error

from scriptneko.game_patches.delta import BLOCK, _xor
from scriptneko.game_patches.errors import PatchError


ALGORITHM = 'sn-midblock-shrink-stock-xor-gzip-v1'
MAGIC = b'SNMS\x01\r\n\0'
HEADER = Struct('<8sII32s32s')
MAX_WIRE = HEADER.size + BLOCK + 1024


def valid_sizes(stock_size, target_size):
    return (type(stock_size) is int and type(target_size) is int
            and BLOCK <= stock_size < 2 * BLOCK and 0 < target_size < BLOCK)


def encode(stock, target):
    if type(stock) is not bytes or type(target) is not bytes or not valid_sizes(len(stock), len(target)):
        raise PatchError('invalid_outputs')
    header = HEADER.pack(MAGIC, len(stock), len(target), sha256(stock).digest(), sha256(target).digest())
    residual = _xor(stock[:len(target)], target)
    payload = header + compress(residual, compresslevel=6, mtime=0)
    if len(payload) > MAX_WIRE:
        raise PatchError('limit')
    return payload


def decode(stock, wire, *, output_size):
    if type(wire) is not bytes or not HEADER.size < len(wire) <= MAX_WIRE:
        raise PatchError('invalid_payload')
    magic, stock_size, target_size, stock_hash, target_hash = HEADER.unpack_from(wire)
    if (magic != MAGIC or not valid_sizes(stock_size, target_size)
            or type(output_size) is not int or target_size != output_size):
        raise PatchError('invalid_payload')
    if type(stock) is not bytes or len(stock) != stock_size or sha256(stock).digest() != stock_hash:
        raise PatchError('source_changed')
    reader = decompressobj(wbits=31)
    try:
        residual = reader.decompress(wire[HEADER.size:], target_size + 1)
    except error as failure:
        raise PatchError('invalid_payload') from failure
    if len(residual) != target_size or not reader.eof or reader.unused_data or reader.unconsumed_tail:
        raise PatchError('invalid_payload')
    target = _xor(stock[:target_size], residual)
    if sha256(target).digest() != target_hash:
        raise PatchError('invalid_payload')
    return target
