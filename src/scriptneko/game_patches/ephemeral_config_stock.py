# SPDX-License-Identifier: GPL-3.0-only
"""Encode a stock-relative patch for the exact standalone settings utility."""

from plugins.vn_ephemeral_config_exact.adapter import FILENAME, MEMBERS, PROFILE, SIZE, STOCK, check_member, ranges, sha
from scriptneko.sdk import FormatError, GameAssetError

from .delta import BLOCK
from .delta_shifted_xor import encode, exact
from .errors import PatchError
from .reader import require


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    rows=plan['files']
    require(not extras and len(rows)==1 and rows[0]['name']==rows[0]['path']==FILENAME,'invalid_outputs')
    require((rows[0]['size'],rows[0]['sha256'])==(SIZE,STOCK),'source_changed')


def write(profile,item,original,target,destination,checkpoint):
    require(matches(profile) and item['name']==item['path']==FILENAME and item['output']['size']==SIZE,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':STOCK},'source_changed')
    stock,revised=exact(original,0,SIZE),exact(target,0,SIZE)
    require(sha(stock)==STOCK,'source_changed')
    require(stock!=revised,'output_changed')
    try:
        retained=ranges(revised)
        for name,offset,size in MEMBERS:
            checkpoint()
            check_member(name,stock[offset:offset+size],revised[offset:offset+size])
    except (FormatError,GameAssetError) as error:
        raise PatchError('output_changed') from error
    # Copy exact equal aligned blocks, including unchanged raster pixels inside
    # an edited resource. Everything else is encoded relative to stock.
    equal=[]
    for offset in range(0,SIZE-BLOCK+1,BLOCK):
        checkpoint()
        end=offset+BLOCK
        if stock[offset:end]==revised[offset:end]:
            equal.append((offset,offset,BLOCK))
    facts=encode(original,target,destination,SIZE,SIZE,equal or retained,checkpoint)
    require(facts['original_sha256']==STOCK and facts['output_sha256']==item['output']['sha256'] and facts['literal_bytes']==0,'output_changed')
    return facts
