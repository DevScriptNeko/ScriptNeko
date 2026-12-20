# SPDX-License-Identifier: GPL-3.0-only
"""Emit stock-bound installer commands only for a canonical ZTD VP9 projection."""
from hashlib import sha256

from scriptneko.adapters import trails_vp9_ebml as ebml, trails_vp9_splice as splice
from scriptneko.adapters import ztd_opening_slots as slots, ztd_opening_indexed as indexed
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require


def applies(profile, item):
    return ((profile.get('profile_id'),profile.get('version'))==slots.PROFILE
            and item['name']==item['path'] and item['path'] in slots.SLOTS.values())


class Signature:
    def __init__(self):
        self.offset=0
        self.digest=sha256()

    def tell(self):
        return self.offset

    def write(self,data):
        self.offset+=len(data)
        self.digest.update(data)
        return len(data)


def rows(raw):
    header,segment=ebml.elements(raw,0,len(raw))
    require((header.code,segment.code)==(0x1a45dfa3,splice.SEGMENT),'invalid_outputs')
    return tuple(ebml.elements(raw,segment.body,segment.end))


def canonical(stock,target,record):
    suffix=record['packets'][slots.RESTART-slots.FIRST:]
    positions={int(packet['pos']) for packet in suffix}
    found={}
    for old,new in zip(rows(stock),rows(target),strict=True):
        require(old.code==new.code,'invalid_outputs')
        if old.code!=splice.CLUSTER:
            continue
        before=ebml.elements(stock,old.body,old.end)
        after=ebml.elements(target,new.body,new.end)
        for one,two in zip(before,after,strict=True):
            require(one.code==two.code,'invalid_outputs')
            if one.body not in positions:
                continue
            require(one.code==0xa3,'invalid_outputs')
            lane,at=ebml.vint(target,two.body,two.end)
            require(lane==1 and at+3<two.end,'invalid_outputs')
            found[one.body]=target[at+3:two.end]
    require(found.keys()==positions,'invalid_outputs')
    signature=Signature()
    relocations=indexed.replace(stock,suffix,[found[int(row['pos'])] for row in suffix],signature)
    require(signature.tell()==len(target) and signature.digest.digest()==sha256(target).digest(),'invalid_outputs')
    return relocations


def exact_runs(stock,target,spans):
    copies=[]
    for low,high,shift in spans:
        require(0<=low<high<=len(target) and 0<=low+shift<high+shift<=len(stock),'invalid_outputs')
        for at in range(low,high,BLOCK):
            size=min(BLOCK,high-at)
            if stock[at+shift:at+shift+size]!=target[at:at+size]:
                continue
            if copies and (copies[-1][0]+copies[-1][2],copies[-1][1]+copies[-1][2])==(at+shift,at):
                before,after,count=copies.pop()
                copies.append((before,after,count+size))
            else:
                copies.append((at+shift,at,size))
    return tuple(copies)


def write(item,original,target,output,checkpoint):
    language,=[key for key,name in slots.SLOTS.items() if name==item['path']]
    record=slots.catalogue()[language]
    expected={'size':record['size'],'sha256':record['sha256']}
    size=item['output']['size']
    require(item['original']==expected,'source_changed')
    require(2*BLOCK<=size<=expected['size']+slots.MAX_DONOR,'invalid_outputs')
    original.seek(0)
    target.seek(0)
    stock=original.read(expected['size']+1)
    edited=target.read(size+1)
    require(len(stock)==expected['size'] and sha256(stock).hexdigest()==expected['sha256'],'source_changed')
    require(len(edited)==size and sha256(edited).hexdigest()==item['output']['sha256'],'output_changed')
    try:
        relocations=canonical(stock,edited,record)
        copies=exact_runs(stock,edited,relocations)
    except (AssertionError,KeyError,OverflowError,ValueError) as error:
        raise PatchError('invalid_outputs') from error
    del stock,edited
    result=encode(original,target,output,expected['size'],size,copies,checkpoint)
    require(result['original_sha256']==expected['sha256'],'source_changed')
    require(result['output_sha256']==item['output']['sha256'] and result['literal_bytes']==0,'output_changed')
    return result
