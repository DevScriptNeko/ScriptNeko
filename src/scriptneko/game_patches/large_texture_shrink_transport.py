# SPDX-License-Identifier: GPL-3.0-only
"""Bounded stock-relative transport for TEX exports below the block-delta window."""

from gzip import compress
from hashlib import sha256
from struct import Struct
from zlib import decompressobj, error

from scriptneko.game_patches.delta import BLOCK, CHUNK, _xor
from scriptneko.game_patches.errors import PatchError


ALGORITHM = 'sn-large-shrink-stock-xor-gzip-v1'
MAGIC = b'SNLS\x01\r\n\x00'
HEADER = Struct('<8sII32s32s')
MAX_WIRE = HEADER.size + BLOCK + 1024
MAX_STOCK_BYTES = 128 * 1024**2


def valid_sizes(original_size, output_size):
    return (type(original_size) is int and type(output_size) is int
            and 2 * BLOCK <= original_size <= MAX_STOCK_BYTES and 0 < output_size < BLOCK)


def stock_prefix(original, original_size, output_size, checkpoint):
    if original.seek(0, 2) != original_size:
        raise PatchError('source_changed')
    original.seek(0)
    prefix = original.read(output_size)
    if len(prefix) != output_size:
        raise PatchError('source_changed')
    digest = sha256(prefix)
    remaining = original_size - output_size
    while remaining:
        checkpoint()
        width = min(CHUNK, remaining)
        block = original.read(width)
        if len(block) != width:
            raise PatchError('source_changed')
        digest.update(block)
        remaining -= width
    if original.read(1):
        raise PatchError('source_changed')
    return prefix, digest.digest()


def encode(original, target, destination, *, original_size, output_size, checkpoint=lambda: None):
    if not valid_sizes(original_size, output_size) or target.seek(0, 2) != output_size:
        raise PatchError('invalid_outputs')
    target.seek(0)
    after = target.read(output_size)
    if len(after) != output_size or target.read(1):
        raise PatchError('output_changed')
    prefix, stock_hash = stock_prefix(original, original_size, output_size, checkpoint)
    target_hash = sha256(after).digest()
    header = HEADER.pack(MAGIC, original_size, output_size, stock_hash, target_hash)
    wire = header + compress(_xor(prefix, after), compresslevel=6, mtime=0)
    if len(wire) > MAX_WIRE or destination.write(wire) != len(wire):
        raise PatchError('limit')
    return {'original_sha256': stock_hash.hex(), 'output_sha256': target_hash.hex(),
            'stock_copy_bytes': 0, 'stock_xor_bytes': output_size, 'literal_bytes': 0}


def decode(original, payload, output, *, original_size, output_size, checkpoint=lambda: None):
    payload.seek(0)
    wire = payload.read(MAX_WIRE + 1)
    if not valid_sizes(original_size, output_size) or not HEADER.size < len(wire) <= MAX_WIRE:
        raise PatchError('invalid_payload')
    magic, before_size, after_size, stock_hash, target_hash = HEADER.unpack_from(wire)
    if (magic, before_size, after_size) != (MAGIC, original_size, output_size):
        raise PatchError('invalid_payload')
    prefix, found_hash = stock_prefix(original, original_size, output_size, checkpoint)
    if found_hash != stock_hash:
        raise PatchError('source_changed')
    reader = decompressobj(wbits=31)
    try:
        residual = reader.decompress(wire[HEADER.size:], output_size + 1)
    except error as failure:
        raise PatchError('invalid_payload') from failure
    if len(residual) != output_size or not reader.eof or reader.unused_data or reader.unconsumed_tail:
        raise PatchError('invalid_payload')
    target = _xor(prefix, residual)
    if sha256(target).digest() != target_hash or output.write(target) != len(target):
        raise PatchError('invalid_payload')
    return {'size': output_size, 'sha256': target_hash.hex()}
