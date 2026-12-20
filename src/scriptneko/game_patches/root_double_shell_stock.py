# SPDX-License-Identifier: GPL-3.0-only
"""Write an exact stock-relative delta for Root Double's seven Windows icon planes."""

from hashlib import sha256
from struct import unpack_from

from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive,checksum
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.reader import require


PROFILE = ('profile_root_double_shell:windows-steam-438130-rwxe-shell-icons','1.0.0')
NAME,SIZE = 'rwxe.exe',1896448
PIN = 'f411fc0ae1e536b7388cd995f9a51cfb65a49ea0fb695a7affe5f0b1cb35dd34'
ICON_NAMES = {f'ICON/{ident}/1041' for ident in range(1,8)}


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    files = plan['files']
    require(not extras and tuple(profile['source_locales'])==('en','ja'),'invalid_outputs')
    require(len(files)==1 and files[0]['name']==files[0]['path']==NAME,'invalid_outputs')
    require((files[0]['size'],files[0]['sha256'])==(SIZE,PIN),'source_changed')


def write(profile,item,original,target,destination,checkpoint=None):
    require(matches(profile) and item['name']==item['path']==NAME and item['output']['size']==SIZE,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':PIN},'source_changed')
    base,after = exact(original,0,SIZE),exact(target,0,SIZE)
    require(sha256(base).hexdigest()==PIN,'source_changed')
    pe = PEPictureArchive().parse(base)
    require({member[0] for member in pe.members}==ICON_NAMES and
            checksum(after,pe.checksum_field)==unpack_from('<I',after,pe.checksum_field)[0],'output_changed')
    scopes = [(pe.checksum_field,4)]
    for _,start,length,kind in pe.members:
        width, = unpack_from('<i',base,start+4)
        body,stop = start+40,start+40+4*width**2
        require(kind==3 and 16<=width<=256 and stop<=start+length,'output_changed')
        require(base[body+3:stop:4]==after[body+3:stop:4],'output_changed')
        scopes.append((body,stop-body))
    original.seek(0)
    target.seek(0)
    stock = encode(original,target,destination,SIZE,tuple(sorted(scopes)),checkpoint or (lambda:None))
    require(stock['original_sha256']==PIN and stock['output_sha256']==item['output']['sha256']
            and stock['literal_bytes']==0,'output_changed')
    return stock
