# SPDX-License-Identifier: GPL-3.0-only
"""Write a stock-relative Windows delta for the exact Chrono MAINICON RGB plane."""

from hashlib import sha256
from struct import unpack_from

from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive,checksum
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.reader import require


PROFILE=('profile_chrono_jotter_shell:windows-steam-1398740-mainicon','1.0.0')
NAME,SIZE='The Chrono Jotter.exe',3656192
PIN='0e327defc013041e85bcd21bd7f4cf5229dd311dc52b7ac1e6364c39619e17c2'
ICON='ICON/1/1041'
HEADER=(40,16,32,1,24,0,0,3780,3780,0,0)
PIXELS,MASK,WIDTH=40,808,16


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    files=plan['files']
    require(not extras and tuple(profile['source_locales'])==('en',),'invalid_outputs')
    require(len(files)==1 and files[0]['name']==files[0]['path']==NAME,'invalid_outputs')
    require((files[0]['size'],files[0]['sha256'])==(SIZE,PIN),'source_changed')


def write(profile,item,original,target,destination,checkpoint=None):
    require(matches(profile) and item['name']==item['path']==NAME and item['output']['size']==SIZE,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':PIN},'source_changed')
    base,after=exact(original,0,SIZE),exact(target,0,SIZE)
    require(sha256(base).hexdigest()==PIN,'source_changed')
    layout=PEPictureArchive().parse(base)
    selected=[(start,length,kind) for name,start,length,kind in layout.members if name==ICON]
    require(len(selected)==1,'source_changed')
    start,length,kind=selected[0]
    require(kind==3 and length==872 and unpack_from('<IiiHHIIiiII',base,start)==HEADER,'source_changed')
    require(checksum(after,layout.checksum_field)==unpack_from('<I',after,layout.checksum_field)[0],'output_changed')
    for row in range(WIDTH):
        for column in range(WIDTH):
            if base[start+MASK+row*4+column//8] & (0x80>>(column%8)):
                offset=start+PIXELS+3*(row*WIDTH+column)
                require(after[offset:offset+3]==base[offset:offset+3],'output_changed')
    ranges=((layout.checksum_field,4),(start+PIXELS,MASK-PIXELS))
    original.seek(0)
    target.seek(0)
    report=encode(original,target,destination,SIZE,ranges,checkpoint or (lambda:None))
    require(report['original_sha256']==PIN and report['output_sha256']==item['output']['sha256']
            and report['literal_bytes']==0,'output_changed')
    return report
