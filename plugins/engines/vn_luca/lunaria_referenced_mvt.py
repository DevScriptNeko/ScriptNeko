# SPDX-License-Identifier: GPL-3.0-only
"""Packet invariants for LUNARiA's exact prepared VP9 tail slots."""

from dataclasses import dataclass
from hashlib import sha256

from .loopers_webm_timing import CLUSTER, SIMPLE_BLOCK, elements, require, vint


KEY = 0x80
CLOSED_TAILS = {718: (896, 900), 719: (896, 900), 720: (896, 900), 721: (896, 900),
                723: (512, 600)}
SELECTIVE = frozenset(CLOSED_TAILS) | {702}


def profile_zero_key(payload):
    # VP9 marker, zero profile, absent show_existing_frame and key frame_type.
    return len(payload) > 4 and (payload[0] & 0xfe) == 0x82 and payload[1:4] == b'\x49\x83\x42'


@dataclass(frozen=True)
class Packet:
    flags: int
    digest: bytes
    key_header: bool


def packets(validated_webm, checkpoint):
    data = memoryview(validated_webm)
    _, segment = elements(data, 0, len(data))
    for cluster, start, end in elements(data, *segment[1:]):
        if cluster != CLUSTER:
            continue
        for tag, position, stop in elements(data, start, end):
            if tag != SIMPLE_BLOCK:
                continue
            checkpoint()
            track, time = vint(data, position, stop)
            require(track == 1 and time + 3 < stop, 'Unexpected prepared VP9 SimpleBlock')
            payload = data[time + 3:stop]
            yield Packet(data[time + 2], sha256(payload).digest(), profile_zero_key(payload))


def require_tail(native_id, before, after):
    if native_id == 702:
        require(len(before) == len(after) == 180 and before[:179] == after[:179],
                'LUNARiA 702 requires 179 unchanged preceding VP9 packets')
        stock, replacement = before[-1], after[-1]
        require(not (stock.flags & KEY) and not stock.key_header
                and replacement.flags == (stock.flags | KEY) and replacement.key_header
                and stock.digest != replacement.digest,
                'LUNARiA 702 requires one new terminal Profile 0 VP9 keyframe')
        return
    start, total = CLOSED_TAILS[native_id]
    require(len(before) == len(after) == total and before[:start] == after[:start],
            'LUNARiA prepared motion changed a packet before the admitted tail')
    require((before[start].flags & KEY) and before[start].key_header
            and (after[start].flags & KEY) and after[start].key_header
            and all((stock.flags, stock.key_header) == (replacement.flags, replacement.key_header)
                    for stock, replacement in zip(before[start:], after[start:], strict=True)),
            'LUNARiA prepared tail changed its closed keyframe or block flags')
    require(before[start:] != after[start:], 'LUNARiA prepared tail contains no changed packet')


def verify_selective(native_id, original, prepared, checkpoint):
    before = tuple(packets(original, checkpoint))
    after = tuple(packets(prepared, checkpoint))
    require_tail(native_id, before, after)
