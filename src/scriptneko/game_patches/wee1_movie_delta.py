# SPDX-License-Identifier: GPL-3.0-only
"""Encode the independently checked prepared WEE1 movie as only stock C/X."""
from scriptneko.adapters.wee1_mp4_contract import PREFIX, PROFILE, SLOTS, projection
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import GameAssetError


def applies(profile,item):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE or not item['name'].startswith(PREFIX):
        return False
    require(item['name']==item['path'] and item['name'] in SLOTS,'invalid_outputs')
    return True


def write(item, original, target, output, checkpoint):
    slot=SLOTS[item['name']]
    require(item['original']=={'size':slot.size,'sha256':slot.pin},'source_changed')
    require(item['output']['size']==slot.size,'invalid_outputs')
    original.seek(0)
    target.seek(0)
    try:
        proof=projection(memoryview(original.read(slot.size+1)),memoryview(target.read(slot.size+1)),
                         slot,checkpoint,normalized=True)
    except GameAssetError as error:
        if error.code in ('shutdown','cancelled','source_changed'):
            raise
        raise PatchError('invalid_outputs') from error
    result=encode(original,target,output,slot.size,slot.size,proof.copies,checkpoint)
    require(result['original_sha256']==slot.pin and result['output_sha256']==item['output']['sha256']
            and result['literal_bytes']==0,'invalid_outputs')
    return result
