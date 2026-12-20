# SPDX-License-Identifier: GPL-3.0-only
"""Compact block deltas for six qualified Windows WEE3 HD 1.8 export carriers."""

from . import delta
from .delta_shifted_xor import encode, exact
from .errors import PatchError


PROFILE = ('profile_wee3_hd_graphics:windows-527190-hd-backlog-startup-banner-v9', '1.8.0')
ROOT = 'WEE3 HD/WEE3_Data/'
STREAMING = ROOT + 'StreamingAssets/'
STOCK = {
    ROOT + 'Managed/Assembly-CSharp.dll': '152b69c04bc97ca538ac8db5618eae4984bf43f658dce7bff800acd1bd0b73d3',
    ROOT + 'resources.assets': '1e461066d18ea07fe621335a15f40810219382c4314f58f3994ac4411c4457b0',
    ROOT + 'ScreenSelector.png': 'cfcf2e3cf39b954c89fb13c3ab05434ec0c24324cac7b031dcbc20891d8aaf6a',
    STREAMING + 'others': 'b31d11adaf314d8e5a5b44f71df3b52483044078482da17ed010122d947e3edc',
    STREAMING + 'videos': '23192b24186c227a3fd667b1551b59a7b169d2cf9d09376466d09e2711962320',
    STREAMING + 'op.mp4': '1c6b95f588f6088dc486f0542504e1dca1cd1e60ae76986ce65c8438b0c6436b',
}


def matches(profile, item):
    original = item['original']
    return ((profile.get('profile_id'), profile.get('version')) == PROFILE
            and item['name'] == item['path'] and STOCK.get(item['path']) == original['sha256']
            and original['size'] >= 2 * delta.BLOCK and item['output']['size'] >= delta.BLOCK)


def equal_ranges(stock, edited, stock_size, output_size, checkpoint):
    end = min(stock_size, output_size)
    for offset in range(0, end, delta.BLOCK):
        checkpoint()
        width = min(delta.BLOCK, end - offset)
        if exact(stock, offset, width) == exact(edited, offset, width):
            yield offset, offset, width


def packed_ranges(carrier, stock, edited, checkpoint):
    before, after = carrier.inspect(stock).state, carrier.inspect(edited).state
    if before.nodes != after.nodes or len(before.blocks) != len(after.blocks):
        raise PatchError('invalid_outputs')
    for old, new in zip(before.blocks, after.blocks, strict=True):
        checkpoint()
        if (old.virtual, old.expanded) != (new.virtual, new.expanded):
            raise PatchError('invalid_outputs')
        if ((old.stored, old.flags) == (new.stored, new.flags)
                and exact(stock, old.physical, old.stored) == exact(edited, new.physical, new.stored)):
            yield old.physical, new.physical, old.stored


def merge_adjacent(ranges):
    merged = []
    for source, target, width in ranges:
        if merged:
            previous_source, previous_target, previous_width = merged[-1]
            if previous_source + previous_width == source and previous_target + previous_width == target:
                merged[-1] = previous_source, previous_target, previous_width + width
                continue
        merged.append((source, target, width))
    return tuple(merged)


def write(item, stock, edited, output, checkpoint=None, progress=None):
    if checkpoint is None:
        def checkpoint():
            pass
    checkpoint()
    original_size, output_size = item['original']['size'], item['output']['size']
    match item['path']:
        case path if path == STREAMING + 'videos':
            from plugins.vn_unity_container.wee3_hd_movie_baseline import Carrier
            candidates = packed_ranges(Carrier(), stock, edited, checkpoint)
        case path if path == STREAMING + 'others':
            from plugins.vn_unity_container.wee3_hd_bundle_storage import Storage
            candidates = packed_ranges(Storage('others'), stock, edited, checkpoint)
        case _:
            candidates = equal_ranges(stock, edited, original_size, output_size, checkpoint)

    ranges = merge_adjacent(candidates)
    if not ranges:
        before, after = exact(stock, 0, delta.BLOCK), exact(edited, 0, delta.BLOCK)
        common = next((i for i, pair in enumerate(zip(before, after, strict=True))
                       if pair[0] != pair[1]), delta.BLOCK)
        if not common:
            stock.seek(0)
            edited.seek(0)
            return delta.encode(stock, edited, output, original_size=original_size, output_size=output_size,
                                checkpoint=checkpoint, progress=progress)
        ranges = ((0, 0, common),)

    result = encode(stock, edited, output, original_size, output_size, ranges, checkpoint)
    if progress:
        progress(output_size)
    return result
