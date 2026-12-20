# SPDX-License-Identifier: GPL-3.0-only
"""Collect native stock extents for the exact nested Tokyo Babel mirror."""

from plugins.vn_propeller_plain.mpk import CONFIG, ENTRY, HEADER, PropellerMpk
from plugins.vn_propeller_plain.mirrored_mpk import MIRROR, directory
from scriptneko.game_patches.embedded import BoundedStream
from scriptneko.game_patches.errors import PatchError


def contiguous(rows,end):
    cursor=HEADER.size
    for start,size in sorted(rows):
        if start!=cursor or size<=0:
            raise PatchError('invalid_outputs')
        cursor+=size
    if cursor!=end:
        raise PatchError('invalid_outputs')


def mirror_copies(archive, streams, indices,checkpoint):
    nested=[]
    outer=[]
    for stream,index in zip(streams,indices,strict=True):
        rows={m.name:m for m in index.members}
        marker=rows.get(MIRROR)
        if marker is None or len(rows)!=212:
            raise PatchError('invalid_outputs')
        contiguous([(m.state.position,m.size) for m in index.members],index.state.index)
        with BoundedStream(stream,marker.state.position,marker.size,checkpoint) as inner:
            end,_,members=directory(inner)
        if tuple(members)!=tuple(rows):
            raise PatchError('invalid_outputs')
        contiguous([(start,size) for name,(_,start,size) in members.items() if name!=MIRROR],end)
        digests={}
        for name,(record,start,size) in members.items():
            if name==MIRROR:
                continue
            physical=marker.state.position+start
            twin=rows[name]
            digest=archive.transfer(stream,physical,size)
            if (twin.state.record//ENTRY.size!=record or twin.size!=size
                    or archive.transfer(stream,twin.state.position,twin.size)!=digest):
                raise PatchError('invalid_outputs')
            digests[name]=(physical,size,digest)
        nested.append(digests)
        outer.append(rows)
    before,after=nested
    if {name for name in before if before[name][1:]!=after[name][1:]}!={'adheart.mgr'}:
        raise PatchError('invalid_outputs')
    return [(before[name][0],after[name][0],before[name][1]) for name in before
            if name!='adheart.mgr']


def copy_spans(original,target,checkpoint):
    archive=PropellerMpk(checkpoint)
    streams=(original,target)
    before,after=(archive.inspect(stream,CONFIG) for stream in streams)
    names=[(m.key,m.name) for m in before.members]
    if names!=[(m.key,m.name) for m in after.members]:
        raise PatchError('invalid_outputs')
    copies=[]
    for old,new in zip(before.members,after.members,strict=True):
        if old.name==MIRROR or old.size!=new.size:
            continue
        if archive.transfer(original,old.state.position,old.size)!=archive.transfer(target,new.state.position,new.size):
            continue
        copies.append((old.state.position,new.state.position,old.size))
    if any(name==MIRROR for _,name in names):
        copies.extend(mirror_copies(archive,streams,(before,after),checkpoint))
    combined=[]
    for source,destination,count in sorted(copies,key=lambda row:row[1]):
        if combined:
            old,new,size=combined[-1]
            if new+size>destination:
                raise PatchError('invalid_outputs')
            if (old+size,new+size)==(source,destination):
                combined[-1]=(old,new,size+count)
                continue
        combined.append((source,destination,count))
    return combined
