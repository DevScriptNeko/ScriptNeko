# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for the optional Sekimeiya image archive."""

import re

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_sekimeiya_tips:windows-steam-1432500-en-lossless-jpeg-displays-and-devbook','1.12.0')
PATH = 'game/images.rpa'
SIZE = 771452265
PIN = '90bd6e73751410c7d97620b5ed3299b354fc3c66d70bf9322af5c4e75135e1a6'
HEAD = re.compile(rb'RPA-3\.0 ([0-9a-f]{16}) ([0-9a-f]{8})\n')


def matches(profile, item):
    return (profile.get('profile_id'),profile.get('version')) == PROFILE and item['name'] == PATH


def write(item, original, target, output, checkpoint, progress):
    stock, edited = item['original'], item['output']
    if item['path'] != PATH or (stock['size'],stock['sha256']) != (SIZE,PIN):
        raise PatchError('invalid_outputs')
    before = HEAD.fullmatch(exact(original,0,34))
    after = HEAD.fullmatch(exact(target,0,34))
    if (before is None or after is None or before[2] != after[2]
            or not 34 <= int(before[1],16) < SIZE <= int(after[1],16) < edited['size']):
        raise PatchError('output_changed')
    result = encode(original,target,output,SIZE,edited['size'],((34,34,SIZE-34),),checkpoint or (lambda:None))
    if result['original_sha256'] != PIN:
        raise PatchError('source_changed')
    if result['output_sha256'] != edited['sha256'] or result['literal_bytes']:
        raise PatchError('output_changed')
    progress(edited['size'])
    return result
