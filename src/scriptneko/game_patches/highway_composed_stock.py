# SPDX-License-Identifier: GPL-3.0-only
"""Default-runtime stock transport for the exact Highway composed English recipe."""

from hashlib import sha256
from io import BytesIO
from struct import unpack_from

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.adapters.highway_boot_guard import CATALOG,MAX_MEDIA,MEDIA_PREFIX,verify
from scriptneko.game_patches.caffeine_shell_delta import checksum
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require


PROFILE=('profile_highway_blossoms_graphics:steam-windows-exact-en-speakers-boot-and-launcher','1.15.0')
LOSSLESS_PROFILE=('profile_highway_blossoms_graphics:steam-windows-exact-en-lossless-jpeg-and-verified-launcher', '1.16.0')
FIELD='highway_v2_authenticated_boot_ranges'
SHELL='HighwayBlossoms.exe'
SHELL_SIZE=180224
SHELL_SHA='4fa5c6246e6104aab3e9765832ff508d5974071b21e8bd4d8dffb6fc7912f5a2'
SHELL_MASK='1b01ec65accdde69107901ccb40de89613f96f4f96033339d440f83377ba92b3'
SHELL_CHECKSUM=208
SHELL_SLOTS=((15664,89182),(104846,69672),(174518,4392),(178910,1128))
MOVIES={MEDIA_PREFIX+name:fact for name,fact in CATALOG.items()}
STOCK={
    'game/archive.rpa':(498260792,'32bf73962db399f27c92fa75d85b8832b9da4313e76a58f09773558cc226add5'),
    'game/script.rpa':(20711325,'afdaa517fcf0bba0c6ccf0bcfe3044bdf6141ac05c64c85532cf3b8897a9e12e'),
    'game/script_version.txt':(9,'68c38284226473c95a32cbaad477ee7a8d5376b2615f1a0dc31177061ff967f7'),
    'game/tl.rpa':(247643518,'14bec03b9f334b1358aef1f4911c057e3bb407ae4aa9427b5fe1c3f5f92c77b1'),
    'game/AppIcon.png':(73143,'3d11df7e2ffc32268bfc181ecd9a5c6a62898c96351e8b27400640585ceeb52e'),
    SHELL:(SHELL_SIZE,SHELL_SHA),
    **{name:(fact.stock_bytes,fact.digest) for name,fact in MOVIES.items()},
}


def selected(profile):
    return (canonical_profile_id(profile.get('profile_id')),profile.get('version')) in (PROFILE,LOSSLESS_PROFILE)


def validate_plan(profile, plan, outputs, extras):
    marks={key for key,row in outputs.items() if FIELD in row}
    if not selected(profile):
        require(not marks,'invalid_outputs')
        return
    require(tuple(profile.get('source_locales',()))==('en',) and not extras,'invalid_outputs')
    names={row['name'] for row in plan['files']}
    require(len(names)==len(STOCK)==len(plan['files']) and names==STOCK.keys(),'invalid_outputs')
    require(set(outputs)==names and marks<=MOVIES.keys(),'invalid_outputs')
    for row in plan['files']:
        name=row['name']
        size,digest=STOCK[name]
        result=outputs[name]
        require(row['path']==name and bool(result.get('name')) and result['name']==name,'invalid_outputs')
        require((row['size'],row['sha256'])==(size,digest),'source_changed')
        if name in MOVIES:
            changed=(result['size'],result['sha256'])!=(size,digest)
            require(changed==(name in marks) and 'stock_exact_extents' not in result,'invalid_outputs')
            if changed:
                ranges=result[FIELD]
                require(size<=result['size']<=MAX_MEDIA and type(ranges) is tuple and bool(ranges),'invalid_outputs')
    require(outputs[SHELL]['size']==SHELL_SIZE,'invalid_outputs')


def applies(profile,item):
    if (canonical_profile_id(profile.get('profile_id')),profile.get('version')) == LOSSLESS_PROFILE and item['name']==item['path']=='game/archive.rpa':
        return True
    return selected(profile) and item['name']==item['path'] and (item['name']==SHELL or item['name'] in MOVIES)


def shell_extents(original,edited):
    masked=bytearray(edited)
    for at,length in ((SHELL_CHECKSUM,4),*SHELL_SLOTS):
        masked[at:at+length]=bytes(length)
    require(sha256(masked).hexdigest()==SHELL_MASK and
            unpack_from('<I',edited,SHELL_CHECKSUM)[0]==checksum(edited,SHELL_CHECKSUM),'output_changed')
    copies=[]
    cursor=0
    for at,length in ((SHELL_CHECKSUM,4),*SHELL_SLOTS,(SHELL_SIZE,0)):
        if at>cursor:
            require(original[cursor:at]==edited[cursor:at],'output_changed')
            copies.append((cursor,cursor,at-cursor))
        cursor=at+length
    return copies


def write(item,original,target,destination,verified_ranges,checkpoint,progress):
    if item['name']=='game/archive.rpa':
        require(verified_ranges is None, 'invalid_outputs')
        from . import highway_lossless_archive
        return highway_lossless_archive.write(item,original,target,destination,checkpoint,progress)
    name=item['name']
    size,digest=STOCK[name]
    wanted=item['output']['size']
    require(item['name']==item['path'] and item['original']=={'size':size,'sha256':digest},'source_changed')
    require(wanted==size if name==SHELL else size<=wanted<=MAX_MEDIA,'invalid_outputs')
    checkpoint()
    old,new=original.read(size+1),target.read(wanted+1)
    require(len(old)==size and sha256(old).hexdigest()==digest,'source_changed')
    require(len(new)==wanted and sha256(new).hexdigest()==item['output']['sha256'],'output_changed')
    if name==SHELL:
        require(verified_ranges is None,'invalid_outputs')
        copies=shell_extents(old,new)
    else:
        try:
            copies,_,_=verify(old,new,MOVIES[name],checkpoint)
        except (ValueError,TypeError,OverflowError) as fault:
            raise PatchError('output_changed') from fault
        require(copies==verified_ranges,'output_changed')
    result=encode(BytesIO(old),BytesIO(new),destination,size,wanted,copies,checkpoint)
    require(result['literal_bytes']==0 and (result['original_sha256'],result['output_sha256'])==
            (digest,item['output']['sha256']),'output_changed')
    progress(wanted)
    return result
