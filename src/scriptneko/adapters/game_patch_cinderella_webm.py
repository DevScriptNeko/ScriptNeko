# SPDX-License-Identifier: GPL-3.0-only
"""Bounded WebM/VP8 admission for the exact Cinderella PC opening."""
from hashlib import sha256
from itertools import zip_longest
import re
from struct import unpack

from .game_patch_webm import (CLUSTER, CUES, EBML, INFO, MAX_BLOCK, SEEK, SEGMENT, TAGS, TRACKS, VOID,
    Packet, check_cues, elements, fields, floating, raw, read_exact, require, seek_index, unsigned)

ORIGINAL = 'dfe7e9f29a414e058f86e0293bfe3d0bb40be75503e34a8de6fd074dc67829d7'
MAX_MOVIE_BYTES = 200_000_000
VIDEO_PACKETS = 3060
AUDIO_PACKETS = 8217
DISPLAY = (1920, 1080)
NATIVE_DURATION_MS = 101998.6640625


def check_vp8(payload, keyframe):
    # RFC 6386 section 9.1. The container key bit and bitstream key tag agree.
    header = 10 if keyframe else 3
    require(len(payload) > header, 'Truncated VP8 frame')
    tag = int.from_bytes(payload[:3], 'little')
    require((tag & 1 == 0) == keyframe and tag >> 1 & 7 <= 3 and tag & 16,
            'Unsupported VP8 frame type, version or visibility')
    require(0 < tag >> 5 < len(payload) - header, 'VP8 partition size is outside its packet')
    if keyframe:
        require(payload[3:6] == b'\x9d\x01\x2a' and unpack('<HH', payload[6:10]) == DISPLAY,
                'VP8 keyframe dimensions or display scale differ')


def track_headers(stream, tracks, pinned_stock):
    video, audio = list(elements(stream, tracks.data_start, tracks.end, 2))
    require(video.key == audio.key == 0xAE, 'Expected VP8 and Vorbis TrackEntry values')
    shared = {0xD7, 0x73C5, 0x9C, 0x86, 0x83}
    optional = {0x22B59C, 0x88, 0x6DE7, 0x6DF8}
    v = fields(stream, video, shared | {0x23E383, 0xE0}, optional)
    a = fields(stream, audio, shared | {0xE1, 0x63A2}, optional)
    require([(unsigned(stream, track[0xD7]), unsigned(stream, track[0x83]),
              unsigned(stream, track[0x9C]), raw(stream, track[0x86], 16).rstrip(b'\x00')) for track in (v, a)]
            == [(1, 1, int(pinned_stock), b'V_VP8'), (2, 2, int(pinned_stock), b'A_VORBIS')], 'Unexpected VP8/Vorbis track IDs or lacing')
    require(unsigned(stream, v[0x23E383]) == 33_333_333, 'VP8 frame rate differs')
    flags = []
    for track in (v, a):
        require(0x22B59C not in track or raw(stream, track[0x22B59C], 3) == b'und', 'Unexpected track language')
        flag = unsigned(stream, track[0x88]) if 0x88 in track else 1
        require(flag in (0, 1), 'Invalid track default')
        flags.append(flag)
    picture = fields(stream, v[0xE0], {0xB0, 0xBA}, {0x9A, 0x54B0, 0x54BA, 0x54B2, 0x55B0})
    require(tuple(unsigned(stream, picture[id]) for id in (0xB0, 0xBA)) == DISPLAY, 'Unexpected video geometry')
    for id, allowed in {0x9A: {0, 2}, 0x54B0: {1920}, 0x54BA: {1080}, 0x54B2: {0, 3}}.items():
        require(id not in picture or unsigned(stream, picture[id]) in allowed, 'Unexpected video scaling or field metadata')
    if 0x55B0 in picture:
        require(unsigned(stream, fields(stream, picture[0x55B0], {0x55B9})[0x55B9]) == 1,
                'Unexpected video color range')
    sound = fields(stream, a[0xE1], {0x9F, 0xB5, 0x6264})
    audio_shape = (unsigned(stream, sound[0x9F]), floating(stream, sound[0xB5]), unsigned(stream, sound[0x6264]))
    require(audio_shape == (2, 48000, 16 if pinned_stock else 32),
            'Unexpected Vorbis sample layout')
    identities = frozenset(unsigned(stream, track[0x73C5]) for track in (v,a))
    require(len(identities)==2 and 0 not in identities, 'Duplicate or invalid WebM track identities')
    return (audio_shape[:2],tuple(flags),raw(stream,a[0x63A2],4096)), identities


def check_tags(stream, tags, track_uids):
    accepted = set()
    for tag in elements(stream,tags.data_start,tags.end,3):
        require(tag.key==0x7373, 'Unsupported WebM metadata tag')
        parts = fields(stream,tag,{0x63C0,0x67C8})
        target = fields(stream,parts[0x63C0],set(),{0x63C5})
        uid = unsigned(stream,target[0x63C5]) if target else None
        attrs = fields(stream,parts[0x67C8],{0x45A3,0x4487})
        label = raw(stream,attrs[0x45A3],8)
        value = raw(stream,attrs[0x4487],128)
        if uid is None:
            require(label==b'ENCODER' and 0<len(value) and value.isascii(), 'Unexpected WebM encoder metadata')
        else:
            require(uid in track_uids and label==b'DURATION' and re.fullmatch(rb'[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{9}\x00?',value),
                    'Unexpected video or audio duration metadata')
        require(uid not in accepted,'Repeated WebM metadata target')
        accepted.add(uid)
    require(accepted==set(track_uids)|{None}, 'Incomplete WebM metadata targets')


class CinderellaOpening:
    def __init__(self, stream, checkpoint, *, pinned_stock=False):
        stream.seek(0, 2)
        size = stream.tell()
        require(0 < size <= MAX_MOVIE_BYTES, 'Prepared Cinderella WebM exceeds supported size')
        self.stream, self.checkpoint = stream, checkpoint
        self.pinned_stock = pinned_stock
        header, segment = list(elements(stream, 0, size, 2))
        require([item.key for item in (header, segment)] == [EBML, SEGMENT], 'Invalid WebM top-level layout')
        data = fields(stream, header, {0x4286, 0x42F7, 0x42F2, 0x42F3, 0x4282, 0x4287, 0x4285})
        require(raw(stream, data[0x4282], 4) == b'webm' and
                tuple(unsigned(stream, data[key]) for key in (0x4286,0x42F7,0x42F2,0x42F3,0x4287,0x4285))
                == (1,1,4,8,2,2), 'Unexpected WebM/EBML versions')
        top = {}
        self.clusters = []
        self.segment_start = segment.data_start
        separate = {SEEK, INFO, TRACKS, CUES} if pinned_stock else {SEEK, INFO, TRACKS, TAGS, CUES}
        for item in elements(stream, segment.data_start, segment.end, 512):
            if item.key == CLUSTER:
                self.clusters.append(item)
            elif pinned_stock and item.key == SEEK and SEEK in top:
                continue
            elif item.key != VOID:
                require(item.key in separate and item.key not in top, 'Unexpected WebM Segment element')
                top[item.key] = item
        require(set(top)==separate and self.clusters, 'Missing WebM tracks or seek tables')
        require(top[INFO].start < top[TRACKS].start < self.clusters[0].start < top[CUES].start
                and self.clusters[-1].end <= top[CUES].start, 'Unexpected WebM Segment ordering')
        if not pinned_stock:
            seek_index(stream, top[SEEK], top, self.segment_start)
        info = fields(stream, top[INFO], {0x2AD7B1,0x4489,0x4D80}, {0x5741,0x73A4,0x4461})
        require(unsigned(stream, info[0x2AD7B1]) == 1_000_000
                and floating(stream, info[0x4489]) == NATIVE_DURATION_MS, 'Cinderella video timing differs')
        self.headers, uids = track_headers(stream,top[TRACKS],pinned_stock)
        if not pinned_stock:
            check_tags(stream,top[TAGS],uids)
        self.cues = top[CUES]

    def packets(self, only, *, allow_void=False):
        keyframes = {}
        previous = [-1, -1, -1]
        previous_base = -1
        for cluster in self.clusters:
            self.checkpoint()
            entries = elements(self.stream, cluster.data_start, cluster.end, VIDEO_PACKETS+AUDIO_PACKETS+1)
            time = next(entries, None)
            require(time is not None and time.key == 0xE7, 'Missing WebM cluster timestamp')
            base = unsigned(self.stream, time)
            require(previous_base <= base < NATIVE_DURATION_MS, 'Invalid WebM cluster timestamp')
            previous_base = base
            for index, block in enumerate(entries,1):
                size = block.end - block.data_start
                if allow_void and block.key == VOID:
                    self.stream.seek(block.data_start)
                    require(size <= MAX_BLOCK and not any(read_exact(self.stream, size)), 'Invalid generated EBML padding')
                    continue
                require(block.key == 0xA3 and 5 <= size <= MAX_BLOCK, 'Unsupported WebM block')
                self.stream.seek(block.data_start)
                track, offset, flags = unpack('>BhB', read_exact(self.stream,4))
                require((track,flags) in {(0x81,0),(0x81,128),(0x82,0 if self.pinned_stock else 128)}, 'Unsupported track, block flags or lacing')
                track -= 128
                pts = base + offset
                require(previous[track] < pts < NATIVE_DURATION_MS or track == 2 and previous[track] == pts == 0, 'WebM packet timestamps are not ordered')
                previous[track] = pts
                if track == 1 and flags == 128:
                    keyframes[pts] = cluster.start-self.segment_start, block.start-cluster.data_start, index
                if track != only:
                    continue
                payload = read_exact(self.stream,size-4)
                if track == 1:
                    check_vp8(payload, flags==128)
                yield Packet(track,pts,flags if track == 1 else 128,payload)
        if not self.pinned_stock:
            check_cues(self.stream,self.cues,keyframes)


def verify_cinderella_webm(source, candidate, checkpoint=lambda: None, *, compact=False):
    source.seek(0)
    digest = sha256()
    for block in iter(lambda: source.read(1024*1024), b''):
        checkpoint()
        digest.update(block)
    require(digest.hexdigest() == ORIGINAL, 'Source movie differs from the exact archived Cinderella opening')
    stock = CinderellaOpening(source,checkpoint,pinned_stock=True)
    proposed = CinderellaOpening(candidate,checkpoint,pinned_stock=compact)
    require(stock.headers == proposed.headers, 'Prepared WebM changed the native audio decoder or track disposition')
    counts = {}
    gop = None
    changed = set()
    for track in (1, 2):
        count = 0
        for before, after in zip_longest(stock.packets(track), proposed.packets(track, allow_void=compact)):
            require(before is not None and after is not None, 'Prepared WebM changed packet count')
            require((before.track,before.pts,before.flags) == (after.track,after.pts,after.flags),
                    'Prepared WebM changed packet timestamp, flags or track order')
            if track == 1:
                if before.flags == 128:
                    gop = count
                require(gop is not None, 'First packet is not a VP8 keyframe')
                if before.payload != after.payload:
                    changed.add(gop)
            else:
                require(before.payload == after.payload, 'Prepared WebM changed a Vorbis packet')
            count += 1
        counts[track] = count
    require((counts[1],counts[2]) == (VIDEO_PACKETS,AUDIO_PACKETS) and changed,
            'Prepared WebM has no qualified edit or a different packet count')
    return tuple(sorted(changed))
