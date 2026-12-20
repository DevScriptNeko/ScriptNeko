# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only installer transport for the exact Da Capo III R Windows setup profile."""

from hashlib import sha256

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError


PROFILE=('profile_dacapo3r_player_setup_exact:windows-542290-player-setup-and-icons','1.0.0')
FILENAME='DC3.exe'
SIZE=18_200_576
SHA256='c6b3cf207789b459247f5ae80df7788a7eca4df49bca334e85241b209058e9d3'


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    require(not extras and profile.get('source_locales')==['en'] and len(plan['files'])==1,'invalid_outputs')
    row=plan['files'][0]
    require(row['name']==row['path']==FILENAME and (row['size'],row['sha256'])==(SIZE,SHA256),'source_changed')


def ranges(original,revised,checkpoint):
    from plugins.vn_dacapo3r_player_setup_exact import plugin

    try:
        plugin.validate_executable(revised)
    except (FormatError,GameAssetError) as error:
        raise PatchError('output_changed') from error
    require(original!=revised,'output_changed')
    point=0
    preserved=[]
    for row in plugin.RESOURCES:
        checkpoint()
        start,stop=row['offset'],row['offset']+row['size']
        require(point<=start<stop<=SIZE and original[point:start]==revised[point:start],'output_changed')
        if point<start:
            preserved.append((point,point,start-point))
        point=stop
    require(original[point:]==revised[point:],'output_changed')
    if point<SIZE:
        preserved.append((point,point,SIZE-point))
    return preserved


def write(profile,item,original,target,destination,checkpoint=None):
    check=checkpoint or (lambda:None)
    require(matches(profile) and item['name']==item['path']==FILENAME and item['output']['size']==SIZE,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':SHA256},'source_changed')
    stock,new=(exact(stream,0,SIZE) for stream in (original,target))
    require(sha256(stock).hexdigest()==SHA256,'source_changed')
    allowed=ranges(stock,new,check)
    result=encode(original,target,destination,SIZE,SIZE,allowed,check)
    require(result['literal_bytes']==0 and result['original_sha256']==SHA256
            and result['output_sha256']==item['output']['sha256'],'output_changed')
    return result
