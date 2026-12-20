# SPDX-License-Identifier: GPL-3.0-only
"""Exact-extent writing for the pinned Cinderella VP8 cluster layout."""
from struct import unpack

from .game_patch_cinderella_webm import CinderellaOpening, VIDEO_PACKETS
from .game_patch_webm import elements, fields, read_exact, require, unsigned

CLUSTER_LIMIT = 8 * 1024**2
COPY_CHUNK = 1024**2


def extent(value, width=None):
    widths = range(1, 9) if width is None else (width,)
    for count in widths:
        if 0 <= value < (1 << (7 * count)) - 1:
            return (value | (1 << (7 * count))).to_bytes(count, 'big')
    raise ValueError('Invalid EBML extent')


def padding(size):
    if size == 0:
        return b''
    for width in range(1, 9):
        data_size = size - 1 - width
        if 0 <= data_size < (1 << (7 * width)) - 1:
            return b'\xec' + extent(data_size, width) + bytes(data_size)
    raise ValueError('The VP8 edit cannot fit the original Cluster extent')


def copy_span(source, begin, end, destination, checkpoint):
    source.seek(begin)
    while begin < end:
        checkpoint()
        block = read_exact(source, min(COPY_CHUNK, end-begin))
        require(destination.write(block) == len(block), 'Could not write the movie output')
        begin += len(block)


def check_stock_cues(movie):
    cluster_offsets = {cluster.start-movie.segment_start for cluster in movie.clusters}
    for cue in elements(movie.stream, movie.cues.data_start, movie.cues.end, 150):
        require(cue.key == 0xBB, 'Unsupported original cue structure')
        data = fields(movie.stream, cue, {0xB3, 0xB7})
        track = fields(movie.stream, data[0xB7], {0xF7, 0xF1}, {0x5387})
        require(unsigned(movie.stream, track[0xF7]) == 1
                and unsigned(movie.stream, track[0xF1]) in cluster_offsets,
                'Original movie cue has no stable Cluster address')
        require(0x5387 not in track or 0 < unsigned(movie.stream, track[0x5387]) <= 12000,
                'Unsupported legacy cue block ordinal')


def write_same_extent_movie(source, prepared, destination, checkpoint):
    """Use confirmed video bodies while keeping all native layout and audio bytes."""
    stock = CinderellaOpening(source, checkpoint, pinned_stock=True)
    proposed = CinderellaOpening(prepared, checkpoint)
    check_stock_cues(stock)
    packets = iter(proposed.packets(1))
    previous = 0
    frames = 0
    changed = []
    for cluster in stock.clusters:
        checkpoint()
        require(0 < cluster.end-cluster.data_start <= CLUSTER_LIMIT, 'Unsupported bounded Cluster size')
        output = []
        start = cluster.data_start
        modified = False
        for member in elements(source, cluster.data_start, cluster.end, 12000):
            require(member.key in {0xE7, 0xA3}, 'Unsupported original Cluster integrity or block field')
            if member.key != 0xA3:
                continue
            source.seek(member.data_start)
            block_header = read_exact(source, 4)
            track, _, _ = unpack('>BhB', block_header)
            if track != 0x81:
                continue
            candidate = next(packets, None)
            require(candidate is not None, 'Prepared video ended before the original packet count')
            frames += 1
            native = read_exact(source, member.end-member.data_start-4)
            if candidate.payload == native:
                continue
            modified = True
            source.seek(start)
            output.append(read_exact(source, member.start-start))
            output.append(b'\xa3' + extent(len(candidate.payload)+4) + block_header + candidate.payload)
            start = member.end
        if not modified:
            continue
        source.seek(start)
        output.append(read_exact(source, cluster.end-start))
        body = b''.join(output)
        available = cluster.end-cluster.data_start-len(body)
        body += padding(available)
        require(len(body)==cluster.end-cluster.data_start, 'Movie Cluster extent changed')
        copy_span(source, previous, cluster.data_start, destination, checkpoint)
        require(destination.write(body)==len(body), 'Could not write the sparse Cluster')
        previous = cluster.end
        changed.append((cluster.data_start, cluster.end))
    require(frames == VIDEO_PACKETS and next(packets, None) is None and changed,
            'Unexpected prepared packet count or empty title edit')
    source.seek(0, 2)
    size = source.tell()
    copy_span(source, previous, size, destination, checkpoint)
    require(destination.tell() == size, 'Prepared movie does not retain the original byte extent')
    return tuple(changed)
