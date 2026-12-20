# SPDX-License-Identifier: GPL-3.0-only
"""Encode only palette-index changes to the exact Narcissu shell icon."""

from hashlib import sha256
from struct import unpack_from

from plugins.vn_nknoevl_extra.lucy_pe_resources import checksum
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.reader import require


PROFILE = ('profile_narcissu_voices_en:windows-steam-static-indexed-shell-icon','1.4.0')
FILENAME = 'narci2.exe'
SIZE = 8717203
SHA256 = 'eaa81b8338bda74678c45141e8634ed17299e168f7c1c2825669fb3ce9b6df62'
PE_CHECKSUM = 216
ICON_OFFSET = 3704040
PIXEL_START = ICON_OFFSET + 40 + 256*4
PIXEL_END = PIXEL_START + 32*32
UNCHANGED = ((0,0,PE_CHECKSUM),(PE_CHECKSUM+4,PE_CHECKSUM+4,PIXEL_START-PE_CHECKSUM-4),
             (PIXEL_END,PIXEL_END,SIZE-PIXEL_END))


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    require(not extras and tuple(profile['source_locales'])==('en','ja'),'invalid_outputs')
    entries = plan['files']
    require(len(entries)==1 and entries[0]['name']==entries[0]['path']==FILENAME,'invalid_outputs')
    require((entries[0]['size'],entries[0]['sha256'])==(SIZE,SHA256),'source_changed')


def write(profile,item,original,target,destination,checkpoint=None):
    check = checkpoint or (lambda:None)
    require(matches(profile) and item['name']==item['path']==FILENAME,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':SHA256},'source_changed')
    require(item['output']['size']==SIZE,'invalid_outputs')
    check()
    initial = exact(original,0,SIZE)
    require(sha256(initial).hexdigest()==SHA256,'source_changed')
    edited = exact(target,0,SIZE)
    require(all(initial[first:first+count]==edited[first:first+count] for first,_,count in UNCHANGED)
            and initial[PIXEL_START:PIXEL_END]!=edited[PIXEL_START:PIXEL_END]
            and checksum(edited,PE_CHECKSUM)==unpack_from('<I',edited,PE_CHECKSUM)[0],'output_changed')
    proof = encode(original,target,destination,SIZE,SIZE,UNCHANGED,check)
    require(proof['original_sha256']==SHA256 and proof['output_sha256']==item['output']['sha256']
            and proof['literal_bytes']==0,'output_changed')
    return proof
