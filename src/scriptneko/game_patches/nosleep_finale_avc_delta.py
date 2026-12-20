# SPDX-License-Identifier: GPL-3.0-only
"""Write a stock-relative delta for prepared, fixed-extent AVC access units."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from scriptneko.game_patches.delta import BLOCK, MAGIC, MAX_BYTES, _xor
from scriptneko.game_patches.errors import PatchError


def encode(original, target, output, size, ranges, checkpoint=lambda: None, progress=None):
    if not BLOCK <= size <= MAX_BYTES or not ranges or len(ranges) > size // 4:
        raise PatchError('invalid_outputs')
    cursor = 0
    for start, count in ranges:
        if not cursor <= start < start + count <= size:
            raise PatchError('invalid_outputs')
        cursor = start + count
    limit = len(ranges)
    baseline, following = sha256(), sha256()
    index = position = copied = xor = 0
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as wire:
        wire.write(MAGIC + pack('<QQ', size, size))
        while position < size:
            checkpoint()
            width = BLOCK if size - position >= 2 * BLOCK else size - position
            end = position + width
            before, after = original.read(width), target.read(width)
            if len(before) != width or len(after) != width:
                raise PatchError('output_changed')
            baseline.update(before)
            following.update(after)
            unchecked = position
            while index < limit:
                start, count = ranges[index]
                stop = start + count
                if start >= end:
                    break
                a, b = unchecked - position, max(unchecked, start) - position
                if before[a:b] != after[a:b]:
                    raise PatchError('output_changed')
                unchecked = min(end, stop)
                if unchecked < stop:
                    break
                index += 1
            if before[unchecked - position:] != after[unchecked - position:]:
                raise PatchError('output_changed')
            if before == after and width == BLOCK:
                wire.write(b'C' + pack('<QI', position, width))
                copied += width
            else:
                wire.write(b'X' + pack('<QI', position, width))
                wire.write(_xor(before, after))
                xor += width
            position = end
            if progress:
                progress(position)
        if original.read(1) or target.read(1):
            raise PatchError('output_changed')
        wire.write(b'E')
    return dict(original_sha256=baseline.hexdigest(), output_sha256=following.hexdigest(),
                stock_copy_bytes=copied, stock_xor_bytes=xor, literal_bytes=0)


from .nosleep_finale_avc_stock import PROFILE, STOCK
from .nosleep_finale_extra_stock import PROFILE as EXTRA_PROFILE, STOCKS as EXTRA_STOCKS

from .nosleep_finale_union_stock import PROFILE as UNION_PROFILE, STOCKS as UNION_STOCKS

UNION_BY_NAME = {row[0]: row for row in UNION_STOCKS.values()}
EXTRA_BY_NAME = {row[0]: row for row in EXTRA_STOCKS.values()}


def matches(profile, name, path):
    identity = profile["profile_id"], profile["version"]
    if identity == UNION_PROFILE:
        return name == path and name in UNION_BY_NAME
    allowed = {STOCK[0], *EXTRA_BY_NAME} if identity == EXTRA_PROFILE else {STOCK[0]} if identity == PROFILE else set()
    return name == path and name in allowed


def encode_build(original, target, output, before, after, checkpoint, progress, *, name, profile=None):
    identity = (profile.get("profile_id"), profile.get("version")) if profile else None
    if identity == UNION_PROFILE:
        _, size, expected, groups = UNION_BY_NAME[name]
    else:
        _, size, expected, groups = STOCK if name == STOCK[0] else EXTRA_BY_NAME[name]
    if before != {'size': size, 'sha256': expected} or after['size'] != size:
        raise PatchError('invalid_outputs')
    ranges = sorted(span for spans in groups.values() for span in spans)
    return encode(original, target, output, size, ranges, checkpoint or (lambda: None), progress)
