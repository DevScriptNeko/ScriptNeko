# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-range stock patches for the two exact unsigned WEE3 icon profiles."""

from hashlib import sha256
from struct import unpack_from

from plugins.vn_nknoevl_extra.pe_resources import checksum
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.reader import require


PROFILES=frozenset((f'profile_wee3_title_icons:windows-steam-527190-{edition}-shell-icons','1.0.0')
                   for edition in ('original','hd'))


def identity(profile):
    return profile.get('profile_id'),profile.get('version')


def matches(profile):
    return identity(profile) in PROFILES


def match(profile):
    if not matches(profile):
        return None
    from plugins.vn_wee3_title_icons.layout import BY_PROFILE

    return BY_PROFILE[identity(profile)]


def validate_plan(profile,plan,extras):
    edition=match(profile)
    if edition is None:
        return
    files=plan['files']
    require(not extras and tuple(profile['source_locales'])==('en',),'invalid_outputs')
    require(len(files)==1 and files[0]['name']==files[0]['path']==edition.carrier,'invalid_outputs')
    require((files[0]['size'],files[0]['sha256'])==(edition.size,edition.stock),'source_changed')


def write(profile,item,original,target,destination,checkpoint=None):
    from plugins.vn_wee3_title_icons.layout import fixed_layout

    edition=match(profile)
    require(edition and item['name']==item['path']==edition.carrier,'invalid_outputs')
    require(item['original']=={'size':edition.size,'sha256':edition.stock},'source_changed')
    require(item['output']['size']==edition.size,'invalid_outputs')
    before,after=exact(original,0,edition.size),exact(target,0,edition.size)
    require(sha256(before).hexdigest()==edition.stock,'source_changed')
    fixed_layout(before,edition)
    fixed_layout(after,edition)
    require(checksum(after,edition.checksum)==unpack_from('<I',after,edition.checksum)[0],'output_changed')
    original.seek(0)
    target.seek(0)
    result=encode(original,target,destination,edition.size,edition.ranges(),checkpoint or (lambda:None))
    require(result['original_sha256']==edition.stock and result['output_sha256']==item['output']['sha256']
            and not result['literal_bytes'],'output_changed')
    return result
