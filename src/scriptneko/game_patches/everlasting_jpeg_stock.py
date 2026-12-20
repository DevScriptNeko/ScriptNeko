# SPDX-License-Identifier: GPL-3.0-only
"""Deliver the three pinned English art carriers relative to exact local stock."""

import re

from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_everlasting_summer_en:steam-windows-en-lossless-images-and-source-roles', '0.9.0')
ARCHIVE = 'game/archive.rpa'
HEADER = re.compile(rb'RPA-3\.0 ([0-9a-f]{16}) ([0-9a-f]{8})\n')
PNG_HEADER = b'\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR'
STOCK = {
    ARCHIVE: 'f4c7d2d8db2364e210a1b81394a9ca1a17948be6619e0a3ce999edb429a08211',
    'game/presplash_background.jpg': '6ef36ef1791371b21b2754bc4ec35b4ef4af05ea27b8ab7e2818c8b41e59019e',
    'game/presplash_foreground.jpg': '5234e6daa6279b105c8780a94df1c1afc4906b4a849c9f43882c9a289424d413',
}


def matches(profile, item):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE and item['name'] in STOCK


def write(item, original, target, output, checkpoint, progress):
    name = item['name']
    original_size, target_size = item['original']['size'], item['output']['size']
    pin = STOCK.get(name)
    if (item['path'] != name or item['original']['sha256'] != pin
            or original_size < 2 * BLOCK or target_size < BLOCK):
        raise PatchError('invalid_outputs')
    if name == ARCHIVE:
        before = HEADER.fullmatch(exact(original, 0, 34))
        after = HEADER.fullmatch(exact(target, 0, 34))
        if (before is None or after is None or before[2] != after[2]
                or not 34 <= int(before[1], 16) < original_size <= int(after[1], 16) < target_size):
            raise PatchError('output_changed')
        # The native RPA writer appends edits after the complete stock archive.
        # All existing native members and the original index are supplied by the receiver.
        ranges = ((34, 34, original_size - 34),)
    else:
        if exact(target, 0, len(PNG_HEADER)) != PNG_HEADER:
            raise PatchError('output_changed')
        header = exact(original, 0, 4096)
        if not header.startswith(b'\xff\xd8') or 0 not in header:
            raise PatchError('source_changed')
        # The matching zero byte anchors a residual even when the image encoding changes.
        ranges = ((header.index(0), 8, 1),)
    result = encode(original, target, output, original_size, target_size, ranges, checkpoint or (lambda: None))
    if result['original_sha256'] != pin:
        raise PatchError('source_changed')
    if result['output_sha256'] != item['output']['sha256'] or result['literal_bytes']:
        raise PatchError('output_changed')
    progress(target_size)
    return result
