# SPDX-License-Identifier: GPL-3.0-only
"""Create one exact indexed VP9 restart without altering native packet clocks."""
from dataclasses import dataclass

from . import trails_vp9_ebml as ebml, trails_vp9_splice as splice


def keyframe(packet):
    if not packet or packet[0] & 0xf0 != 0x80:
        raise ValueError('Expected a Profile 0 VP9 frame')
    return packet[0] & 0x0e == 0x02 and packet[1:4] == b'\x49\x83\x42'


def check_keys(packets):
    for packet in packets:
        marker=packet[-1]
        if marker & 0xe0 == 0xc0:
            index=2+((marker&7)+1)*(((marker>>3)&3)+1)
            if index<=len(packet) and packet[-index]==marker:
                raise ValueError('A ZTD restart upload cannot contain VP9 superframes')
    if not packets or not keyframe(packets[0]) or any(keyframe(packet) for packet in packets[1:]):
        raise ValueError('ZTD restart requires one visible Profile 0 keyframe at its first packet')


def element(code, body):
    tag=code.to_bytes((code.bit_length()+7)//8,'big')
    size=next(width for width in range(1,9) if len(body)<(1<<(7*width))-1)
    return tag+ebml.size_bytes(len(body),size)+body


def unsigned(code, value):
    return element(code,value.to_bytes(max(1,(value.bit_length()+7)//8),'big'))


@dataclass(frozen=True,slots=True)
class Restart:
    cluster_at: int
    block_at: int
    clock: int


def cluster_with_restart(data, cluster, replacements, position, clock):
    encoded,relocations,done=splice.rebuilt_cluster(data,cluster,replacements)
    if position not in done:
        return encoded,relocations,done,None
    origin,=(row for row in ebml.elements(data,cluster.body,cluster.end) if row.body==position)
    root,=ebml.elements(encoded,0,len(encoded))
    relative=relocations[origin.start-cluster.body]
    block=next(ebml.elements(encoded,root.body+relative,root.end))
    track,at=ebml.vint(encoded,block.body,block.end)
    timestamp=next(ebml.elements(encoded,root.body,root.end))
    actual=ebml.unsigned(encoded,timestamp)+int.from_bytes(encoded[at:at+2],'big',signed=True)
    if block.code!=0xa3 or track!=1 or encoded[at+2]!=0 or actual!=clock or not keyframe(encoded[at+3:block.end]):
        raise ValueError('ZTD restart does not match the expected video track and clock')
    patched=bytearray(encoded)
    patched[at+2]=0x80
    return bytes(patched),relocations,done,relative


def augmented_cues(data, cues, placements, types, restart):
    native=splice.rebuilt_cues(data,cues,placements,types)
    root,=ebml.elements(native,0,len(native))
    items=tuple(ebml.elements(native,root.body,root.end))
    clocks=[ebml.unsigned(native,next(ebml.elements(native,item.body,item.end))) for item in items]
    if clocks!=sorted(set(clocks)) or restart.clock in clocks:
        raise ValueError('ZTD restart collides with a native cue point')
    split=next((item.start for item,clock in zip(items,clocks,strict=True) if clock>restart.clock),root.end)
    coordinates=unsigned(0xf7,1)+unsigned(0xf1,restart.cluster_at)+unsigned(0xf0,restart.block_at)
    cue=element(0xbb,unsigned(0xb3,restart.clock)+element(0xb7,coordinates))
    return element(splice.CUES,native[root.body:split]+cue+native[split:root.end])


def replace(data, records, payloads, output):
    """Write the canonical stock-based WebM, and return unchanged extent anchors."""
    check_keys(payloads)
    header,segment=ebml.elements(data,0,len(data))
    if (header.code,segment.code)!=(0x1a45dfa3,splice.SEGMENT):
        raise ValueError('Unexpected ZTD WebM top-level carrier')
    items=splice.qualified_children(data,segment,(splice.SEEK_HEAD,0xec,0x1549a966,0x1654ae6b,splice.CLUSTER,splice.CUES))
    if items[-1].code!=splice.CUES or sum(row.code==splice.CUES for row in items)!=1:
        raise ValueError('Expected one terminal ZTD Cues index')
    changes={int(row['pos']):(row,payload) for row,payload in zip(records,payloads,strict=True)}
    if len(changes)!=len(records):
        raise ValueError('Duplicate VP9 restart source packet offsets')
    source_position,clock=int(records[0]['pos']),int(records[0]['pts'])
    clusters,placements,types,touched={},{},{},set()
    restart=None
    cursor=0
    for item in items:
        old=item.start-segment.body
        types[old]=item.code
        if item.code==splice.CLUSTER and any(item.body<=pos<item.end for pos in changes):
            result,rels,done,restart_block=cluster_with_restart(data,item,changes,source_position,clock)
            clusters[item.start]=result
            touched.update(done)
            placements[old]=splice.Placement(cursor,rels)
            if restart_block is not None:
                if restart is not None:
                    raise ValueError('Duplicate ZTD restart packet')
                restart=Restart(cursor,restart_block,clock)
            cursor+=len(result)
        else:
            placements[old]=splice.Placement(cursor)
            cursor+=item.end-item.start
    if touched!=changes.keys() or restart is None:
        raise ValueError('ZTD restart lacks an exact stock packet extent')
    cues=items[-1]
    final_cues=augmented_cues(data,cues,placements,types,restart)
    size=cursor-(cues.end-cues.start)+len(final_cues)
    output.write(data[:segment.size_start])
    output.write(ebml.size_bytes(size,segment.body-segment.size_start))
    unchanged=[]
    for item in items:
        start=output.tell()
        if item.start in clusters:
            output.write(clusters[item.start])
        elif item.code==splice.SEEK_HEAD:
            output.write(splice.rebuilt_seek_head(data,item,placements,types))
        elif item.code==splice.CUES:
            output.write(final_cues)
        else:
            output.write(data[item.start:item.end])
            unchanged.append((start,output.tell(),item.start-start))
    if output.tell()!=segment.body+size:
        raise ValueError('ZTD restart has an inconsistent Segment extent')
    return unchanged
