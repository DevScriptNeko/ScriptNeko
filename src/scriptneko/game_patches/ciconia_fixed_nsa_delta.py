# SPDX-License-Identifier: GPL-3.0-only
"""Ciconia fixed-position native NSA stock-copy/XOR package writer."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from .delta import BLOCK, CHUNK, MAGIC, _check, _xor
from .reader import require


PROFILE = ('profile_ciconia_phase1_localization:four-source-bilingual-speakers-fixed-slot-mpeg-v5', '1.4.0')
PROFILES = frozenset((PROFILE, ('profile_ciconia_phase1_localization:four-source-colored-bilingual-speakers-fixed-slot-mpeg-v6', '1.5.0')))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:four-source-bilingual-continuation-speakers-fixed-slot-mpeg-v7', '1.6.0'),))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:cross-platform-launcher-icons', '1.7.0'),))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:four-source-controlled-bilingual-cues-v8', '1.8.0'), ('profile_ciconia_phase1_localization:controlled-bilingual-cues-and-platform-icons-v8', '1.8.0')))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:four-source-bilingual-display-cues-v9', '1.9.0'),))
PROFILES |= frozenset((('profile_ciconia_phase1_localization:bilingual-display-cues-and-platform-icons-v9', '1.9.0'),))
STOCK_SIZES = {'arc.nsa':1182045852,'arc2.nsa':349980968}


def applies(profile,name,path):
    return name==path and name in STOCK_SIZES and (
        profile['profile_id'],profile['version']) in PROFILES


def encode(original,target,output,*,name,original_size,output_size,checkpoint=None,progress=None):
    require(original_size==STOCK_SIZES[name] and original_size<=output_size<=original_size+128*1024**2,
            'invalid_outputs')
    baseline, following = sha256(), sha256()
    position = 0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(MAGIC+pack('<QQ',original_size,output_size))
        while position < original_size:
            _check(checkpoint)
            width = BLOCK if original_size-position>=2*BLOCK else original_size-position
            before, after = original.read(width), target.read(width)
            require(BLOCK<=width<2*BLOCK and len(before)==len(after)==width, 'invalid_outputs')
            baseline.update(before)
            following.update(after)
            if before==after and width==BLOCK:
                wire.write(b'C'+pack('<QI',position,width))
            else:
                wire.write(b'X'+pack('<QI',position,width))
                wire.write(_xor(before,after))
            position += width
            if progress:
                progress(position)
        require(not original.read(1),'source_changed')
        while position < output_size:
            _check(checkpoint)
            width = min(CHUNK,output_size-position)
            after = target.read(width)
            require(len(after)==width,'output_changed')
            following.update(after)
            wire.write(b'A'+pack('<I',width))
            wire.write(after)
            position += width
            if progress:
                progress(position)
        require(not target.read(1),'output_changed')
        wire.write(b'E')
    return dict(original_sha256=baseline.hexdigest(),output_sha256=following.hexdigest())



def encode_warning_stock(original, target, output, *, name, original_size, output_size, checkpoint=None, arc_titles=False):
    """Keep the warning and appended approved PNG in ordinary stock C/X wire."""
    from .delta_shifted_xor import encode as stock_anchored

    sizes = {'arc2.nsa': 349980968, 'pscript.dat': 5652833}
    if arc_titles:
        sizes = {'arc.nsa': 1182045852, 'pscript.dat': 5652833}
    require(name in sizes and original_size == sizes[name], 'invalid_outputs')
    cap = 2 * 1024**2 if name != 'pscript.dat' else 0
    require(original_size <= output_size <= original_size + cap, 'invalid_outputs')
    check = checkpoint or (lambda: None)
    copies = []
    for at in range(0, original_size, BLOCK):
        check()
        width = min(BLOCK, original_size-at)
        original.seek(at)
        target.seek(at)
        a,b = original.read(width),target.read(width)
        require(len(a)==len(b)==width, 'source_changed')
        if a != b:
            continue
        if copies and copies[-1][1]+copies[-1][2]==at:
            source,start,count = copies[-1]
            copies[-1] = (source,start,count+width)
        else:
            copies.append((at,at,width))
    require(bool(copies), 'invalid_outputs')
    return stock_anchored(original,target,output,original_size,output_size,copies,check)
