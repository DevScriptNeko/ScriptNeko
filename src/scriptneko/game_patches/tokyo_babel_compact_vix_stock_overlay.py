# SPDX-License-Identifier: GPL-3.0-only
"""Validate the two exact ViX catalogs as stock-relative MPK edits."""

from hashlib import sha256

from plugins.vn_propeller_plain.vix_thumbnails import layout, native_image
from scriptneko.game_patches.errors import PatchError


CATALOG = '_catalog.vix'
BASELINES = {
    's.mpk':(30,'0c8b966596e5f4708ec273f35cd5bbb29c19c884ada978f5e654b4209bfce27b'),
    'sa.mpk':(312,'1ff13e87177675a8d08e3d635e52a067538b6d719e42c727c8af854bc28c0837'),
}


def vix_copies(owner,old,new,start,position,*,baselines=BASELINES):
    if owner not in baselines:
        raise PatchError('invalid_outputs')
    count,pin = baselines[owner]
    if sha256(old).hexdigest()!=pin:
        raise PatchError('source_changed')
    old_header,old_entries = layout(old)
    new_header,new_entries = layout(new)
    if old_header!=new_header or old[:old_header]!=new[:new_header] or len(old_entries)!=count or len(new_entries)!=count:
        raise PatchError('invalid_outputs')
    spans = [(start,position,old_header)]
    for a,b in zip(old_entries,new_entries,strict=True):
        if (a.name,a.width,a.height)!=(b.name,b.width,b.height):
            raise PatchError('invalid_outputs')
        previous = old[a.start:a.end]
        following = new[b.start:b.end]
        if previous==following:
            spans.append((start+a.start,position+b.start,len(previous)))
            continue
        fields = ((a.start,a.total_offset,b.start,b.total_offset),
                  (a.total_offset+4,a.jpeg_offset-4,b.total_offset+4,b.jpeg_offset-4),
                  (a.end-2,a.end,b.end-2,b.end))
        for left,end,right,stop in fields:
            if old[left:end]!=new[right:stop]:
                raise PatchError('invalid_outputs')
            spans.append((start+left,position+right,end-left))
        if old[a.jpeg_offset:a.end-2]==new[b.jpeg_offset:b.end-2]:
            raise PatchError('invalid_outputs')
        native_image(new,b)
    return spans
