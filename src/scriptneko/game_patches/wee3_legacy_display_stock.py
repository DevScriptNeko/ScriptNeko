# SPDX-License-Identifier: GPL-3.0-only
"""Authenticate the exact complete WEE3 output before building a stock-only patch."""

from contextlib import ExitStack
from tempfile import SpooledTemporaryFile

from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError

from .wee3_legacy_menu_stock import read_member, validate_image


PROFILE=('profile_wee3_original_display:windows-steam-527190-original-english-and-display-names','1.0.0')
CARRIER='data.xp3'
STOCK='9587c61069ee4eee67791b9a525237e63aa3848da9ea550bd97e21d447bbb8e8'
SIZE=1805628836


class CanonicalMatch:
    """Compare rebuilt bytes without storing a second full-sized XP3."""

    def __init__(self,target,checkpoint):
        self.target=target
        self.checkpoint=checkpoint
        self.length=0
        target.seek(0)

    def tell(self):
        return self.length

    def seek(self,position,origin=0):
        require(not self.length and position==0 and origin in (0,2),'output_changed')
        return 0

    def write(self,body):
        self.checkpoint()
        require(body==self.target.read(len(body)),'output_changed')
        self.length+=len(body)
        return len(body)


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    require(not extras and tuple(profile['source_locales'])==('en',),'invalid_outputs')
    entries=plan['files']
    require(len(entries)==1 and entries[0]['name']==entries[0]['path']==CARRIER,'invalid_outputs')
    require((entries[0]['size'],entries[0]['sha256'])==(SIZE,STOCK),'source_changed')


def write(profile,item,original,target,destination,checkpoint=None):
    from plugins.vn_wee3_original_display.legacy_display_archive import CONFIG, VisibleNamesArchive

    require(matches(profile) and item['name']==item['path']==CARRIER and item['payload']['algorithm']==ALGORITHM,
            'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':STOCK},'source_changed')
    check=checkpoint or (lambda:None)
    archive=VisibleNamesArchive()
    try:
        before,after=(archive.inspect(stream,CONFIG) for stream in (original,target))
        require([entry.name for entry in before.members]==[entry.name for entry in after.members],'output_changed')
        allowed={int(member.key.removeprefix('member-')):member for member in before.members}
        with ExitStack() as stack:
            changes={}
            for position,(old,new) in enumerate(zip(before.state.records,after.state.records,strict=True)):
                if old==new:
                    continue
                check()
                require(position in allowed,'output_changed')
                member=allowed[position]
                data=read_member(archive,target,after,member.key,CONFIG)
                if member.name.casefold().endswith('.png'):
                    validate_image(read_member(archive,original,before,member.key,CONFIG),data,member.name)
                stream=stack.enter_context(SpooledTemporaryFile(max_size=8192,mode='w+b'))
                stream.write(data)
                stream.seek(0)
                changes[member.key]=stream
            require(bool(changes),'output_changed')
            canonical=CanonicalMatch(target,check)
            archive.rebuild(original,before,changes,canonical,CONFIG)
            require(canonical.length==item['output']['size'] and not target.read(1),'output_changed')
        result=encode(original,target,destination,SIZE,item['output']['size'],[(0,0,11),(19,19,SIZE-19)],check)
    except (FormatError,GameAssetError) as error:
        raise PatchError('output_changed') from error
    require(result['original_sha256']==STOCK,'source_changed')
    require(result['output_sha256']==item['output']['sha256'] and not result['literal_bytes'],'output_changed')
    return result
