# SPDX-License-Identifier: GPL-3.0-only
"""Replace a verified opaque VP8 tail picture while retaining native timing and indexes."""

from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import GameAssetError
from . import trails_vp9_ebml as ebml
from . import trails_vp9_splice as splice
from .trails_vp9_media import IVF, PACKET


def demand(proof, reason):
    if not proof:
        raise GameAssetError('invalid', reason)


def single_picture(donor, width, height, rate):
    if len(donor) <= IVF.size + PACKET.size + 10 or len(donor) > 8 * 1024**2:
        raise GameAssetError('limit', 'The opaque VP8 replacement exceeds one bounded picture')
    signature, version, header, codec, w, h, num, den, frames, reserved = IVF.unpack_from(donor)
    demand((signature, version, header, codec, w, h, frames, reserved) ==
           (b'DKIF', 0, IVF.size, b'VP80', width, height, 1, 0)
           and (num, den) == tuple(rate), 'The VP8 donor does not match the exact picture and rate')
    extent, stamp = PACKET.unpack_from(donor, IVF.size)
    body = donor[IVF.size + PACKET.size:]
    flag = int.from_bytes(body[:3], 'little')
    demand(stamp == 0 and extent == len(body) and not flag & 1 and flag & 16 and flag >> 5 < len(body) - 10
           and body[3:6] == b'\x9d\x01\x2a' and unpack_from('<HH', body, 6) == (width, height),
           'The VP8 donor is not a self-contained keyframe')
    return body


def shorten_cues(raw, cue, placements, types):
    output = bytearray(raw[cue.start:cue.end])
    for point in splice.qualified_children(raw, cue, (0xbb,)):
        when, position = splice.qualified_children(raw, point, (0xb3, 0xb7))
        track, location = splice.qualified_children(raw, position, (0xf7, 0xf1))
        old = ebml.unsigned(raw, location)
        demand((when.code, position.code, track.code, location.code) == (0xb3, 0xb7, 0xf7, 0xf1)
               and types.get(old) == splice.CLUSTER and ebml.unsigned(raw, track) == 1,
               'Caffeine VP8 cue does not point to the witnessed video track and cluster')
        ebml.overwrite_unsigned(output, cue.start, location, placements[old].segment_position)
    return bytes(output)


def replace(raw, record, donor, output, *, width, height, rate):
    head, segment = ebml.elements(raw, 0, len(raw))
    demand((head.code, segment.code) == (0x1a45dfa3, splice.SEGMENT),
           'Unrecognized Caffeine VP8 Segment')
    allowed = (splice.SEEK_HEAD, 0xec, 0x1549a966, 0x1654ae6b, 0x1254c367, splice.CLUSTER, splice.CUES)
    children = splice.qualified_children(raw, segment, allowed)
    last, = [item for item in reversed(children) if item.code == splice.CLUSTER][:1]
    blocks = splice.qualified_children(raw, last, (0xe7, 0xa3))
    frame = blocks[-1]
    track, flag_at = ebml.vint(raw, frame.body, frame.end)
    picture_at = flag_at + 3
    digest = sha256(raw[picture_at:frame.end]).hexdigest()
    demand(frame.code == 0xa3 and track == 1 and frame.body == int(record['pos'])
           and raw[flag_at + 2] in (0, 0x80) and frame.end - picture_at == int(record['size'])
           and digest == record['data_hash'].split(':', 1)[1],
           'The prepared change does not match the final opaque Caffeine block')
    data = bytearray(raw)
    data[flag_at + 2] |= 0x80
    data = bytes(data)
    payload = single_picture(donor, width, height, rate)
    encoded, relocated, found = splice.rebuilt_cluster(data, last, {frame.body: (record, payload)})
    demand(found == {frame.body}, 'The exact Caffeine VP8 tail block could not be replaced')
    placements, types = {}, {}
    cursor = 0
    for element in children:
        original = element.start - segment.body
        is_last = element.start == last.start
        placements[original] = splice.Placement(cursor, relocated if is_last else None)
        types[original] = element.code
        cursor += len(encoded) if is_last else element.end - element.start
    output.write(data[:segment.size_start])
    output.write(ebml.size_bytes(cursor, segment.body - segment.size_start))
    for element in children:
        if element.start == last.start:
            output.write(encoded)
        elif element.code == splice.SEEK_HEAD:
            output.write(splice.rebuilt_seek_head(data, element, placements, types))
        elif element.code == splice.CUES:
            output.write(shorten_cues(data, element, placements, types))
        else:
            output.write(data[element.start:element.end])
    demand(output.tell() == segment.body + cursor, 'The rebuilt Caffeine VP8 Segment is truncated')
