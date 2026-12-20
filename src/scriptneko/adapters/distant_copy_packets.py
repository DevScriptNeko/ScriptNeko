# SPDX-License-Identifier: GPL-3.0-only
"""Translate checked Distant WebM packet positions into native archive extents."""

from .game_patch_kanon_openings import packet_extent
from .game_patch_sound_drop_core import require
from .game_patch_sound_drop_guard import probe
from . import game_patch_webm as webm


TRACK_ENTRY, TRACK_NUMBER, CODEC_PRIVATE = 0xAE, 0xD7, 0x63A2


def codec_headers(path):
    with path.open('rb') as source:
        _, segment = webm.elements(source, 0, path.stat().st_size, 2)
        tracks, = (item for item in webm.elements(source, segment.data_start, segment.end, 10000)
                   if item.key == webm.TRACKS)
        headers = {}
        for item in webm.elements(source, tracks.data_start, tracks.end, 8):
            require(item.key == TRACK_ENTRY, 'Unexpected Distant WebM track entry')
            children = list(webm.elements(source, item.data_start, item.end, 64))
            number, = (child for child in children if child.key == TRACK_NUMBER)
            private = [child for child in children if child.key == CODEC_PRIVATE]
            track_no = webm.unsigned(source, number)
            require(track_no in (1, 2) and track_no not in headers and len(private) <= 1,
                    'Unexpected Distant WebM codec initialization shape')
            headers[track_no] = (private[0].data_start, webm.raw(source, private[0], 8192)) if private else None
        require(set(headers) == {1, 2} and headers[1] is None and headers[2] is not None,
                'Distant WebM audio initialization did not match its known native shape')
        return headers[2]


def codec_header_extent(original, prepared):
    source, original_header = codec_headers(original)
    target, revised_header = codec_headers(prepared)
    require(original_header == revised_header, 'Distant stock audio initialization bytes changed')
    return source, target, len(original_header)


def extents(original, prepared, facts, room, binaries, checkpoint):
    fields = 'packet=stream_index,pos,size,data_hash'
    old, new = [probe(path, room, binaries, checkpoint, ('-show_entries', fields),
                      maximum=8*1024**2)['packets'] for path in (original, prepared)]
    streams = [(tuple(item for item in old if item['stream_index'] == index),
                tuple(item for item in new if item['stream_index'] == index)) for index in (0, 1)]
    need = (facts['frames'], facts['exact_audio_packets'])
    require(sum(map(len, (streams[0][0], streams[1][0]))) == len(old) and
            sum(map(len, (streams[0][1], streams[1][1]))) == len(new),
            'Unexpected Distant movie track in exact stock interval plan')
    start, end = (facts[name] for name in ('authorized_packet_gop_start', 'authorized_packet_gop_end'))
    copied = [codec_header_extent(original, prepared)]
    with original.open('rb') as left, prepared.open('rb') as right:
        for index, (before, after) in enumerate(streams):
            require(len(before) == len(after) == need[index], 'Distant exact stock packet count changed')
            for ordinal, (a, b) in enumerate(zip(before, after, strict=True)):
                checkpoint()
                same = (a['size'], a['data_hash']) == (b['size'], b['data_hash'])
                require(same or index == 0 and start <= ordinal < end,
                        'Distant stock audio or exterior video payload changed')
                if same:
                    source, size = packet_extent(left, a)
                    target, other_size = packet_extent(right, b)
                    require(size == other_size, 'Distant exact stock packet size changed')
                    copied.append((source, target, size))
    ordered = tuple(sorted(copied, key=lambda row: row[1]))
    require(all(a[1] + a[2] <= b[1] for a, b in zip(ordered, ordered[1:])),
            'Distant exact stock target packet ranges overlap')
    return ordered
