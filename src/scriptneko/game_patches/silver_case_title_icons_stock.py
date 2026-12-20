# SPDX-License-Identifier: GPL-3.0-only
"""Issue stock-relative patches for the two exact Silver Case icon recipes."""

from io import BytesIO
from hashlib import sha256
from struct import unpack_from

from plugins.vn_nknoevl_extra.pe_resources import checksum
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.reader import PatchError, require
from scriptneko.sdk import GameAssetError

BY_PROFILE = {('profile_silver_case_title_icons:windows-steam-476650-shell-icons', '1.0.0'): 476650, ('profile_silver_case_title_icons:windows-steam-697650-shell-icons', '1.0.0'): 697650}


def select(profile):
    app_id = BY_PROFILE.get((profile.get('profile_id'),profile.get('version')))
    if app_id is None:
        return None
    from plugins.vn_silver_case_title_icons.layout import TITLES
    return TITLES[app_id]


def matches(profile):
    return (profile.get('profile_id'),profile.get('version')) in BY_PROFILE


def validate_plan(profile, plan, extras):
    title = select(profile)
    if title is None:
        return
    require(not extras and len(plan['files'])==1,'invalid_outputs')
    row = plan['files'][0]
    require(row['name']==row['path']==title.filename,'invalid_outputs')
    require((row['size'],row['sha256'])==(title.size,title.stock),'source_changed')


def write(profile, item, original, target, destination, checkpoint=None):
    title = select(profile)
    require(title is not None and item['name']==item['path']==title.filename
            and item['payload']['algorithm']==ALGORITHM and item['output']['size']==title.size,'invalid_outputs')
    require(item['original']=={'size':title.size,'sha256':title.stock},'source_changed')
    from plugins.vn_silver_case_title_icons.layout import ExactTitleArchive

    before, after = (ExactTitleArchive.stock_bytes(stream,title) for stream in (original,target))
    require(sha256(before).hexdigest()==title.stock,'source_changed')
    try:
        ExactTitleArchive.fixed_layout(after,title)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    require(unpack_from('<I',after,title.checksum)[0]==checksum(after,title.checksum),'output_changed')
    result = encode(BytesIO(before),BytesIO(after),destination,title.size,title.spans(),checkpoint or (lambda:None))
    require(result['output_sha256']==item['output']['sha256'] and result['literal_bytes']==0,'output_changed')
    return result
