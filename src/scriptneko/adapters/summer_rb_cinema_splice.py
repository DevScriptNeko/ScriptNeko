# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild exact selected WebM clusters and widen only relocated seek/cue integers."""

from . import trails_vp9_ebml as ebml
from .trails_vp9_splice import CLUSTER,CUES,SEEK_HEAD,SEGMENT,Placement,qualified_children,rebuilt_cluster


def field(data,item,value):
    length = max(item.end-item.body, (value.bit_length()+7)//8)
    if not 1<=length<=8:
        raise ValueError('WebM index width exceeds its bounded unsigned field')
    return ebml.element_with_body(data,item,value.to_bytes(length,'big'))


def original(data,item):
    return data[item.start:item.end]


def seeks(data,root,relocation,types):
    assembled = []
    for order in qualified_children(data,root,(0x4dbb,)):
        kind,address = qualified_children(data,order,(0x53ab,0x53ac))
        target = ebml.unsigned(data,address)
        if (kind.code,address.code)!=(0x53ab,0x53ac) or types.get(target)!=ebml.unsigned(data,kind):
            raise ValueError('A WebM seek entry is not owned by its declared Segment element')
        row = original(data,kind)+field(data,address,relocation[target].segment_position)
        assembled.append(ebml.element_with_body(data,order,row))
    return ebml.element_with_body(data,root,b''.join(assembled))


def cues(data,root,relocation,types):
    assembled = []
    for point in qualified_children(data,root,(0xbb,)):
        time,position = qualified_children(data,point,(0xb3,0xb7))
        if (time.code,position.code)!=(0xb3,0xb7):
            raise ValueError('A WebM cue point differs from its qualified shape')
        track,cluster,*tail = qualified_children(data,position,(0xf7,0xf1,0xf0))
        old_cluster = ebml.unsigned(data,cluster)
        if (track.code,cluster.code)!=(0xf7,0xf1) or types.get(old_cluster)!=CLUSTER or len(tail)>1:
            raise ValueError('WebM track cue does not match an exact native Cluster')
        new_cluster = relocation[old_cluster]
        current = original(data,track)+field(data,cluster,new_cluster.segment_position)
        if tail:
            relative, = tail
            if relative.code!=0xf0:
                raise ValueError('WebM cue does not end at a native cluster-relative position')
            old_relative = ebml.unsigned(data,relative)
            new_relative = old_relative if new_cluster.cluster_positions is None else new_cluster.cluster_positions[old_relative]
            current += field(data,relative,new_relative)
        assembled.append(ebml.element_with_body(data,point,original(data,time)+
                                              ebml.element_with_body(data,position,current)))
    return ebml.element_with_body(data,root,b''.join(assembled))


def replace(data, records, donor_packets, output, *, alignment):
    header,segment = ebml.elements(data,0,len(data))
    if (header.code,segment.code)!=(0x1a45dfa3,SEGMENT):
        raise ValueError('Unsupported WebM EBML prelude')
    children = qualified_children(data,segment,(SEEK_HEAD,0xec,0x1549a966,0x1654ae6b,0x1254c367,CLUSTER,CUES))
    packets = {int(row['pos']):(row,packet) for row,packet in zip(records,donor_packets,strict=True)}
    if len(packets)!=len(records):
        raise ValueError('Ambiguous video packet byte positions')
    types = {item.start-segment.body:item.code for item in children}
    clusters,internal,matched = {},{},set()
    for child in children:
        if child.code==CLUSTER and any(child.body<=p<child.end for p in packets):
            body,local,replaced = rebuilt_cluster(data,child,packets)
            clusters[child.start],internal[child.start] = body,local
            matched.update(replaced)
    if matched!=packets.keys():
        raise ValueError('Not every selected video packet maps to its exact SimpleBlock')

    index_items = {child.start:child for child in children if child.code in (SEEK_HEAD,CUES)}
    indexes = {start:original(data,child) for start,child in index_items.items()}
    building = {SEEK_HEAD:seeks,CUES:cues}
    for count in range(1,17):
        offsets,position = {},0
        for item in children:
            offsets[item.start-segment.body] = Placement(position,internal.get(item.start))
            made = clusters.get(item.start,indexes.get(item.start))
            position += len(made) if made is not None else item.end-item.start
        refreshed = {start:building[child.code](data,child,offsets,types) for start,child in index_items.items()}
        if refreshed==indexes:
            break
        indexes = refreshed
    else:
        raise ValueError('WebM seek and cue layout did not reach a stable native width')

    output.write(data[:segment.size_start])
    output.write(ebml.size_bytes(position,segment.body-segment.size_start))
    alignment.append((0,segment.size_start,0))
    for item in children:
        start = output.tell()
        added = clusters.get(item.start,indexes.get(item.start))
        output.write(original(data,item) if added is None else added)
        if added is None:
            shift = item.start-start
            if alignment[-1][1]==start and alignment[-1][2]==shift:
                alignment[-1] = (alignment[-1][0],output.tell(),shift)
            else:
                alignment.append((start,output.tell(),shift))
    if output.tell()!=segment.body+position:
        raise ValueError('Rebuilt WebM ends before or after the exact Segment extent')
    return {'edited_video_packets':len(matched),'modified_clusters':len(clusters),'native_indexes_preserved':True,
            'index_layout_iterations':count,'index_bytes_added':sum(len(indexes[start])-(part.end-part.start)
                                                                   for start,part in index_items.items())}
