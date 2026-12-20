# SPDX-License-Identifier: GPL-3.0-only
"""Issue fixed-range stock-relative Tokyo Babel launcher icon deltas."""

from hashlib import sha256
from io import BytesIO

from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import GameAssetError

from . import tokyo_babel_large_icon_shape as shape


PROFILE = ('profile_tokyo_babel_large_icons:windows-steam-443380-48-and-256-shell-icons','1.0.0')
STOCK = {'size':shape.SOURCE_SIZE,'sha256':shape.STOCK}


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    require(not extras and len(plan['files'])==1,'invalid_outputs')
    row, = plan['files']
    require(row['name']==row['path']==shape.CARRIER,'invalid_outputs')
    require({key:row[key] for key in STOCK}==STOCK,'source_changed')


def write(profile,item,original,target,destination,checkpoint=None):
    require(matches(profile) and item['name']==item['path']==shape.CARRIER
            and item['payload']['algorithm']==ALGORITHM and item['output']['size']==shape.SOURCE_SIZE,'invalid_outputs')
    require(item['original']==STOCK,'source_changed')
    original.seek(0)
    stock = original.read(shape.SOURCE_SIZE+1)
    require(len(stock)==shape.SOURCE_SIZE and sha256(stock).hexdigest()==shape.STOCK,'source_changed')
    target.seek(0)
    revised = target.read(shape.SOURCE_SIZE+1)
    require(len(revised)==shape.SOURCE_SIZE and sha256(revised).hexdigest()==item['output']['sha256'],'output_changed')
    try:
        shape.pe_layout(revised)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    result = encode(BytesIO(stock),BytesIO(revised),destination,shape.SOURCE_SIZE,shape.WRITABLE,checkpoint or (lambda:None))
    require(result['original_sha256']==shape.STOCK and result['output_sha256']==item['output']['sha256']
            and result['literal_bytes']==0,'output_changed')
    return result
