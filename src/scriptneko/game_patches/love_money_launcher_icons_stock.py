# SPDX-License-Identifier: GPL-3.0-only
"""Issue stock-relative patches for the exact Love, Money, Rock’n’Roll icon recipe."""

from io import BytesIO
from hashlib import sha256
from struct import unpack_from

from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.reader import PatchError, require
from scriptneko.sdk import GameAssetError

PROFILE = ('profile_love_money_launcher_icons:windows-steam-615530-launcher-icons', '1.0.0')


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def select(profile):
    if not matches(profile):
        return None
    from plugins.vn_silver_case_title_icons.layout import Title
    return Title(app_id=615530, name='Love, Money, Rock’n’Roll', filename="Love, Money, Rock'n'Roll.exe", size=672256, stock='985615e7d6a5ac0e3cc3e90ff52b8c4afc6c76d245284e2f8a1bd61ca91e7f88', metadata='c47dbc4d31c21a530e603bb46141a45e1dc80a0c4087c72c162c86ed0d9d10bd', checksum=360, text_size=56832, offsets=(105136, 106264, 108704, 112968, 122608, 139544, 177600, 245224, 397328))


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
    from plugins.vn_nknoevl_extra.pe_resources import checksum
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
