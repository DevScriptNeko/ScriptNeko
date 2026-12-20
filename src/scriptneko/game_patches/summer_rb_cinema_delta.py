# SPDX-License-Identifier: GPL-3.0-only
"""Carry a qualified Summer Pockets movie using only verified stock C/X extents."""

from scriptneko.adapters.summer_rb_cinema import catalogue_for, slot_for
from scriptneko.adapters.trails_vp9_media import MAX_DONOR

from .delta_shifted_xor import encode
from .errors import PatchError


def applies(profile, name, destination):
    return name==destination and any(row['destination']==name for row in catalogue_for(profile).values())


def write(original,target,wire,*,name,source,output,copies,checkpoint):
    slot = slot_for(name)
    if (not slot or (source['size'],source['sha256'])!=(slot['stock_bytes'],slot['stock_sha256'])
            or not 0<output['size']<=source['size']+MAX_DONOR or not copies):
        raise PatchError('invalid_outputs')
    result = encode(original,target,wire,source['size'],output['size'],copies,checkpoint)
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes'])!=(source['sha256'],output['sha256'],0):
        raise PatchError('output_changed')
    return result
