# SPDX-License-Identifier: GPL-3.0-only
"""Bounded stock-only delta candidate for short, fixed-size resource carriers."""

from gzip import compress
from hashlib import sha256
import struct
import zlib

from scriptneko.game_patches.delta import BLOCK, _xor
from scriptneko.game_patches.errors import PatchError


ALGORITHM = 'sn-short-stock-xor-gzip-v1'
MAGIC = b'SNSX\x01\r\n\0'
HEADER = struct.Struct('<8sH32s32s')
MAX_WIRE = HEADER.size + BLOCK + 64


def encode(original, revised):
    if not 0 < len(original) == len(revised) < BLOCK:
        raise PatchError('invalid_outputs')
    header = HEADER.pack(MAGIC, len(original), sha256(original).digest(), sha256(revised).digest())
    return header + compress(_xor(original, revised), compresslevel=6, mtime=0)


def decode(original, wire, *, output_size):
    if not HEADER.size < len(wire) <= MAX_WIRE:
        raise PatchError('invalid_payload')
    magic, size, source, target = HEADER.unpack_from(wire)
    if magic != MAGIC or not 0 < size == output_size < BLOCK:
        raise PatchError('invalid_payload')
    if size != len(original) or sha256(original).digest() != source:
        raise PatchError('source_changed')

    # Require a single complete member and bound decompressed output
    # independently of gzip metadata and its compression ratio.
    decompressor = zlib.decompressobj(wbits=31)
    try:
        residual = decompressor.decompress(wire[HEADER.size:], size + 1)
    except zlib.error as error:
        raise PatchError('invalid_payload') from error
    if (len(residual) != size or not decompressor.eof or decompressor.unused_data
            or decompressor.unconsumed_tail):
        raise PatchError('invalid_payload')

    revised = _xor(original, residual)
    if sha256(revised).digest() != target:
        raise PatchError('invalid_payload')
    return revised
