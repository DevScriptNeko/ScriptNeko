# SPDX-License-Identifier: GPL-3.0-only
"""Replace one explicitly pinned VP9 GOP and relocate the WebM indexes."""

from dataclasses import dataclass
from hashlib import sha256

from . import trails_vp9_ebml as ebml


SEGMENT = 0x18538067
CLUSTER = 0x1f43b675
SEEK_HEAD = 0x114d9b74
CUES = 0x1c53bb6b


@dataclass(frozen=True)
class Placement:
    segment_position: int
    cluster_positions: dict[int, int] | None = None


def qualified_children(data, item, permitted):
    children = tuple(ebml.elements(data, item.body, item.end))
    if any(child.code not in permitted for child in children):
        raise ValueError(f'Unexpected child in the witnessed WebM element {item.code:x}')
    return children


def rebuilt_cluster(data, cluster, replacements):
    body, relocations, replaced = bytearray(), {}, set()
    for item in qualified_children(data, cluster, (0xe7, 0xa3, 0xa0)):
        relocations[item.start-cluster.body] = len(body)
        packet = replacements.get(item.body)
        if item.code == 0xa3 and packet:
            row, donor = packet
            track, flags_pos = ebml.vint(data, item.body, item.end)
            payload = flags_pos + 3
            old = data[payload:item.end]
            if (track != 1 or data[flags_pos + 2] not in (0, 0x80) or len(old) != int(row['size'])
                    or sha256(old).hexdigest() != row['data_hash'].split(':', 1)[1]):
                raise ValueError('Expected the exact non-laced video block from the witnessed VP9 GOP')
            body.extend(ebml.element_with_body(data, item, bytes(data[item.body:payload])+donor))
            replaced.add(item.body)
        else:
            body.extend(data[item.start:item.end])
    return ebml.element_with_body(data, cluster, bytes(body)), relocations, replaced


def rebuilt_seek_head(data, item, placements, types):
    encoded = bytearray(data[item.start:item.end])
    for block in qualified_children(data, item, (0x4dbb,)):
        which, position = qualified_children(data, block, (0x53ab, 0x53ac))
        old_pos = ebml.unsigned(data, position)
        if which.code != 0x53ab or position.code != 0x53ac or types[old_pos] != ebml.unsigned(data, which):
            raise ValueError('Seek entry does not resolve to the witnessed Segment element')
        ebml.overwrite_unsigned(encoded, item.start, position, placements[old_pos].segment_position)
    return bytes(encoded)


def rebuilt_cues(data, item, placements, types):
    encoded = bytearray(data[item.start:item.end])
    for point in qualified_children(data, item, (0xbb,)):
        _time, position = qualified_children(data, point, (0xb3, 0xb7))
        track, cluster, relative = qualified_children(data, position, (0xf7, 0xf1, 0xf0))
        old_pos = ebml.unsigned(data, cluster)
        if (track.code, cluster.code, relative.code) != (0xf7, 0xf1, 0xf0) or types[old_pos] != CLUSTER:
            raise ValueError('Cue does not resolve to the witnessed indexed Cluster')
        updated = placements[old_pos]
        ebml.overwrite_unsigned(encoded, item.start, cluster, updated.segment_position)
        if updated.cluster_positions is not None:
            old_relative = ebml.unsigned(data, relative)
            ebml.overwrite_unsigned(encoded, item.start, relative, updated.cluster_positions[old_relative])
    return bytes(encoded)


def replace(data, records, donor_packets, output, *, alignment=None):
    header, segment = ebml.elements(data, 0, len(data))
    if (header.code, segment.code) != (0x1a45dfa3, SEGMENT):
        raise ValueError('Unexpected WebM header or segment layout')
    children = qualified_children(data, segment, (SEEK_HEAD, 0xec, 0x1549a966, 0x1654ae6b, 0x1254c367, CLUSTER, CUES))
    replacements = {int(row['pos']): (row, donor) for row, donor in zip(records, donor_packets, strict=True)}
    if len(replacements) != len(records):
        raise ValueError('Duplicate source packet positions')
    clusters, placements, types, touched = {}, {}, {}, set()
    sink = 0
    for item in children:
        new_bytes, relocated = None, None
        old = item.start - segment.body
        types[old] = item.code
        if item.code == CLUSTER and any(item.body <= packet < item.end for packet in replacements):
            new_bytes, relocated, replaced = rebuilt_cluster(data, item, replacements)
            clusters[item.start] = new_bytes
            touched.update(replaced)
        placements[old] = Placement(sink, relocated)
        sink += item.end - item.start if new_bytes is None else len(new_bytes)
    if touched != replacements.keys():
        raise ValueError('One or more replacement packets have no exact WebM block')
    parsed = {SEEK_HEAD: rebuilt_seek_head, CUES: rebuilt_cues}
    output.write(data[:segment.size_start])
    output.write(ebml.size_bytes(sink, segment.body-segment.size_start))
    if alignment is not None:
        alignment.append((0, segment.body, 0))
    for item in children:
        start = output.tell()
        if item.start in clusters:
            output.write(clusters[item.start])
        elif item.code in parsed:
            output.write(parsed[item.code](data, item, placements, types))
        else:
            output.write(data[item.start:item.end])
        if alignment is not None and item.start not in clusters:
            span = (start, output.tell(), item.start - start)
            if alignment[-1][1] == span[0] and alignment[-1][2] == span[2]:
                alignment[-1] = (alignment[-1][0], span[1], span[2])
            else:
                alignment.append(span)
    if output.tell() != segment.body + sink:
        raise ValueError('Output WebM Segment length is inconsistent')
    return dict(edited_video_packets=len(touched), modified_clusters=len(clusters),
                indexed_cluster_count=sum(item.code == CLUSTER for item in children))
