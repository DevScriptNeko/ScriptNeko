# SPDX-License-Identifier: GPL-3.0-only
"""Pack Future Radio's exact movie samples without adding stock file literals."""

import json
from pathlib import Path

from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_future_radio_plain_graphics:steam-windows-exact-plain-textures-and-openings','1.1.0')
BASE = 'The Future Radio and the Artificial Pigeons_Data/StreamingAssets/video'
PATHS = {f'{BASE}/{locale}/opning.mp4':locale for locale in ('cn','tc')}
STOCK = Path(__file__).resolve().parents[1] / 'adapters/future_radio_opening_catalog.json'


def applies(profile,name,path):
    if (profile.get('profile_id'),profile.get('version')) != PROFILE or name not in PATHS:
        return False
    if name!=path:
        raise PatchError('invalid_outputs')
    return True


def write(original,target,output,*,name,original_size,output_size,checkpoint):
    row = json.loads(STOCK.read_bytes())['movies'][PATHS[name]]
    if row['size']!=original_size or original_size!=output_size:
        raise PatchError('invalid_outputs')
    proof = encode(original,target,output,original_size,row['ranges'],checkpoint)
    if proof['original_sha256']!=row['stock_sha256']:
        raise PatchError('source_changed')
    return proof
