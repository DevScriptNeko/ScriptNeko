# SPDX-License-Identifier: GPL-3.0-only
"""Verify an explicit prepared video against one exact Distant movie."""

from bisect import bisect_right
from . import game_patch_distant_english as active
from scriptneko.game_patches.reader import hash_stream


def verify(original, candidate, member, room, tools, checkpoint):
    facts = active.MOVIES[member]
    active.require(original.stat().st_size==facts['source_bytes'],
                   'Prepared film does not have the captured source','lineage')
    with original.open('rb') as physical:
        identity = hash_stream(physical,facts['source_bytes'],checkpoint)
    active.require(identity=={'size':facts['source_bytes'],'sha256':facts['source_sha256']},
                   'Prepared film does not have the captured source','lineage')
    active.require(0<candidate.stat().st_size<=active.MAX_MOVIE,
                   'Prepared film exceeds the certified extent','limit')
    for path in (original,candidate):
        active._container(path)
    metadata = [active.traces.probe(path,room,tools,checkpoint,('-show_format','-show_streams','-show_chapters'),
                                   maximum=128*1024) for path in (original,candidate)]
    active._tracks(*metadata,facts)

    fields = ('packet=pts,dts,duration,flags,data_hash,size'
              ':packet_side_data=side_data_type,skip_samples,discard_padding,skip_reason,discard_reason')
    shape = ('pts','dts','duration','flags','side_data_list')
    video = None
    for selector, count in (('a:0',facts['exact_audio_packets']),('v:0',facts['frames'])):
        streams = [active.traces.probe(path,room,tools,checkpoint,('-select_streams',selector,'-show_entries',fields),
                                       maximum=8*1024**2)['packets'] for path in (original,candidate)]
        before,after = streams
        active.require(len(before)==len(after)==count,'Prepared native packet count changed')
        if selector=='a:0':
            active.require(before==after,'Prepared film audio payload or timing changed')
        else:
            active.require(all(active.traces.identity(old,shape)==active.traces.identity(new,shape)
                               for old,new in zip(before,after,strict=True)),
                           'Prepared film video clocks, flags or side channel changed')
            video = before,after
    before,after = (active._frames(path,room,tools[0],checkpoint) for path in (original,candidate))
    active.require(len(before)==len(after)==facts['frames']
                   and all(old[:-1]==new[:-1] for old,new in zip(before,after,strict=True)),
                   'Prepared film decoded clocks or picture count changed')
    changed = [index for index,(old,new) in enumerate(zip(before,after,strict=True)) if old[-1]!=new[-1]]
    active.require(bool(changed),'Prepared film needs at least one changed decoded picture')
    old_packets,new_packets = video
    starts = [index for index,row in enumerate(old_packets) if 'K' in row['flags']] + [facts['frames']]
    active.require(starts[0]==0,'Captured film must begin at a native key frame')
    groups = sorted({bisect_right(starts,frame)-1 for frame in changed})
    touched = [(starts[group],starts[group+1]) for group in groups]
    included = {ordinal for start,end in touched for ordinal in range(start,end)}
    for ordinal,(old,new) in enumerate(zip(old_packets,new_packets,strict=True)):
        checkpoint()
        active.require(ordinal in included or old==new,
                       'Prepared film rebuilt an unrelated native packet group')
    return changed,touched


def packet_rule(member):
    facts = active.MOVIES[member]
    return dict(facts,authorized_packet_gop_start=0,authorized_packet_gop_end=facts['frames'])
