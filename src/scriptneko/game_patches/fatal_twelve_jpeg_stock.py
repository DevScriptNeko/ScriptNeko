# SPDX-License-Identifier: GPL-3.0-only
"""Build a source-relative patch for the exact Fatal Twelve stock RPA artwork archive."""

import re

from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_fatal_twelve_english:steam-windows-six-movies-lossless-jpeg', '1.4.0')
ARCHIVE = 'game/images.rpa'
PROFILE_UI = ('profile_fatal_twelve_english:steam-windows-en-native-gallery-title-and-media', '1.5.0')
ARCHIVE_SHA256 = '7d156f5f932b25812791438965f005902c2bcd3b760374af11ebf59831e9a9aa'
UI_CARRIERS = {ARCHIVE: ARCHIVE_SHA256, "game/system.rpa": '7b9e8d8164105dc597d6fd7b4c2d9ea0edcaf6b2f5f89e8f8ce36e033f04c7c7', "game/tl.rpa": '124e950280bbeb38fb38922c9af7b75b53ee0df23d327f9f13d32fd1f91aad16'}
HEADER = re.compile(rb'RPA-3\.0 ([0-9a-f]{16}) ([0-9a-f]{8})\n')


def matches(profile, item):
    identity = profile.get('profile_id'), profile.get('version')
    return (identity == PROFILE and item['name'] == ARCHIVE
            or identity == PROFILE_UI and item['name'] in UI_CARRIERS)


def write(item, original, target, patch, checkpoint, progress):
    stock, edited = item['original'], item['output']
    pin = UI_CARRIERS.get(item['name'])
    if pin is None or item['path'] != item['name'] or stock['sha256'] != pin or stock['size'] < 2*BLOCK:
        raise PatchError('invalid_outputs')
    before = HEADER.fullmatch(exact(original,0,34))
    after = HEADER.fullmatch(exact(target,0,34))
    if (before is None or after is None or before[2] != after[2]
            or not 34 <= int(before[1],16) < stock['size'] <= int(after[1],16) < edited['size']):
        raise PatchError('output_changed')
    result = encode(original,target,patch,stock['size'],edited['size'],((34,34,stock['size']-34),),
                    checkpoint or (lambda:None))
    if result['original_sha256'] != pin:
        raise PatchError('source_changed')
    if result['output_sha256'] != edited['sha256'] or result['literal_bytes']:
        raise PatchError('output_changed')
    progress(edited['size'])
    return result
