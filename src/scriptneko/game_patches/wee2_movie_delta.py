# SPDX-License-Identifier: GPL-3.0-only
"""Encode guarded WEE2 HD MP4s with only stock reads and XOR residuals."""
from scriptneko.adapters.wee2_mp4_contract import ENDING, ED_MAX, PREFIX, PROFILE, SLOTS, accepts_size, projection
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import GameAssetError


def applies(profile,item):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE or not item['name'].casefold().startswith(PREFIX.casefold()):
        return False
    require(item['name']==item['path'] and item['name'] in SLOTS,'invalid_outputs')
    return True


def write(item, original, target, output, checkpoint):
    name = item['name']
    slot = SLOTS[name]
    require(item['original']=={'size':slot.size,'sha256':slot.pin},'source_changed')
    require(accepts_size(name,item['output']['size']),'invalid_outputs')
    original.seek(0)
    target.seek(0)
    try:
        verified = projection(name,memoryview(original.read(slot.size+1)),
                             memoryview(target.read((ED_MAX if name==ENDING else slot.size)+1)),
                             checkpoint,normalized=True)
    except GameAssetError as error:
        if error.code in ('shutdown','cancelled','source_changed'):
            raise
        raise PatchError('invalid_outputs') from error
    result = encode(original,target,output,slot.size,item['output']['size'],verified.copies,checkpoint)
    require(result['original_sha256']==slot.pin and result['output_sha256']==item['output']['sha256']
            and result['literal_bytes']==0 and result['stock_copy_bytes']>0 and result['stock_xor_bytes']>0,
            'invalid_outputs')
    return result
