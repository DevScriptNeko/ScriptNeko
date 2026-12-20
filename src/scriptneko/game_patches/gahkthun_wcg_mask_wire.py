# SPDX-License-Identifier: GPL-3.0-only
"""Experimental canonical WCG plus mask transport for the exact grps.xfl archive."""

from hashlib import sha256

from scriptneko.game_patches.delta import BLOCK, CHUNK
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import GameAssetError

from . import gahkthun_transition_mask_wire as masks

MAX_WCG_BYTES = 5 * 1024**2
MAX_WCG_PIXELS = 1024 * 768
MAX_APPEND = 256 * 1024**2


def wcg_planes(wcg, raw):
    cursor = wcg.HEADER.size
    values = []
    for _ in range(2):
        _, length, count, _ = wcg.PLANE.unpack_from(raw, cursor)
        after = cursor + wcg.PLANE.size + 2 * count + length
        values.append((cursor, after))
        cursor = after
    masks.require(cursor == len(raw))
    return values


def validate_wcg(before, after):
    from plugins.vn_liar_plain import wcg

    masks.require(wcg.HEADER.size <= len(before) <= MAX_WCG_BYTES
                  and wcg.HEADER.size <= len(after) <= MAX_WCG_BYTES and before[:16] == after[:16])
    magic, width, height = wcg.HEADER.unpack_from(before)
    masks.require(0 < width * height <= MAX_WCG_PIXELS)
    try:
        old = wcg.unpack(before)
        new = wcg.unpack(after)
        masks.require(old[:2] == new[:2] and old[3] == new[3] and old[2] != new[2])
        # Reproduce exactly the recipe's established canonical native writer with the source plane hints.
        masks.require(wcg.pack(width, height, new[2], old[3], magic=magic) == after)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    return wcg_planes(wcg, before), wcg_planes(wcg, after)


def matched_chunks(before, after, source, destination):
    matches = []
    size = min(len(before), len(after))
    for offset in range(0, size, BLOCK):
        end = min(size, offset + BLOCK)
        if before[offset:end] == after[offset:end]:
            matches.append((source + offset, destination + offset, end - offset))
    return matches


def compact(matches):
    merged = []
    for source, destination, length in sorted(matches, key=lambda item: item[1]):
        if merged and (merged[-1][0] + merged[-1][2], merged[-1][1] + merged[-1][2]) == (source, destination):
            first, at, count = merged.pop()
            merged.append((first, at, count + length))
        else:
            merged.append((source, destination, length))
    return tuple(merged)


def ranges(original, target, output_size, checkpoint):
    stock_size = masks.STOCK_SIZE
    first, old = masks.directory(original, stock_size)
    second, new = masks.directory(target, output_size)
    masks.require(first == second)
    ranges, additions = [], []
    cursor = 0
    for ordinal, (before, after) in enumerate(zip(old, new, strict=True)):
        if before == after:
            continue
        checkpoint()
        name, source, old_size = before
        new_name, destination, new_size = after
        masks.require(name == new_name and destination >= stock_size and source < stock_size)
        logical = name.split(b'\0', 1)[0]
        masks.require(logical in masks.MASKS or logical.endswith(b'.wcg'))
        masks.require(max(old_size, new_size) <= MAX_WCG_BYTES)
        member_before = exact(original, source, old_size)
        member_after = exact(target, destination, new_size)
        field = masks.HEADER.size + ordinal * masks.ROW.size + 32
        ranges.append((cursor, cursor, field - cursor))
        cursor = field + 8
        if logical in masks.MASKS:
            masks.valid_mask_rebuild(member_before, member_after)
            anchor = matched_chunks(member_before, member_after, source, destination)
        else:
            planes_before, planes_after = validate_wcg(member_before, member_after)
            anchor = [(source, destination, 16)]
            for (a, b), (c, d) in zip(planes_before, planes_after, strict=True):
                anchor.extend(matched_chunks(member_before[a:b], member_after[c:d], source + a, destination + c))
        additions.append((destination, new_size, logical.decode('ascii'), anchor))
    ranges.append((cursor, cursor, stock_size - cursor))
    expected = stock_size
    kinds = set()
    for position, count, name, anchor in sorted(additions):
        masks.require(position == expected)
        expected += count
        ranges.extend(anchor)
        kinds.add(name.rsplit('.', 1)[1])
    masks.require(kinds == {'msk', 'wcg'} and output_size == expected)
    return compact(ranges), [name for _, _, name, _ in sorted(additions)]


def write_mixed(original, target, output, *, output_size, checkpoint=lambda: None):
    size = masks.STOCK_SIZE
    masks.require(original.seek(0, 2) == size, 'source_changed')
    masks.require(target.seek(0, 2) == output_size and size < output_size <= size + MAX_APPEND)
    stock = sha256()
    for start in range(0, size, CHUNK):
        checkpoint()
        stock.update(exact(original, start, min(CHUNK, size - start)))
    masks.require(stock.hexdigest() == masks.STOCK_SHA, 'source_changed')
    copies, appends = ranges(original, target, output_size, checkpoint)
    result = encode(original, target, output, size, output_size, copies, checkpoint)
    masks.require(result['original_sha256'] == masks.STOCK_SHA and result['literal_bytes'] == 0)
    return result | {'mixed_mask_and_wcg_members': appends}



PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-transition-masks-wcg', '1.5.1')


def applies(profile, item, original, target):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    baseline = dict(zip(('profile_id', 'version'), masks.PROFILE))
    return masks.applies(baseline, item, original, target)


def write(original, target, output, *, original_size, output_size, checkpoint=lambda: None):
    masks.require(original_size == masks.STOCK_SIZE, 'source_changed')
    _, old = masks.directory(original, original_size)
    _, new = masks.directory(target, output_size)
    affected = {a[0].split(b'\0', 1)[0] for a, b in zip(old, new, strict=True) if a != b}
    masks.require(bool(affected & masks.MASKS))
    if affected <= masks.MASKS:
        return masks.write(original, target, output, original_size=original_size, output_size=output_size,
                           checkpoint=checkpoint)
    masks.require(all(member in masks.MASKS or member.endswith(b'.wcg') for member in affected))
    return write_mixed(original, target, output, output_size=output_size, checkpoint=checkpoint)
