# SPDX-License-Identifier: GPL-3.0-only
"""Validate one stock-sized BUSTAFELLOWS MP4 replacement without an external decoder."""

from dataclasses import dataclass
from hashlib import sha256
from struct import unpack_from


MAX_SAMPLES = 50_000
MAX_CHILDREN = 256
MAX_CLIP_BYTES = 32 * 1024**2
TABLE_BOXES = {b'stco', b'co64', b'stsz'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def words(data, start, count, width=4):
    require(0 <= start <= start + count * width <= len(data), 'MP4 integer table is truncated')
    return unpack_from(f'>{count}{"I" if width == 4 else "Q"}', data, start)


def boxes(data, start, end):
    count = 0
    while start < end:
        count += 1
        require(count <= MAX_CHILDREN and start + 8 <= end, 'Too many MP4 boxes or a truncated box header')
        length, kind = unpack_from('>I4s', data, start)
        require(8 <= length <= end - start, 'Unsupported or out-of-bounds MP4 box')
        yield kind, start + 8, start + length
        start += length


def children(data, start, end):
    result = {}
    for name, first, last in boxes(data, start, end):
        require(name not in result, 'Duplicate MP4 child box')
        result[name] = first, last
    return result


def table(data, bounds, stride):
    first, last = bounds
    require(last - first >= 8 and data[first:first + 4] == bytes(4), 'Invalid MP4 integer table version')
    count, = words(data, first + 4, 1)
    require(0 < count <= MAX_SAMPLES and last == first + 8 + count * stride,
            'Invalid MP4 integer table count')
    return first + 8, count


def sample_sizes(data, bounds):
    first, last = bounds
    require(last - first >= 12 and data[first:first + 4] == bytes(4), 'Invalid MP4 sample size table')
    fixed, count = words(data, first + 4, 2)
    require(0 < count <= MAX_SAMPLES and last == first + 12 + (0 if fixed else count * 4),
            'Invalid MP4 sample count')
    values = (fixed,) * count if fixed else words(data, first + 12, count)
    require(all(values), 'Unexpected empty MP4 sample')
    return values


def sample_positions(data, indices, sizes, extent):
    require((b'stco' in indices) != (b'co64' in indices), 'Expected exactly one MP4 chunk offset table')
    offset_box = b'stco' if b'stco' in indices else b'co64'
    width = 4 if offset_box == b'stco' else 8
    first, count = table(data, indices[offset_box], width)
    chunks = words(data, first, count, width)
    first, rules = table(data, indices[b'stsc'], 12)
    mapping = words(data, first, rules * 3)
    groups = list(zip(mapping[::3], mapping[1::3], mapping[2::3], strict=True))
    require(groups[0][0] == 1 and all(1 <= start <= count and 0 < total <= len(sizes) and desc == 1
            for start, total, desc in groups), 'Unexpected MP4 sample-to-chunk group')
    require(all(a[0] < b[0] for a, b in zip(groups, groups[1:])), 'Unsorted MP4 chunk groups')
    cursor = 0
    positions = []
    for (start, total, _), (stop, _, _) in zip(groups, groups[1:] + [(count + 1, 0, 0)], strict=True):
        for offset in chunks[start - 1:stop - 1]:
            require(cursor + total <= len(sizes), 'MP4 chunk describes too many samples')
            for size in sizes[cursor:cursor + total]:
                require(extent[0] <= offset <= offset + size <= extent[1], 'MP4 sample escapes mdat')
                positions.append((offset, offset + size))
                offset += size
            cursor += total
    require(cursor == len(sizes), 'MP4 chunks do not describe all samples')
    return positions


@dataclass
class Clip:
    immutable: tuple
    extent: tuple
    positions: list
    keyframes: tuple


def parse(data, *, prepared):
    top = tuple(boxes(data, 0, len(data)))
    tags = [name for name, _, _ in top]
    basic = [b'ftyp', b'free', b'mdat', b'moov']
    require(tags == basic or (prepared and tags == basic + [b'free']), 'Unexpected priority MP4 box layout')
    if len(top) == 5:
        require(not any(data[top[-1][1]:]), 'Unexpected nonzero trailing MP4 padding')
    _, first, last = top[2]
    extent = first, last
    _, first, last = top[3]
    track_order = []
    position_sets = []
    selectors = []
    keyframes = ()
    for kind, lower, upper in boxes(data, first, last):
        if kind != b'trak':
            continue
        media = children(data, *children(data, lower, upper)[b'mdia'])
        handler = bytes(data[media[b'hdlr'][0] + 8:media[b'hdlr'][0] + 12])
        sample_table = children(data, *children(data, *media[b'minf'])[b'stbl'])
        track_order.append(handler)
        sizes = sample_sizes(data, sample_table[b'stsz'])
        position_sets.append(sample_positions(data, sample_table, sizes, extent))
        selectors.extend(bounds for key, bounds in sample_table.items()
                         if key in TABLE_BOXES and (key != b'stsz' or handler == b'vide'))
        if handler == b'vide':
            key_start, key_count = table(data, sample_table[b'stss'], 4)
            keyframes = tuple(value - 1 for value in words(data, key_start, key_count))
            require(keyframes[0] == 0 and keyframes[-1] < len(sizes)
                    and all(a < b for a, b in zip(keyframes, keyframes[1:])), 'Invalid sync sample list')
    require(track_order == [b'vide', b'soun', b'tmcd'] and len(position_sets[2]) == 1 and len(selectors) == 4,
            'Expected one AVC video, AAC audio and timecode track')
    preserved = [data[:extent[0] - 8]]
    cursor = first
    for lower, upper in sorted(selectors):
        preserved.append(data[cursor:lower])
        cursor = upper
    preserved.append(data[cursor:last])
    return Clip(tuple(preserved), extent, position_sets, keyframes)


def avc_nal_kinds(data):
    cursor, found = 0, set()
    while cursor < len(data):
        length, = words(data, cursor, 1)
        cursor += 4
        require(0 < length <= len(data) - cursor, 'AVC unit escapes its sample')
        found.add(data[cursor] & 31)
        cursor += length
    return found


def ordered_positions(clip):
    return sorted((start, stop, track, index) for track, samples in enumerate(clip.positions)
                  for index, (start, stop) in enumerate(samples))


def validate(stock, prepared, window, checkpoint=lambda: None, *, copy_spans=None):
    require(len(stock) == len(prepared), 'Priority MP4 must retain its native extent')
    stock, prepared = memoryview(stock), memoryview(prepared)
    try:
        before, after = parse(stock, prepared=False), parse(prepared, prepared=True)
    except KeyError as error:
        raise ValueError('A required MP4 metadata box is absent') from error
    require(before.immutable == after.immutable and before.keyframes == after.keyframes,
            'MP4 header, stream descriptions or timing metadata changed')
    start, stop = window
    require(start in before.keyframes and (stop in before.keyframes or stop == len(before.positions[0])),
            'The qualified AVC window escapes its closed GOP')
    keys = before.keyframes + (len(before.positions[0]),)
    require(keys[keys.index(start) + 1] == stop, 'The replacement spans more than one AVC GOP')
    previous, revised = before.extent[0], after.extent[0]
    changes = 0
    copies = [(0, 0, previous - 8)]
    for old, new in zip(ordered_positions(before), ordered_positions(after), strict=True):
        checkpoint()
        lower, upper, track, index = old
        new_lower, new_upper, new_track, new_index = new
        require((track, index) == (new_track, new_index) and previous <= lower and revised <= new_lower,
                'The prepared MP4 reordered samples or introduced overlaps')
        require(stock[previous:lower] == prepared[revised:new_lower], 'Non-sample mdat bytes changed')
        if previous < lower:
            copies.append((previous, revised, lower - previous))
        old_sample, new_sample = stock[lower:upper], prepared[new_lower:new_upper]
        if track == 0 and start <= index < stop:
            old_kinds, new_kinds = avc_nal_kinds(old_sample), avc_nal_kinds(new_sample)
            expected = 5 if index == start else 1
            require(new_kinds - {6} == {expected} and expected in old_kinds,
                    'Prepared AVC sample changed its decoder contract or GOP boundary')
            changes += old_sample != new_sample
        else:
            require(old_sample == new_sample, 'A protected media sample changed outside the qualified AVC window')
            copies.append((lower, new_lower, upper - lower))
        previous, revised = upper, new_upper
    require(stock[previous:before.extent[1]] == prepared[revised:after.extent[1]], 'Trailing mdat bytes changed')
    if previous < before.extent[1]:
        copies.append((previous, revised, before.extent[1] - previous))
    require(changes > 0, 'The prepared AVC window contains no changes')
    if copy_spans is not None:
        copy_spans.extend(copies)
    return changes


def validate_sidecar(original, prepared, clips, baseline, checkpoint=lambda: None):
    """Return source ranges authorized for reuse in a same-size exact stock patch."""
    original.seek(0)
    prepared.seek(0)
    stock_digest = sha256()
    changed = {}
    copies = []
    cursor = 0
    for row in sorted(clips, key=lambda entry: entry['offset']):
        checkpoint()
        offset, size = row['offset'], row['size']
        require(offset == cursor and 0 < size <= MAX_CLIP_BYTES, 'The exact sidecar clip directory is not contiguous')
        before, after = original.read(size), prepared.read(size)
        require(len(before) == len(after) == size, 'A sidecar clip is truncated')
        require(sha256(before).hexdigest() == row['sha256'], 'A sidecar clip no longer matches the stock installation')
        stock_digest.update(before)
        if before == after:
            copies.append((offset, offset, size))
        else:
            precise = []
            changed[row['clip_id']] = validate(before, after, row['window'], checkpoint, copy_spans=precise)
            copies.extend((offset + stock_at, offset + prepared_at, length) for stock_at, prepared_at, length in precise)
        cursor += size
    require(not original.read(1) and not prepared.read(1) and stock_digest.hexdigest() == baseline,
            'A sidecar stream has extra bytes or does not match the expected stock fingerprint')
    require(bool(changed), 'The prepared sidecar has no changes')
    return copies, changed
