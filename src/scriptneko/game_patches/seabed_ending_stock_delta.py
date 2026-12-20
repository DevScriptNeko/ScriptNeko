# SPDX-License-Identifier: GPL-3.0-only
"""Expose only the exact SeaBed ending carrier to stock-relative installers."""

from scriptneko.adapters import seabed_ending_mp4 as route
from scriptneko.sdk import GameAssetError

from .delta_shifted_xor import encode
from .errors import PatchError
from .reader import require


def applies(profile,item):
    if (profile.get('profile_id'),profile.get('version'))!=route.PROFILE:
        return False
    if route.ENDING.casefold() not in (item['name'].casefold(),item['path'].casefold()):
        return False
    require(item['name']==item['path']==route.ENDING,'invalid_outputs')
    return True


def write(item, original, target, output, checkpoint):
    require(item['original']=={'size':route.SIZE,'sha256':route.PIN},'source_changed')
    require(0<item['output']['size']<=route.SIZE+route.DONOR_MAX,'invalid_outputs')
    try:
        copies=route.validate(original,target,checkpoint)
    except GameAssetError as error:
        if error.code in ('cancelled','shutdown','source_changed'):
            raise
        raise PatchError('invalid_outputs') from error
    result=encode(original,target,output,route.SIZE,item['output']['size'],copies,checkpoint)
    require(result['original_sha256']==route.PIN and result['output_sha256']==item['output']['sha256']
            and result['literal_bytes']==0 and result['stock_copy_bytes']>0,'output_changed')
    return result
