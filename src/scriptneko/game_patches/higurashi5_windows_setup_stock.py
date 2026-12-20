# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only installer transport for the exact Ch.5 Windows setup profile."""

from hashlib import sha256

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError


PROFILE=('profile_higurashi5_player_setup_exact:windows-577480-player-setup-and-icons','1.0.0')
FILENAME='HigurashiEp05.exe'
SIZE=18_041_344
SHA256='38a8d159a3e33afc47a84662db2e1b6ecc1f5920d56197e1bc83b40584869775'


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan):
    if not matches(profile):
        return
    require(profile.get('source_locales')==['en'] and len(plan['files'])==1,'invalid_outputs')
    row=plan['files'][0]
    require(row['name']==row['path']==FILENAME and (row['size'],row['sha256'])==(SIZE,SHA256),'source_changed')


def ranges(original,revised,checkpoint):
    from plugins.vn_higurashi5_player_setup_exact import plugin

    try:
        plugin.validate_executable(revised)
    except (FormatError,GameAssetError) as error:
        raise PatchError('output_changed') from error
    require(original!=revised,'output_changed')
    point=0
    preserved=[]
    for row in plugin.RESOURCES:
        checkpoint()
        start,stop=(row['offset']+at for at in row['allowed'])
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
