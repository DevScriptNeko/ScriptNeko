# SPDX-License-Identifier: GPL-3.0-only
"""Encode only stock-relative payloads for the exact unsigned Hou+ x64 launcher."""

from hashlib import sha256

from .delta_shifted_xor import encode, exact
from .reader import require


PROFILE = ('profile_higurashi_hou_plus_shell:windows-steam-2491040-unsigned-x64-launcher-icons','1.0.0')
FILENAME = 'HigurashiEp10.exe'
SIZE = 650_752
STOCK = 'ecccc7721046cba94d763156a2c96f8f703500b8b01c1b07d5dd9611ee7468d6'
IMMUTABLE = '054e0190d145bd7ec9cced20bf88e96766f10da63c3875662641dea76496a2f8'
# First BGRA byte and square width for the nine verified RT_ICON components.
PIXELS = ((83_672,256),(354_048,192),(506_152,128),(573_776,96),(611_832,64),
          (628_768,48),(638_408,32),(642_672,24),(645_112,16))


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    require(tuple(profile['source_locales'])==('en','ja'),'invalid_outputs')
    require(plan['files']==[{'name':FILENAME,'path':FILENAME,'size':SIZE,'sha256':STOCK}],'source_changed')


def protected_copies(revised,check):
    protected=bytearray(revised)
    copies=[]
    previous=0
    for first,width in PIXELS:
        check()
        end=first+width*width*4
        copies.append((previous,previous,first-previous))
        empty=bytes(width*width)
        for channel in range(3):
            protected[first+channel:end:4]=empty
        previous=end
    copies.append((previous,previous,SIZE-previous))
    require(sha256(protected).hexdigest()==IMMUTABLE,'output_changed')
    return tuple(copies)


def write(profile,item,original,target,destination,checkpoint=None):
    check=checkpoint or (lambda:None)
    require(matches(profile) and item['name']==item['path']==FILENAME and item['output']['size']==SIZE,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':STOCK},'source_changed')
    base=exact(original,0,SIZE)
    require(sha256(base).hexdigest()==STOCK,'source_changed')
    revised=exact(target,0,SIZE)
    require(sha256(revised).hexdigest()==item['output']['sha256'] and revised!=base,'output_changed')
    spans=protected_copies(revised,check)
    wire=encode(original,target,destination,SIZE,SIZE,spans,check)
    require(wire['literal_bytes']==0 and wire['original_sha256']==STOCK
            and wire['output_sha256']==item['output']['sha256'],'output_changed')
    return wire
