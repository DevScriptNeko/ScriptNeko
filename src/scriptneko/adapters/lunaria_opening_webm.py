# SPDX-License-Identifier: GPL-3.0-only
"""Read only the pinned loose LUNARiA WebM subset, per RFC 8794 and RFC 9559."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
from struct import unpack


OPENINGS = {
    "files/movie/1stop.webm": ("1a5d2fc19be34fe404ec367a28a6b884dadc6b0173e4f7b7e1484200d181e55b", 3811, 9792),
    "files/movie/2ndop.webm": ("81fa1d2df2ef6f2bee7094dae6ffb5a06958d5e07310c787de10eaa294520599", 3711, 8714),
}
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


def track_headers(stream, tracks):
    entries = list(elements(stream, tracks.data_start, tracks.end, 2))
    require([item.key for item in entries] == [0xAE, 0xAE], "Expected exactly two WebM TrackEntry elements")
    video, audio = entries
    shared = {0xD7, 0x73C5, 0x9C, 0x86, 0x83}
    v = fields(stream, video, shared | {0x23E383, 0xE0}, {0x22B59C, 0x88})
    a = fields(stream, audio, shared | {0xE1, 0x63A2}, {0x22B59C})
    require([(unsigned(stream, fields_[0xD7]), unsigned(stream, fields_[0x83]),
              unsigned(stream, fields_[0x9C]), raw(stream, fields_[0x86])) for fields_ in (v, a)]
            == [(1, 1, 0, b"V_VP9"), (2, 2, 0, b"A_VORBIS")], "Expected original unlaced VP9 and Vorbis tracks")
    require(unsigned(stream, v[0x23E383]) == 33_333_333, "Expected native 30 fps default duration")
    require(0x88 not in v or unsigned(stream, v[0x88]) in (0, 1), "Invalid VP9 FlagDefault")
    for track in (v, a):
        require(0x22B59C not in track or raw(stream, track[0x22B59C], 3) == b"und", "Unexpected WebM track language")
    picture = fields(stream, v[0xE0], {0xB0, 0xBA}, {0x9A, 0x54B0, 0x54BA, 0x55B0})
    require(tuple(unsigned(stream, picture[key]) for key in (0xB0, 0xBA)) == (1920, 1080)
            and (0x9A not in picture or unsigned(stream, picture[0x9A]) == 2),
            "Unexpected VP9 display geometry or field order")
    for key, dimension in ((0x54B0, 1920), (0x54BA, 1080)):
        require(key not in picture or unsigned(stream, picture[key]) == dimension, "Unexpected display scaling")
    if 0x55B0 in picture:
        colour = fields(stream, picture[0x55B0], {0x55B9})
        require(unsigned(stream, colour[0x55B9]) == 1, "Unexpected VP9 colour range")
    sound = fields(stream, a[0xE1], {0x9F, 0xB5, 0x6264})
    require((unsigned(stream, sound[0x9F]), floating(stream, sound[0xB5]), unsigned(stream, sound[0x6264]))
            == (2, 48000, 32), "Unexpected Vorbis sample layout")
    return raw(stream, a[0x63A2], 4096)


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


class Opening:
    def __init__(self, stream, checkpoint, *, max_file=MAX_FILE):
        stream.seek(0, 2)
        self.size = stream.tell()
        require(0 < self.size <= max_file, "LUNARiA WebM exceeds the admitted size")
        self.stream, self.checkpoint = stream, checkpoint
        roots = list(elements(stream, 0, self.size, 2))
        require([item.key for item in roots] == [EBML, SEGMENT], "Expected an EBML header and one WebM Segment")
        header, segment = roots
        data = fields(stream, header, {0x4286, 0x42F7, 0x42F2, 0x42F3, 0x4282, 0x4287, 0x4285})
        require(raw(stream, data[0x4282], 4) == b"webm" and
                tuple(unsigned(stream, data[key]) for key in (0x4286, 0x42F7, 0x42F2, 0x42F3, 0x4287, 0x4285))
                == (1, 1, 4, 8, 2, 2), "Unexpected EBML WebM versions")
        top = {}
        self.clusters = []
        self.segment_start = segment.data_start
        for item in elements(stream, segment.data_start, segment.end, 512):
            if item.key == CLUSTER:
                self.clusters.append(item)
            elif item.key != VOID:
                require(item.key in {SEEK, INFO, TRACKS, TAGS, CUES} and item.key not in top, "Unexpected WebM Segment element")
                top[item.key] = item
        require(set(top) == {SEEK, INFO, TRACKS, TAGS, CUES} and self.clusters, "Missing WebM tracks or seek tables")
        require(top[INFO].start < top[TRACKS].start < self.clusters[0].start < top[CUES].start
                and self.clusters[-1].end <= top[CUES].start, "Unexpected WebM Segment order")
        seek_index(stream, top[SEEK], top, self.segment_start)
        info = fields(stream, top[INFO], {0x2AD7B1, 0x4489, 0x4D80, 0x5741})
        require(unsigned(stream, info[0x2AD7B1]) == 1_000_000, "Expected WebM timestamps in milliseconds")
        self.duration = floating(stream, info[0x4489])
        require(0 < self.duration < 140_000, "Unexpected WebM Segment Duration")
        self.codec_private = track_headers(stream, top[TRACKS])
        self.cues = top[CUES]

    def packets(self):
        keyframes = {}
        previous = [-1, -1, -1]
        previous_base = -1
        for cluster in self.clusters:
            self.checkpoint()
            entries = elements(self.stream, cluster.data_start, cluster.end, 25_000)
            time = next(entries, None)
            require(time is not None and time.key == 0xE7, "WebM Cluster is missing its timestamp")
            base = unsigned(self.stream, time)
            require(previous_base <= base < self.duration, "Unexpected WebM Cluster timestamp")
            previous_base = base
            for index, block in enumerate(entries, 1):
                size = block.end - block.data_start
                require(block.key == 0xA3 and 5 <= size <= MAX_BLOCK, "Unsupported WebM block")
                self.stream.seek(block.data_start)
                track, offset, flags = unpack(">BhB", read_exact(self.stream, 4))
                require((track, flags) in {(0x81, 0), (0x81, 128), (0x82, 128)}, "Unsupported track or laced WebM packet")
                track -= 128
                pts = base + offset
                require(previous[track] < pts < self.duration, "Invalid WebM packet timestamp")
                previous[track] = pts
                payload = read_exact(self.stream, size - 4)
                if track == 1:
                    check_vp9(payload, flags == 128)
                    if flags == 128:
                        keyframes[pts] = cluster.start - self.segment_start, block.start - cluster.data_start, index
                yield Packet(track, pts, flags, payload)
        check_cues(self.stream, self.cues, keyframes)


def check_vp9(payload, keyframe):
    prefix = payload[0]
    require(prefix & 0xF0 == 0x80, "Expected VP9 profile 0 packet header")
    require(keyframe == (prefix & 0x0C == 0), "VP9 keyframe flag disagrees with the bitstream")
    if keyframe:
        require(len(payload) >= 9 and prefix & 2 and payload[1:4] == b"\x49\x83\x42",
                "VP9 keyframe is missing its visible frame or sync marker")
        size = int.from_bytes(payload[4:9], "big")
        require(size >> 37 != 7 and (size >> 36 & 1) == 0 and
                (size >> 20 & 0xFFFF) == 1919 and (size >> 4 & 0xFFFF) == 1079,
                "Unexpected VP9 keyframe size or colour range")


def verify_prepared_opening(source, prepared, relative_path, changed_gop_starts, checkpoint=lambda: None, *, exact=True, prepared_max_file=MAX_FILE):
    """Admit one exact title path and nonempty list of touched original video packet indices."""
    require(isinstance(relative_path, str) and relative_path in OPENINGS, "Unsupported LUNARiA movie path")
    pin, video_count, audio_count = OPENINGS[relative_path]
    require(type(changed_gop_starts) in (list, tuple) and 0 < len(changed_gop_starts) <= 150,
            "Declare the changed GOP start packet indices")
    require(all(type(i) is int and 0 <= i < video_count for i in changed_gop_starts), "Invalid GOP start index")
    declared = set(changed_gop_starts)
    require(len(declared) == len(changed_gop_starts), "Repeated GOP start index")
    original = Opening(source, checkpoint)
    candidate = Opening(prepared, checkpoint, max_file=prepared_max_file)
    source.seek(0)
    source_hash = sha256()
    for block in iter(lambda: source.read(1024 * 1024), b""):
        checkpoint()
        source_hash.update(block)
    require(source_hash.hexdigest() == pin, "Select the original WebM for the exact LUNARiA edition")
    require(original.duration == candidate.duration and original.codec_private == candidate.codec_private,
            "Prepared WebM changes Segment Duration or Vorbis CodecPrivate")
    video_index, audio_packets = 0, 0
    changed = set()
    active_gop = None
    for before, after in zip_longest(original.packets(), candidate.packets()):
        require(before is not None and after is not None, "Prepared WebM changes the packet count")
        require((before.track, before.pts, before.flags) == (after.track, after.pts, after.flags),
                "Prepared WebM changes a packet timestamp, flags or order")
        if before.track == 2:
            audio_packets += 1
            require(before.payload == after.payload, "Prepared WebM changes an original Vorbis packet")
        else:
            if before.flags == 128:
                active_gop = video_index
            require(active_gop is not None, "Expected the first video packet to be a keyframe")
            if before.payload != after.payload:
                require(active_gop in declared, "Prepared WebM changes a video packet outside the declared GOPs")
                changed.add(active_gop)
            video_index += 1
    require((video_index, audio_packets) == (video_count, audio_count), "Unexpected LUNARiA packet count")
    require(changed and (not exact or changed == declared),
            "The declaration includes an unchanged GOP or non-keyframe packet")
    return tuple(sorted(changed))
