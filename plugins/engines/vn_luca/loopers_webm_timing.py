# SPDX-License-Identifier: GPL-3.0-only
"""Read the bounded, single-track WebM subset used in LOOPERS MVT assets.

EBML lengths and block fields follow RFC 8794 and RFC 9559. This reader
compares container structure and packet timestamps without decoding VP8/VP9.
"""
from dataclasses import dataclass
from struct import unpack


EBML, SEGMENT = 0x1A45DFA3, 0x18538067
INFO, TRACKS, CLUSTER = 0x1549A966, 0x1654AE6B, 0x1F43B675
TRACK, VIDEO, TIMESTAMP, SIMPLE_BLOCK = 0xAE, 0xE0, 0xE7, 0xA3
MAX_PACKET_COUNT = 10_000
MAX_ELEMENTS = 12_000
ALLOWED_TOP = {0x114D9B74, 0xEC, INFO, TRACKS, CLUSTER, 0x1254C367, 0x1C53BB6B}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def vint(data, pos, end, *, identity=False):
    require(pos < end and data[pos] != 0, "Truncated or invalid EBML VINT")
    width = 9 - data[pos].bit_length()
    require(width <= (4 if identity else 8) and pos + width <= end, "EBML VINT exceeds enclosing element")
    following = pos + width
    value = int.from_bytes(data[pos:following], "big")
    if not identity:
        mask = (1 << (7 * width)) - 1
        value &= mask
        require(value != mask, "Unknown lengths are outside the admitted WebM subset")
    return value, following


def elements(data, start, stop):
    for _ in range(MAX_ELEMENTS):
        if start == stop:
            return
        tag, start = vint(data, start, stop, identity=True)
        length, start = vint(data, start, stop)
        end = start + length
        require(end <= stop, "WebM element exceeds its enclosing extent")
        yield tag, start, end
        start = end
    raise ValueError("Too many WebM elements")


def children(data, extent):
    start, stop = extent
    result = {}
    for tag, pos, end in elements(data, start, stop):
        if tag in {0xEC, 0xBF}:
            continue
        require(tag not in result, "Repeated WebM metadata element")
        result[tag] = (pos, end)
    return result


def raw(data, fields, tag, default=None):
    extent = fields.get(tag)
    if extent is None:
        require(default is not None, f"Missing WebM field {tag:x}")
        return default
    start, stop = extent
    require(0 < stop - start <= 32, "Unexpected WebM scalar length")
    return bytes(data[start:stop])


def integer(data, fields, tag, default=None):
    value = raw(data, fields, tag, default)
    require(len(value) <= 8, "Unexpected WebM integer length")
    return int.from_bytes(value, "big")


@dataclass(frozen=True)
class Timing:
    codec: bytes
    dimensions: tuple[int, int]
    timestamp_scale: int
    default_duration: int
    segment_duration: float
    timestamps: tuple[int, ...]


def webm_timing(payload):
    data = memoryview(payload)
    require(4 < len(data) <= 64 * 1024**2, "WebM stream exceeds local native byte range")
    header, segment = tuple(elements(data, 0, len(data)))
    require(header[0] == EBML and segment[0] == SEGMENT, "Expected one EBML header and one WebM segment")
    require(raw(data, children(data, header[1:]), 0x4282) == b"webm", "MVT requires the WebM DocType")
    metadata, clusters = {}, []
    for tag, start, stop in elements(data, *segment[1:]):
        require(tag in ALLOWED_TOP, "Unexpected WebM segment element")
        if tag == CLUSTER:
            clusters.append((start, stop))
        elif tag in {INFO, TRACKS}:
            require(tag not in metadata, "Repeated WebM segment metadata")
            metadata[tag] = (start, stop)
    require(set(metadata) == {INFO, TRACKS} and clusters, "Incomplete WebM segment")
    info = children(data, metadata[INFO])
    scale = integer(data, info, 0x2AD7B1, b"\x0f\x42\x40")
    duration = raw(data, info, 0x4489)
    require(len(duration) in (4, 8), "Invalid WebM duration")
    total, = unpack(">f" if len(duration) == 4 else ">d", duration)
    require(0 < total < 600_000 and scale == 1_000_000, "Unexpected native WebM duration or timestamp scale")

    tracks = children(data, metadata[TRACKS])
    require(set(tracks) == {TRACK}, "Expected one native video track")
    fields = children(data, tracks[TRACK])
    require(integer(data, fields, 0x83) == 1 and 0x6D80 not in fields and 0xA2 not in fields,
            "Unsupported native track type or content encoding")
    codec = raw(data, fields, 0x86)
    require(codec in (b"V_VP8", b"V_VP9"), "Unexpected native WebM codec")
    track_id = integer(data, fields, 0xD7)
    cadence = integer(data, fields, 0x23E383)
    require(0 < track_id <= 127 and 0 < cadence <= 1_000_000_000, "Unexpected track ID or frame duration")
    video = children(data, fields[VIDEO])
    shape = tuple(integer(data, video, tag) for tag in (0xB0, 0xBA))
    require(all(0 < n <= 8192 for n in shape), "Native WebM dimensions exceed the local bounds")

    timestamps = []
    for start, stop in clusters:
        base = None
        for tag, pos, end in elements(data, start, stop):
            if tag == TIMESTAMP:
                require(base is None and 0 < end - pos <= 8, "Unexpected cluster timing element")
                base = int.from_bytes(data[pos:end], "big")
                continue
            if tag in {0xEC, 0xBF}:
                continue
            require(tag == SIMPLE_BLOCK and base is not None, "Unexpected native cluster block")
            number, position = vint(data, pos, end)
            require(number == track_id and position + 3 < end and data[position+2] & 0x06 == 0,
                    "Unsupported track, lacing or empty block")
            stamp = base + int.from_bytes(data[position:position+2], "big", signed=True)
            require((not timestamps or stamp > timestamps[-1]) and len(timestamps) < MAX_PACKET_COUNT,
                    "Packet timestamps are not strictly ordered")
            timestamps.append(stamp)
    require(bool(timestamps) and 0 <= timestamps[0] <= timestamps[-1] < total, "Missing or invalid native frames")
    return Timing(codec, shape, scale, cadence, total, tuple(timestamps))
