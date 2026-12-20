# SPDX-License-Identifier: GPL-3.0-only
"""Bounded EBML/WebM primitives used by prepared movie validation."""
from dataclasses import dataclass
from struct import unpack

EBML, SEGMENT, SEEK, INFO, TRACKS = 0x1A45DFA3, 0x18538067, 0x114D9B74, 0x1549A966, 0x1654AE6B
CLUSTER, CUES, TAGS, VOID = 0x1F43B675, 0x1C53BB6B, 0x1254C367, 0xEC
MAX_FILE = 250_000_000
MAX_BLOCK = 8_000_004


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_exact(stream, size):
    data = stream.read(size)
    require(len(data) == size, "Truncated WebM data")
    return data


def vint(stream, limit, *, identity=False):
    require(stream.tell() < limit, "WebM VINT crosses its enclosing extent")
    first = read_exact(stream, 1)[0]
    width = 9 - first.bit_length()
    require(width <= (4 if identity else 8) and stream.tell() + width - 1 <= limit, "Invalid WebM VINT")
    value = int.from_bytes(bytes([first]) + read_exact(stream, width - 1), "big")
    if not identity:
        maximum = (1 << (7 * width)) - 1
        value &= maximum
        require(value != maximum, "WebM unknown lengths are outside the supported subset")
    return value


@dataclass(frozen=True)
class Element:
    key: int
    start: int
    data_start: int
    end: int


def elements(stream, start, end, limit):
    for _ in range(limit):
        if start == end:
            return
        stream.seek(start)
        key = vint(stream, end, identity=True)
        size = vint(stream, end)
        data_start = stream.tell()
        stop = data_start + size
        require(stop <= end, "WebM element crosses its enclosing extent")
        yield Element(key, start, data_start, stop)
        start = stop
    require(start == end, "Too many WebM elements")


def fields(stream, parent, required, optional=()):
    expected = set(required) | set(optional)
    result = {}
    for item in elements(stream, parent.data_start, parent.end, len(expected)):
        require(item.key in expected and item.key not in result, f"Unexpected WebM element {item.key:#x}")
        result[item.key] = item
    require(set(required) <= result.keys(), "Missing required WebM field")
    return result


def raw(stream, item, maximum=8):
    size = item.end - item.data_start
    require(0 < size <= maximum, f"Unexpected WebM field width for {item.key:#x}")
    stream.seek(item.data_start)
    return read_exact(stream, size)


def unsigned(stream, item):
    return int.from_bytes(raw(stream, item), "big")


def floating(stream, item):
    value = raw(stream, item)
    require(len(value) in {4, 8}, "Invalid WebM floating-point length")
    return unpack(">f" if len(value) == 4 else ">d", value)[0]


def seek_index(stream, seek, top, segment_start):
    found = {}
    for entry in elements(stream, seek.data_start, seek.end, 4):
        require(entry.key == 0x4DBB, "Unexpected WebM seek entry")
        data = fields(stream, entry, {0x53AB, 0x53AC})
        key = int.from_bytes(raw(stream, data[0x53AB], 4), "big")
        require(key not in found, "Repeated WebM seek entry")
        found[key] = unsigned(stream, data[0x53AC])
    require(found == {key: top[key].start - segment_start for key in (INFO, TRACKS, TAGS, CUES)},
            "WebM seek index does not point to the recorded elements")


def check_cues(stream, cues, keyframes):
    found = {}
    previous_pts = -1
    for cue in elements(stream, cues.data_start, cues.end, 150):
        require(cue.key == 0xBB, "Unexpected WebM cue")
        data = fields(stream, cue, {0xB3, 0xB7})
        pts = unsigned(stream, data[0xB3])
        track = fields(stream, data[0xB7], {0xF7, 0xF1, 0xF0}, {0x5378})
        require(unsigned(stream, track[0xF7]) == 1 and pts > previous_pts, "Unexpected WebM cue track or time")
        previous_pts = pts
        found[pts] = tuple(unsigned(stream, track[k]) for k in (0xF1, 0xF0))
        if 0x5378 in track:
            require(pts in keyframes and unsigned(stream, track[0x5378]) == keyframes[pts][2],
                    "WebM cue has an invalid block number")
    require(found == {pts: position[:2] for pts, position in keyframes.items()}, "WebM cues do not identify all original keyframes")


@dataclass(frozen=True)
class Packet:
    track: int
    pts: int
    flags: int
    payload: bytes


