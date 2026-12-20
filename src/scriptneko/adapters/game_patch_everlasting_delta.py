# SPDX-License-Identifier: GPL-3.0-only
"""Map identical audio and Theora packet bytes in the verified Steam opening."""

from bisect import bisect_right
from collections import Counter

from scriptneko.game_patches.delta import BLOCK
from .game_patch_everlasting_ogg import (THEORA, VORBIS, codecs, read_pages, require, streams,
                                         theora_headers_and_frames)


def packet_spans(pages):
    pending = []
    for page in pages:
        offset = page.offset + 27 + len(page.laces)
        count = 0
        for size in page.laces:
            count += size
            if size < 255:
                if count:
                    pending.append((offset, count))
                yield pending
                pending = []
                offset += count
                count = 0
        if count:
            pending.append((offset, count))
    require(not pending, 'Partial Ogg packet in physical range map')


def same_packet_ranges(stock, target):
    stock_index = target_index = stock_used = target_used = 0
    while stock_index < len(stock) and target_index < len(target):
        old_at, old_size = stock[stock_index]
        new_at, new_size = target[target_index]
        length = min(old_size-stock_used, new_size-target_used)
        yield old_at+stock_used, new_at+target_used, length
        stock_used += length
        target_used += length
        if stock_used == old_size:
            stock_used = 0
            stock_index += 1
        if target_used == new_size:
            target_used = 0
            target_index += 1
    require(stock_index == len(stock) and target_index == len(target), 'Equal Ogg packet has inconsistent spans')


def physical_ranges(stock, target, check):
    old, new = (streams(read_pages(path,check=check)) for path in (stock,target))
    identities = codecs(old)
    require(identities == codecs(new), 'Logical Ogg identities changed')
    audio, video = (identities[media] for media in (VORBIS, THEORA))
    ranges = []
    for previous, current in zip(old[audio], new[audio], strict=True):
        require(previous.raw == current.raw, 'Audio page changed before compact export')
        ranges.append((previous.offset, current.offset, len(current.raw)))
    old_headers, old_frames = theora_headers_and_frames(old[video])
    new_headers, new_frames = theora_headers_and_frames(new[video])
    require(old_headers == new_headers, 'Ogg video headers changed before compact export')
    old_physical, new_physical = (packet_spans(container[video]) for container in (old, new))
    for before, after, before_parts, after_parts in zip(old_headers+old_frames, new_headers+new_frames,
                                                        old_physical, new_physical, strict=True):
        if before == after:
            ranges.extend(same_packet_ranges(before_parts, after_parts))
    ranges.sort(key=lambda item: item[1])
    require(all(a[1]+a[2] <= b[1] for a,b in zip(ranges, ranges[1:])), 'Target Ogg copy ranges overlap')
    return ranges


def scored_blocks(ranges, source_size, target_size, adaptive, check):
    starts = set(range(0, target_size-BLOCK+1, BLOCK))
    if adaptive:
        for _, target, length in ranges:
            if length >= BLOCK//16:
                starts.update((target, target+length-BLOCK))
    first = 0
    for start in sorted(point for point in starts if 0 <= point <= target_size-BLOCK):
        check()
        stop = start+BLOCK
        while first < len(ranges) and ranges[first][1] + ranges[first][2] <= start:
            first += 1
        candidates = Counter()
        for i in range(first, len(ranges)):
            old, new, length = ranges[i]
            if new >= stop:
                break
            offset = start + old - new
            if 0 <= offset <= source_size-BLOCK:
                candidates[offset] += min(stop, new+length)-max(start, new)
        if candidates:
            offset, exact = candidates.most_common(1)[0]
            if exact >= BLOCK//6:
                yield start, offset, exact


def block_offsets(ranges, source_size, target_size, adaptive, check):
    candidates = list(scored_blocks(ranges,source_size,target_size,adaptive,check))
    if not adaptive:
        return [(start, source) for start,source,_ in candidates]
    positions = [start for start,_,_ in candidates]
    best = [0]
    linked = []
    for i,(start,_,exact) in enumerate(candidates):
        prior = bisect_right(positions, start-BLOCK, hi=i)
        take = best[prior] + exact - 512
        linked.append(prior if take > best[-1] else None)
        best.append(max(take,best[-1]))
    chosen = []
    i = len(candidates)-1
    while i >= 0:
        prior = linked[i]
        if prior is None:
            i -= 1
        else:
            start, source, _ = candidates[i]
            chosen.append((start, source))
            i = prior-1
    return chosen[::-1]


def residual_blocks(stock, target, check):
    ranges = physical_ranges(stock,target,check)
    return tuple(block_offsets(ranges,stock.stat().st_size,target.stat().st_size,True,check))
