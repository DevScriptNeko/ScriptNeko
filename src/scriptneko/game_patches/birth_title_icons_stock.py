# SPDX-License-Identifier: GPL-3.0-only
"""Use only local executable bytes to restore the exact Birth title-icon layout."""
from hashlib import sha256
from struct import unpack_from

from plugins.vn_birth_title_icons import layout
from plugins.vn_nknoevl_extra.pe_resources import checksum
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.reader import require


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == layout.PROFILE


def validate_plan(profile, plan, extras):
    if not matches(profile):
        return
    require(not extras and tuple(profile['source_locales']) == ('en',), 'invalid_outputs')
    files = plan['files']
    require(len(files) == 1 and files[0]['name'] == files[0]['path'] == layout.CARRIER, 'invalid_outputs')
    require((files[0]['size'], files[0]['sha256']) == (layout.SIZE, layout.STOCK), 'source_changed')


def write(profile, item, original, target, destination, checkpoint=None):
    require(matches(profile) and item['name'] == item['path'] == layout.CARRIER, 'invalid_outputs')
    require(item['original'] == {'size': layout.SIZE, 'sha256': layout.STOCK}, 'source_changed')
    require(item['output']['size'] == layout.SIZE, 'output_changed')
    base, edited = (exact(stream, 0, layout.SIZE) for stream in (original, target))
    require(sha256(base).hexdigest() == layout.STOCK, 'source_changed')
    archive = layout.BirthTitleIcons()
    archive.parse(base)
    archive.parse(edited)
    require(checksum(edited, layout.CHECKSUM) == unpack_from('<I', edited, layout.CHECKSUM)[0], 'output_changed')
    original.seek(0)
    target.seek(0)
    stats = encode(original, target, destination, layout.SIZE, layout.writable_ranges(), checkpoint or (lambda: None))
    require(stats['original_sha256'] == layout.STOCK and stats['output_sha256'] == item['output']['sha256']
            and stats['literal_bytes'] == 0, 'output_changed')
    return stats
