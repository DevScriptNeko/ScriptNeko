# SPDX-License-Identifier: GPL-3.0-only
"""Find stock copy extents for exact compact Tokyo Babel image archives."""

from plugins.vn_propeller_plain import mgr
from plugins.vn_propeller_plain.mirrored_mpk import MIRROR, directory
from plugins.vn_propeller_plain.mpk import CONFIG, ENTRY, HEADER, PropellerMpk
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.embedded import BoundedStream
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-compact-graphics-stock-v1', '1.11.0')
STOCK = {
    'a.mpk':(1769302204,'54965ab705803763983eafe0e1020dc021f127afc3f6f4dab728794dc3205c15'),
    'k.mpk':(316754538,'6382162fdd7dcac67830c25568b70a3ef7b36861b75ea16fbc358f612f1e1418'),
}


def require(condition,reason='invalid_outputs'):
    if not condition:
        raise PatchError(reason)


def owns(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def common_extent(before,after,start,*,suffix=False):
    left,right = 0,min(len(before),len(after))-start+1
    while left+1<right:
        size = (left+right)//2
        same = before[-size:]==after[-size:] if suffix else before[:size]==after[:size]
        if same:
            left = size
        else:
            right = size
    return left


def mgr_copies(before,after,start,new_start):
    if before==after:
        return [(start,new_start,len(before))]
    old_frames,new_frames = mgr.records(before),mgr.records(after)
    require(len(old_frames)==len(new_frames))
    matches = []
    for (left,stop,old_size),(right,end,new_size) in zip(old_frames,new_frames,strict=True):
        require(old_size==new_size)
        original,revised = before[left+8:stop],after[right+8:end]
        prefix = common_extent(original,revised,0)
        suffix = common_extent(original,revised,prefix,suffix=True)
        if prefix:
            matches.append((start+left+8,new_start+right+8,prefix))
        if suffix:
            matches.append((start+stop-suffix,new_start+end-suffix,suffix))
    return matches


def contiguous(ranges,start,end):
    for offset,count in sorted(ranges):
        require(offset==start and count>0)
        start += count
    require(start==end)


def twins(archive,stream,index,checkpoint):
    members = {member.name:member for member in index.members}
    require(len(members)==212 and MIRROR in members)
    contiguous([(item.state.position,item.size) for item in members.values()],HEADER.size,index.state.index)
    marker = members[MIRROR]
    with BoundedStream(stream,marker.state.position,marker.size,checkpoint) as inner:
        offset,_,rows = directory(inner)
    require(tuple(members)==tuple(rows))
    contiguous([(at,count) for name,(_,at,count) in rows.items() if name!=MIRROR],HEADER.size,offset)
    result = {}
    for name,(record,at,count) in rows.items():
        if name==MIRROR:
            continue
        outer = members[name]
        inner_at = marker.state.position+at
        require(record==outer.state.record//ENTRY.size and count==outer.size)
        require(archive.transfer(stream,inner_at,count)==archive.transfer(stream,outer.state.position,count))
        result[name] = inner_at
    return result,members


def copies(name,original,target,checkpoint):
    require(name=='k.mpk')
    archive = PropellerMpk(checkpoint)
    before,after = (archive.inspect(stream,CONFIG) for stream in (original,target))
    pair = zip(before.members,after.members,strict=True)
    require(all((old.name,old.key)==(new.name,new.key) for old,new in pair))
    previous,left = twins(archive,original,before,checkpoint)
    revised,right = twins(archive,target,after,checkpoint)
    matches = []
    for name,old in left.items():
        if name==MIRROR:
            continue
        checkpoint()
        new = right[name]
        start,new_start = old.state.position,new.state.position
        spans = mgr_copies(exact(original,start,old.size),exact(target,new_start,new.size),start,new_start)
        matches.extend(spans)
        matches.extend((a-start+previous[name],b-new_start+revised[name],count) for a,b,count in spans)

    result = []
    for old,new,count in sorted(matches,key=lambda row:row[1]):
        if result:
            previous,position,size = result[-1]
            require(position+size<=new)
            if (previous+size,position+size)==(old,new):
                result[-1] = (previous,position,size+count)
                continue
        result.append((old,new,count))
    return result
