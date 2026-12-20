# SPDX-License-Identifier: GPL-3.0-only
"""Pack the editable native credit windows with stock copy and XOR records."""

import json
from pathlib import Path

from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_spirit_hunter_ng:windows-1100430-bra-and-stock-credit-slots','1.3.0')
CATALOG = Path(__file__).resolve().parents[1]/'adapters/spirit_hunter_ng_credit_slots.json'


def applies(profile,name,path):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE or name not in ('ed.mp4','ed_JP.mp4'):
        return False
    if name!=path:
        raise PatchError('invalid_outputs')
    return True


def write(original,target,output,*,name,original_size,output_size,checkpoint):
    record=json.loads(CATALOG.read_bytes())['movies'][name]
    if record['size']!=original_size or original_size!=output_size:
        raise PatchError('invalid_outputs')
    ranges=tuple(item for group in record['groups'] for item in group['ranges'])
    proof=encode(original,target,output,original_size,ranges,checkpoint)
    if proof['original_sha256']!=record['stock_sha256']:
        raise PatchError('source_changed')
    return proof
