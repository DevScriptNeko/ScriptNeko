# SPDX-License-Identifier: GPL-3.0-only
"""Encode unequal-length WebM payloads with existing SNDP stock copy/XOR."""

from bisect import bisect_right
from collections import Counter
from gzip import GzipFile
from hashlib import sha256
from struct import pack
from zlib import compress

from scriptneko.game_patches import delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream


def anchors(extents, stops, position, width, original_size):
    end = position + width
    overlaps = Counter()
    for index in range(bisect_right(stops, position), len(extents)):
        source, target, length = extents[index]
        if target >= end:
            break
        overlaps[source - target] += min(target + length, end) - max(target, position)
    plausible = [position + shift for shift, _ in overlaps.most_common(5)]
    plausible.append(position)
    return tuple(dict.fromkeys(min(max(0, anchor), original_size - width) for anchor in plausible))


def best_delta(source, target, choices):
    winning = None
    for offset in choices:
        source.seek(offset)
        baseline = source.read(len(target))
        if len(baseline) != len(target):
            raise PatchError('source_changed')
        if baseline == target and len(target) == delta.BLOCK:
            return b'C', offset, b''
        difference = delta._xor(baseline, target)
        width = len(compress(difference, level=1))
        if winning is None or width < winning[0]:
            winning = (width, offset, difference)
    return b'X', winning[1], winning[2]


def encode(original, target, output, original_size, output_size, extents, checkpoint, *, max_output=119_999_999):
    if not (2 * delta.BLOCK <= min(original_size, output_size) and original_size < 120_000_000 and output_size <= max_output
            and all(0 <= source < source + length <= original_size and 0 <= at < at + length <= output_size
                    for source, at, length in extents)
            and all(at + length <= after[1] for (_, at, length), after in zip(extents, extents[1:]))):
        raise PatchError('invalid_outputs')
    stops = [at + length for _, at, length in extents]
    original.seek(0)
    target.seek(0)
    witness = hash_stream(original, original_size, checkpoint)
    if witness['size'] != original_size:
        raise PatchError('source_changed')
    output_hash = sha256()
    position = copied = xored = 0
    with GzipFile(fileobj=output, mode='wb', filename='', mtime=0) as compressed:
        compressed.write(delta.MAGIC + pack('<QQ', original_size, output_size))
        while position < output_size:
            checkpoint()
            remaining = output_size - position
            width = delta.BLOCK if remaining >= 2 * delta.BLOCK else remaining
            revised = target.read(width)
            if len(revised) != width:
                raise PatchError('output_changed')
            output_hash.update(revised)
            command, offset, payload = best_delta(original, revised, anchors(extents, stops, position, width, original_size))
            compressed.write(command + pack('<QI', offset, width))
            if command == b'C':
                copied += width
            else:
                compressed.write(payload)
                xored += width
            position += width
        if target.read(1):
            raise PatchError('output_changed')
        compressed.write(b'E')
    return dict(original_sha256=witness['sha256'], output_sha256=output_hash.hexdigest(),
                stock_copy_bytes=copied, stock_xor_bytes=xored, literal_bytes=0)
