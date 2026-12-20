# SPDX-License-Identifier: GPL-3.0-only

import gzip
from hashlib import sha256
import struct

from .delta import BLOCK, CHUNK, MAGIC, MAX_BYTES, _check
from .errors import PatchError


def encode_copy_ranges(original, target, output, original_size, output_size, ranges, checkpoint, progress):
    if not 0 <= original_size <= MAX_BYTES or not 0 <= output_size <= MAX_BYTES:
        raise PatchError('limit')
    if (type(ranges) is not tuple or not ranges or len(ranges) > MAX_BYTES // BLOCK
            or any(type(row) is not tuple or len(row) != 3 or any(type(value) is not int for value in row)
                   for row in ranges)):
        raise PatchError('invalid_outputs')
    baseline, remaining = sha256(), original_size
    while remaining:
        _check(checkpoint)
        raw = original.read(min(CHUNK, remaining))
        if not raw:
            raise PatchError('source_changed')
        baseline.update(raw)
        remaining -= len(raw)
    if original.read(1):
        raise PatchError('source_changed')
    following, position = sha256(), 0

    def read_target(length):
        block = target.read(length)
        if len(block) != length:
            raise PatchError('output_changed')
        following.update(block)
        return block

    with gzip.GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as compressed:
        compressed.write(MAGIC + struct.pack('<QQ', original_size, output_size))

        def literals(end):
            nonlocal position
            while position < end:
                _check(checkpoint)
                block = read_target(min(CHUNK, end - position))
                compressed.write(b'A' + struct.pack('<I', len(block)))
                compressed.write(block)
                position += len(block)
                if progress:
                    progress(position)

        prior_end = 0
        for source_at, target_at, length in ranges:
            if not (0 <= source_at < source_at + length <= original_size
                    and prior_end <= target_at < target_at + length <= output_size):
                raise PatchError('invalid_outputs')
            prior_end = target_at + length
            length -= length % BLOCK
            if length == 0:
                continue
            literals(target_at)
            original.seek(source_at)
            for offset in range(0, length, BLOCK):
                _check(checkpoint)
                block = read_target(BLOCK)
                if original.read(BLOCK) != block:
                    raise PatchError('output_changed')
                compressed.write(b'C' + struct.pack('<QI', source_at + offset, BLOCK))
                position += BLOCK
                if progress:
                    progress(position)
        literals(output_size)
        if target.read(1):
            raise PatchError('output_changed')
        compressed.write(b'E')
    return {'original_sha256': baseline.hexdigest(), 'output_sha256': following.hexdigest()}
