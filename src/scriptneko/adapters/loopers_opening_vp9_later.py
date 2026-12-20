# SPDX-License-Identifier: GPL-3.0-only
"""Validate the exact independent late caption tails without expanding old slots."""
from hashlib import sha256
from pathlib import Path
import json

from . import trails_vp9_ebml as ebml, trails_vp9_splice as splice
from .trails_vp9_media import frame_signatures, ivf_packets, require, stock_gop


PROFILE=('profile_loopers:windows-1811500-en-loose-openings-later-captions-v6','1.5.0')
SECOND='files/movie/2ndOP.webm'
CATALOGUE=Path(__file__).with_name('loopers_opening_vp9_later_catalogue.json')


def catalogue():
    return json.loads(CATALOGUE.read_bytes())['slots']


def profile_is_later(profile):
    return profile is not None and (profile.get('profile_id'),profile.get('version'))==PROFILE


def is_keyframe(packet):
    return len(packet)>=4 and packet[:4]==b'\x82\x49\x83\x42'


def flag_position(stock,row):
    first=int(row['packets'][0]['pos'])
    track,flags=ebml.vint(stock,first,len(stock))
    pos=flags+2
    require(track==1 and pos==row['promoted_stock_flag_offset'] and stock[pos]==0,
            'The reviewed LOOPERS VP9 reset point no longer matches stock','source_changed')
    return pos


def approved_tail(decoder,stock,donor,row,room,check):
    parts=row['packets']
    rate,scale,replacement=ivf_packets(donor,len(parts))
    require((rate,scale)==tuple(row['rate']) and is_keyframe(replacement[0]),
            'The LOOPERS caption tail requires the exact clock and an independent VP9 keyframe')
    original=room/'stock-reference.ivf'
    prefix=row['stock_reference_prefix']
    stock_gop(stock,prefix+parts,original,rate,scale)
    def frame_tails(mask,stem):
        before=frame_signatures(decoder,original,room/(stem+'-stock'),check,mask=mask)
        after=frame_signatures(decoder,donor,room/(stem+'-prepared'),check,mask=mask)
        require(len(before)==len(prefix)+len(parts) and len(after)==len(parts),
                'The later LOOPERS caption decoded a different frame count')
        return before[len(prefix):],after
    left,right=frame_tails(None,'frames')
    changed=[i for i,(before,after) in enumerate(zip(left,right,strict=True)) if before!=after]
    require(changed==row['local_edit_frames'],'A later LOOPERS caption changes frames outside its approved window')
    x,y,w,h=row['roi_xywh']
    outside=f'drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill'
    left,right=frame_tails(outside,'masked')
    require(left==right,'A later LOOPERS caption changes pixels outside its approved rectangle')
    return replacement,flag_position(stock,row)


class DigestSink:
    def __init__(self):
        self.hash=sha256()
        self.position=0

    def write(self,data):
        self.hash.update(data)
        self.position+=len(data)
        return len(data)

    def tell(self):
        return self.position


def canonical_stock_edit(stock,records,donors,flags,out):
    if flags:
        data=bytearray(stock)
        for offset in flags:
            require(data[offset]==0,'A LOOPERS caption reset cannot replace an existing keyframe flag')
            data[offset]=0x80
    else:
        data=stock
    splice.replace(data,records,donors,out)


def verified_output_slots(stock,output,slots,check):
    """Derive the permissible changes independently from output blocks.

    Source packet positions bind each permission to one stock ordinal. Fresh
    codec packets are read from corresponding target blocks, not donor metadata.
    Canonical stock reconstruction then checks all bounds, seek indexes, audio
    and metadata independently of the caption preparation job.
    """
    _,before=ebml.elements(stock,0,len(stock))
    _,after=ebml.elements(output,0,len(output))
    require(before.code==after.code==splice.SEGMENT,'Unexpected LOOPERS Segments')
    source_parts=ebml.elements(stock,before.body,before.end)
    target_parts=ebml.elements(output,after.body,after.end)
    permitted={int(packet['pos']):(label,packet) for label,row in slots.items() for packet in row['packets']}
    require(len(permitted)==sum(len(row['packets']) for row in slots.values()),
            'LOOPERS caption packet ranges overlap')
    reset_positions={flag_position(stock,row):label for label,row in slots.items() if 'stock_reference_prefix' in row}
    donors={}
    changed=set()
    resets={}
    for original,result in zip(source_parts,target_parts,strict=True):
        check()
        require(original.code==result.code,'LOOPERS changed Segment child order')
        if original.code!=splice.CLUSTER:
            continue
        left=splice.qualified_children(stock,original,(0xe7,0xa3,0xa0))
        right=splice.qualified_children(output,result,(0xe7,0xa3,0xa0))
        for old,new in zip(left,right,strict=True):
            require(old.code==new.code,'LOOPERS changed Cluster child order')
            binding=permitted.get(old.body)
            if binding is None:
                require(stock[old.start:old.end]==output[new.start:new.end],
                        'LOOPERS changed an unapproved block','conflict')
                continue
            label,packet=binding
            untrusted_track,old_header=ebml.vint(stock,old.body,old.end)
            current_track,new_header=ebml.vint(output,new.body,new.end)
            before_flag,after_flag=old_header+2,new_header+2
            require(old.code==0xa3 and untrusted_track==current_track==1
                    and stock[old.body:before_flag]==output[new.body:after_flag],
                    'LOOPERS changed an approved block timestamp or track','conflict')
            raw=output[after_flag+1:new.end]
            donors[old.body]=(packet,raw)
            if stock[before_flag]!=output[after_flag]:
                require(stock[before_flag]==0 and output[after_flag]==0x80
                        and reset_positions.get(before_flag)==label and is_keyframe(raw),
                        'LOOPERS promoted an unapproved VP9 reset point','conflict')
                resets[label]=before_flag
            if stock[old.body:old.end]!=output[new.body:new.end]:
                changed.add(label)
    require(set(donors)==set(permitted),'LOOPERS did not preserve all reviewed packet positions','conflict')
    require(changed and {label for label in changed if 'stock_reference_prefix' in slots[label]}==set(resets),
            'LOOPERS lacks the exact reset required by a changed later caption','conflict')
    ordered=sorted((int(packet['pos']),packet) for label in changed for packet in slots[label]['packets'])
    result=DigestSink()
    canonical_stock_edit(stock,[packet for _,packet in ordered],[donors[pos][1] for pos,_ in ordered],resets.values(),result)
    require(result.position==len(output) and result.hash.digest()==sha256(output).digest(),
            'LOOPERS media differs outside a canonical stock rebuild','conflict')
    return changed
