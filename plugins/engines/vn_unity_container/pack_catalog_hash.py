# SPDX-License-Identifier: GPL-3.0-only
"""Pure little-endian SpookyHash V2 used for the pinned LMRR Addressables format.

Bob Jenkins' algorithm and rotations are public domain.
https://burtleburtle.net/bob/hash/spooky.html
"""
from struct import pack, unpack_from


MASK = (1 << 64) - 1
CONST = 0xDEADBEEFDEADBEEF
LONG_MIX = (11, 32, 43, 31, 17, 28, 39, 57, 55, 54, 22, 46)
LONG_END = (44, 15, 34, 21, 38, 33, 10, 13, 38, 53, 42, 54)
SHORT_MIX = (50, 52, 30, 41, 54, 48, 38, 37, 62, 34, 5, 36)
SHORT_END = (15, 52, 26, 51, 28, 9, 47, 54, 32, 25, 63)


def rotate(value, count):
    return ((value << count) | (value >> (64 - count))) & MASK


def short_part(raw, first, second):
    state = [first, second, CONST, CONST]

    def mix():
        for i, count in enumerate(SHORT_MIX, 2):
            rotate_at, add, xor = i % 4, (i+1) % 4, (i+2) % 4
            state[rotate_at] = (rotate(state[rotate_at], count) + state[add]) & MASK
            state[xor] ^= state[rotate_at]

    offset = 0
    while len(raw)-offset >= 32:
        a, b, c, d = unpack_from('<4Q', raw, offset)
        state[2], state[3] = (state[2]+a)&MASK, (state[3]+b)&MASK
        mix()
        state[0], state[1] = (state[0]+c)&MASK, (state[1]+d)&MASK
        offset += 32
    if len(raw)-offset >= 16:
        a,b = unpack_from('<2Q', raw, offset)
        state[2], state[3] = (state[2]+a)&MASK, (state[3]+b)&MASK
        mix()
        offset += 16
    tail = raw[offset:]
    state[3] = (state[3]+(len(raw)<<56)) & MASK
    if tail:
        state[2] = (state[2]+int.from_bytes(tail[:8], 'little')) & MASK
        state[3] = (state[3]+int.from_bytes(tail[8:], 'little')) & MASK
    else:
        state[2], state[3] = (state[2]+CONST)&MASK, (state[3]+CONST)&MASK
    for i, count in enumerate(SHORT_END, 2):
        rotate_at, target = i % 4, (i+1) % 4
        state[target] ^= state[rotate_at]
        state[rotate_at] = rotate(state[rotate_at], count)
        state[target] = (state[target]+state[rotate_at]) & MASK
    return state[0], state[1]


def long_part(raw, first, second, checkpoint):
    state = [first, second, CONST]*4
    full = len(raw)-len(raw)%96
    for offset in range(0, full, 96):
        if checkpoint and offset % (96*512) == 0:
            checkpoint()
        words = unpack_from('<12Q', raw, offset)
        for i, angle in enumerate(LONG_MIX):
            state[i] = (state[i]+words[i]) & MASK
            state[(i+2)%12] ^= state[(i+10)%12]
            state[(i+11)%12] ^= state[i]
            state[i] = rotate(state[i], angle)
            state[(i+11)%12] = (state[(i+11)%12]+state[(i+1)%12]) & MASK
    tail = bytearray(96)
    tail[:len(raw)-full] = raw[full:]
    tail[-1] = len(raw)-full
    for i, word in enumerate(unpack_from('<12Q', tail)):
        state[i] = (state[i]+word) & MASK
    for _ in range(3):
        for i, angle in enumerate(LONG_END):
            a,b,c = (i+11)%12,(i+1)%12,(i+2)%12
            state[a] = (state[a]+state[b]) & MASK
            state[c] ^= state[a]
            state[b] = rotate(state[b], angle)
    return state[0], state[1]


def append_hash(parts, checkpoint=None):
    state = (0,0)
    for count, raw in enumerate(parts):
        if checkpoint and count%128 == 0:
            checkpoint()
        state = short_part(raw,*state) if len(raw)<192 else long_part(raw,*state,checkpoint)
    return pack('<2Q',*state)


def fingerprint(raw, checkpoint=None):
    return append_hash((raw,),checkpoint).hex().encode('ascii')
