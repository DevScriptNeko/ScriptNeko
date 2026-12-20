# SPDX-License-Identifier: GPL-3.0-only
"""Pack the qualified Gahkthun edits against the recipient's original bytes."""

import json
from pathlib import Path

from .delta_fixed_ranges import encode
from .errors import PatchError


PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-shell-mpeg', '1.2.0')
FONT_PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-font-shell-mpeg', '1.3.0')
WAIT_PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-wait-speaker-links', '1.4.0')
MIXED_MASK_PROFILE = ('profile_gahkthun_localization:windows-steam-458380-exact-transition-masks-wcg', '1.5.1')
STOCK = Path(__file__).resolve().parents[1] / 'adapters/gahkthun_stock_media.json'
PATHS = frozenset(('Gahkthun.exe', 'mov/0001.mpg', 'mov/0003.mpg'))


def applies(profile, name, path):
    if (profile.get('profile_id'), profile.get('version')) not in (PROFILE, FONT_PROFILE, WAIT_PROFILE, MIXED_MASK_PROFILE) or name not in PATHS:
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def write(original, target, output, *, name, original_size, output_size, checkpoint):
    catalog = json.loads(STOCK.read_bytes())
    if name == 'Gahkthun.exe':
        row = catalog['launcher']
        # The approved image writer already preserves masks and native alpha.
        # Independently disallow changes to the executable code and all other resources.
        extents = tuple(tuple(span) for span in row['writable_extents'])
    else:
        row = catalog['movies'][name]
        extents = tuple((start, stop - start) for start, stop in row['physical_picture_ranges'])
    if not row['size'] == original_size == output_size:
        raise PatchError('invalid_outputs')
    result = encode(original, target, output, original_size, extents, checkpoint)
    if result['original_sha256'] != row['source_sha256']:
        raise PatchError('source_changed')
    return result
