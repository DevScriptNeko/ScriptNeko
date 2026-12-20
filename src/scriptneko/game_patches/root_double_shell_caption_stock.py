# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative Windows caption and icon transport for Root Double 1035581."""
from io import BytesIO
from hashlib import sha256
from struct import pack_into

from .delta_fixed_ranges import encode
from .delta_shifted_xor import exact
from .reader import PatchError, require


PROFILE = ('profile_root_double_shell:windows-steam-438130-rwxe-icons-and-window-title', '1.1.0')
NAME, SIZE = 'rwxe.exe', 1896448
PIN = 'f411fc0ae1e536b7388cd995f9a51cfb65a49ea0fb695a7affe5f0b1cb35dd34'


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, extras):
    if profile.get('profile_id') != PROFILE[0]:
        return
    require(matches(profile) and not extras and tuple(profile['source_locales']) == ('en', 'ja'), 'invalid_outputs')
    files = plan['files']
    require(len(files) == 1 and files[0]['name'] == files[0]['path'] == NAME, 'invalid_outputs')
    require((files[0]['size'], files[0]['sha256']) == (SIZE, PIN), 'source_changed')


def verified_ranges(original, target):
    from plugins.vn_yeti_regista_window_caption import window_caption as caption
    from scriptneko.sdk import FormatError, GameAssetError

    try:
        state = caption.PEPictureArchive().parse(original)
        values = caption.reopen(target)
        preimage = bytearray(target)
        preimage[caption.TABLE:caption.TABLE + caption.LIMIT] = original[caption.TABLE:caption.TABLE + caption.LIMIT]
        pack_into('<I', preimage, caption.TABLE_SIZE_FIELD, caption.LIMIT)
        pack_into('<I', preimage, state.checksum_field, caption.checksum(preimage, state.checksum_field))
        revised, ranges = caption.fill(original, bytes(preimage), values[caption.WINDOW_TITLE])
    except (FormatError, GameAssetError) as error:
        raise PatchError('output_changed') from error
    require(revised == target, 'output_changed')
    return ranges


def write(profile, item, original, target, destination, checkpoint=None):
    require(matches(profile) and item['name'] == item['path'] == NAME and item['output']['size'] == SIZE,
            'invalid_outputs')
    require(item['original'] == {'size': SIZE, 'sha256': PIN}, 'source_changed')
    old, new = exact(original, 0, SIZE), exact(target, 0, SIZE)
    require(sha256(old).hexdigest() == PIN, 'source_changed')
    ranges = verified_ranges(old, new)
    stats = encode(BytesIO(old), BytesIO(new), destination, SIZE, ranges, checkpoint or (lambda: None))
    require(stats['output_sha256'] == item['output']['sha256'] and stats['literal_bytes'] == 0, 'output_changed')
    return stats
