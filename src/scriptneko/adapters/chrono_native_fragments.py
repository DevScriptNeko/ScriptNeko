# SPDX-License-Identifier: GPL-3.0-only
"""Map the qualified Chrono ASF packet extents onto complete native media objects."""

from dataclasses import dataclass
from hashlib import sha256
from struct import error as StructError, unpack_from

from scriptneko.adapters.game_patch_seven_days_asf import DATA, HEADER, PROPERTIES, object_at, objects
from scriptneko.sdk import GameAssetError

from .chrono_media_contract import require


PACKET_BYTES = 20_465
STREAMS = (1, 2)
MAX_PACKET_COUNT = 60_000


@dataclass(frozen=True, slots=True)
class MediaObject:
    sequence: int
    timestamp: int
    keyframe: bool
    size: int
    digest: str
    extents: tuple


def data_header(source, size):
    first = source.read(30)
    kind, head_size = object_at(first, 0, size)
    require(kind == HEADER and 30 <= head_size <= 65_536, 'Invalid native Chrono ASF header')
    header = first + source.read(head_size - len(first))
    properties = [(start, end) for kind, start, end in objects(header, 30, head_size) if kind == PROPERTIES]
    require(len(properties) == 1 and properties[0][1] - properties[0][0] == 104, 'Invalid native Chrono ASF properties')
    start, _ = properties[0]
    count, = unpack_from('<Q', header, start + 56)
    preroll, = unpack_from('<Q', header, start + 80)
    require(0 < count <= MAX_PACKET_COUNT and unpack_from('<III', header, start + 88) == (2, PACKET_BYTES, PACKET_BYTES),
            'Invalid native Chrono ASF packet layout')
    prefix = source.read(50)
    kind, length = object_at(prefix, 0, size - head_size)
    require(kind == DATA and length == 50 + count * PACKET_BYTES and len(prefix) == 50
            and prefix[48:50] == b'\x01\x01' and unpack_from('<Q', prefix, 40)[0] == count,
            'Invalid native Chrono ASF data object')
    return count, preroll


def payloads(packet):
    require(len(packet) == PACKET_BYTES and packet[:3] == b'\x82\0\0', 'Invalid Chrono ASF packet prefix')
    flags, fields = packet[3:5]
    require(fields == 0x5D and flags in (0, 1, 8, 9, 16, 17), 'Unsupported Chrono ASF packet flags')
    padding_size = flags >> 3
    cursor = 5 + padding_size + 6
    limit = len(packet) - int.from_bytes(packet[5:5 + padding_size], 'little')
    multiple = bool(flags & 1)
    count = 1
    if multiple:
        descriptor = packet[cursor]
        count = descriptor & 63
        require(descriptor >> 6 == 2 and count, 'Unsupported Chrono ASF payload lengths')
        cursor += 1
    for _ in range(count):
        require(cursor + 15 <= limit, 'Truncated Chrono ASF payload header')
        stream, sequence, logical, replicated, total, pts = unpack_from('<BBIBII', packet, cursor)
        keyframe = bool(stream & 0x80)
        stream &= 0x7F
        require(stream in STREAMS and replicated in (8, 10, 16, 18) and 0 < total < 512 * 1024,
                'Unsupported Chrono ASF media object')
        cursor += 7 + replicated
        if multiple:
            require(cursor + 2 <= limit, 'Truncated Chrono ASF payload length')
            count_bytes, = unpack_from('<H', packet, cursor)
            cursor += 2
        else:
            count_bytes = limit - cursor
        require(0 < count_bytes <= limit - cursor and logical + count_bytes <= total, 'Invalid Chrono ASF payload extent')
        yield stream, (sequence, pts, keyframe, total), logical, cursor, count_bytes
        cursor += count_bytes
    require(cursor == limit and not any(packet[limit:]), 'Invalid Chrono ASF packet padding')


def inspect(path, checkpoint):
    streams = {number: [] for number in STREAMS}
    open_objects = {}
    try:
        with path.open('rb') as source:
            count, preroll = data_header(source, path.stat().st_size)
            for number in range(count):
                if number % 128 == 0:
                    checkpoint()
                base = source.tell()
                packet = source.read(PACKET_BYTES)
                for stream, identity, logical, physical, length in payloads(packet):
                    sequence, _, _, total = identity
                    ready = streams[stream]
                    if not logical:
                        require(stream not in open_objects and (not ready or sequence == (ready[-1].sequence + 1) % 256),
                                'Unexpected Chrono ASF media object ordering')
                        open_objects[stream] = identity, sha256(), [], 0
                    actual, digest, fragments, expected = open_objects.get(stream, (None, None, None, -1))
                    require(actual == identity and logical == expected, 'Discontinuous Chrono ASF payload fragments')
                    fragments.append((base + physical, length))
                    digest.update(packet[physical:physical + length])
                    end = logical + length
                    if end == total:
                        ready.append(MediaObject(*identity, digest.hexdigest(), tuple(fragments)))
                        del open_objects[stream]
                    else:
                        open_objects[stream] = identity, digest, fragments, end
    except (OSError, StructError) as error:
        raise GameAssetError('invalid', 'Truncated native Chrono ASF packet layout') from error
    require(not open_objects and all(streams.values()), 'Unfinished Chrono ASF media objects')
    return streams, preroll


def matched_fragments(source, target):
    require((source.size, source.digest) == (target.size, target.digest),
            'Prepared Chrono movie changes a required stock media object')
    left, right = iter(source.extents), iter(target.extents)
    original, remaining_original = next(left)
    prepared, remaining_prepared = next(right)
    offset = 0
    while offset < source.size:
        length = min(remaining_original, remaining_prepared)
        yield original, prepared, length
        original += length
        prepared += length
        remaining_original -= length
        remaining_prepared -= length
        offset += length
        if offset < source.size:
            if not remaining_original:
                original, remaining_original = next(left)
            if not remaining_prepared:
                prepared, remaining_prepared = next(right)


def stock_ranges(stock, prepared, source_offset, target_offset, scope, checkpoint):
    before, stock_preroll = inspect(stock, checkpoint)
    after, prepared_preroll = inspect(prepared, checkpoint)
    start, stop = scope
    for stream in STREAMS:
        require(len(before[stream]) == len(after[stream]), 'Prepared Chrono movie changes its media object count')
        for index, (left, right) in enumerate(zip(before[stream], after[stream], strict=True)):
            require(left.timestamp - stock_preroll == right.timestamp - prepared_preroll,
                    'Prepared Chrono movie changes its native media clocks')
            if stream == 2 and start <= index < stop:
                continue
            yield from ((source_offset + first, target_offset + second, length)
                        for first, second, length in matched_fragments(left, right))


def coalesced(segments):
    merged = []
    for source, target, length in sorted(segments, key=lambda segment: segment[1]):
        if merged:
            previous_source, previous_target, previous_length = merged[-1]
            require(previous_target + previous_length <= target, 'Overlapping Chrono stock-copy extents')
            if (previous_source + previous_length, previous_target + previous_length) == (source, target):
                merged[-1] = previous_source, previous_target, previous_length + length
                continue
        merged.append((source, target, length))
    return tuple(merged)
