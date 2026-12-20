# SPDX-License-Identifier: GPL-3.0-only
"""Write standard installer C/X deltas for prepared Raging Loop carrier groups."""

from scriptneko.adapters.game_patch_raging_loop_avc import PROFILE, VERSION, catalogue, identity

from . import delta_shifted_xor
from .errors import PatchError


def slot(profile,name,path):
    if name!=path or identity(profile) not in {(PROFILE.format('en'),VERSION),(PROFILE.format('ja'),VERSION)}:
        return None
    return next((item for item in catalogue().values()
                 if item['destination']==path and identity(profile)==(PROFILE.format(item['locale']),VERSION)),None)


def write(original,target,output,rule,*,before,after,spans,checkpoint):
    if not spans or (before['size'],before['sha256'])!=(rule['size'],rule['sha256']):
        raise PatchError('invalid_outputs')
    result=delta_shifted_xor.encode(original,target,output,before['size'],after['size'],spans,checkpoint or (lambda:None))
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes'])!=(before['sha256'],after['sha256'],0):
        raise PatchError('output_changed')
    return result

