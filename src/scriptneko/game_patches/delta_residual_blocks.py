# SPDX-License-Identifier: GPL-3.0-only
"""Encode bounded, disjoint stock-relative XOR blocks in the existing delta format."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from .delta import BLOCK, CHUNK, MAGIC, MAX_BYTES, _check, _xor
from .errors import PatchError
from .reader import hash_stream


def encode_residual_blocks(original, target, output, original_size, output_size, blocks, checkpoint, progress):
    if (not 0 < original_size <= MAX_BYTES or not 0 < output_size <= MAX_BYTES
            or type(blocks) is not tuple or not 0 < len(blocks) <= output_size//BLOCK):
        raise PatchError('invalid_outputs')
    stop = 0
    for entry in blocks:
        if type(entry) is not tuple or len(entry) != 2 or any(type(value) is not int for value in entry):
            raise PatchError('invalid_outputs')
        out_at, stock_at = entry
        if not (stop <= out_at <= output_size-BLOCK and 0 <= stock_at <= original_size-BLOCK):
            raise PatchError('invalid_outputs')
        stop = out_at+BLOCK
    original_record = hash_stream(original, original_size, checkpoint)
    if original_record['size'] != original_size:
        raise PatchError('source_changed')
    target_hash, cursor = sha256(), 0

    def receive(length):
        _check(checkpoint)
        data = target.read(length)
        if len(data) != length:
            raise PatchError('output_changed')
        target_hash.update(data)
        return data

    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as wire:
        wire.write(MAGIC+pack('<QQ',original_size,output_size))

        def write_literals(end):
            nonlocal cursor
            while cursor < end:
                block = receive(min(CHUNK,end-cursor))
                wire.write(b'A'+pack('<I',len(block)))
                wire.write(block)
                cursor += len(block)
                if progress:
                    progress(cursor)

        for out_at, stock_at in blocks:
            write_literals(out_at)
            original.seek(stock_at)
            base, wanted = original.read(BLOCK), receive(BLOCK)
            if len(base) != BLOCK:
                raise PatchError('source_changed')
            if base == wanted:
                wire.write(b'C'+pack('<QI',stock_at,BLOCK))
            else:
                wire.write(b'X'+pack('<QI',stock_at,BLOCK))
                wire.write(_xor(base,wanted))
            cursor += BLOCK
            if progress:
                progress(cursor)
        write_literals(output_size)
        if target.read(1):
            raise PatchError('output_changed')
        wire.write(b'E')
    return {'original_sha256':original_record['sha256'],'output_sha256':target_hash.hexdigest()}
