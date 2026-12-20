# SPDX-License-Identifier: GPL-3.0-only
"""Bounded native ASF/WMV3 validation before accepting Chrono prepared media."""

from scriptneko.adapters.game_patch_root_letter_wmv import packet_trace
from scriptneko.adapters.game_patch_seven_days_asf import playback_duration
from scriptneko.adapters.game_patch_seven_days_guard import decoded_presentation_clock, split

from .chrono_media_contract import require


TOOLS = (
    ('SCRIPTNEKO_CHRONO_FFPROBE', '54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c'),
    ('SCRIPTNEKO_CHRONO_FFMPEG', '1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'),
)
MAX_DURATION = 420 * 10_000_000
MAX_PICTURE_PACKETS = 16_000


def validate(stock, candidate, work, tools, scope, checkpoint, *, dimensions=None):
    duration = playback_duration(stock)
    require(0 < duration <= MAX_DURATION and playback_duration(candidate) == duration,
            'Prepared Chrono movie changes native playback duration')
    probe, decoder = tools
    reference, before = split(*packet_trace(probe, stock, work / 'stock.json', checkpoint))
    result, after = split(*packet_trace(probe, candidate, work / 'prepared.json', checkpoint))
    video = reference['video']
    require(reference == result and video['codec_name'] == 'wmv3'
            and (dimensions is None or (video['width'], video['height']) == dimensions)
            and reference['audio']['codec_name'] == 'wmapro' and before['audio'] == after['audio'],
            'Prepared Chrono movie changes native stream parameters or sound')

    baseline, revised = before['video'], after['video']
    start, stop = scope
    require(0 <= start < stop < len(baseline) == len(revised) <= MAX_PICTURE_PACKETS,
            'Prepared Chrono movie changes the native frame count')
    require(all('K' in rows[index]['flags'] for rows in (baseline, revised) for index in scope),
            'Prepared Chrono movie changes its closed picture group boundaries')
    unchanged_fields = ('pts', 'dts', 'duration')
    clocks = []
    edits = 0
    for index, (original, supplied) in enumerate(zip(baseline, revised, strict=True)):
        pts = original.get('pts')
        require(type(pts) is int and pts == original.get('dts') and (not clocks or clocks[-1] < pts)
                and all(original.get(field) == supplied.get(field) for field in unchanged_fields)
                and (start <= index < stop or original == supplied),
                'Prepared Chrono movie changes timing or a picture outside its approved group')
        clocks.append(pts)
        edits += original.get('data_hash') != supplied.get('data_hash')
    require(edits, 'Prepared Chrono movie has no edited picture packet')
    decoded = decoded_presentation_clock(decoder, candidate, work / 'frames.log', checkpoint)
    require(decoded == clocks, 'Prepared Chrono movie changes the decoded frame timeline')
    return dict(duration_100ns=duration, decoded_frames=len(decoded), identical_audio_packets=len(after['audio']),
                edited_picture_packets=edits)
