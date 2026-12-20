# SPDX-License-Identifier: GPL-3.0-only
"""Bounded long-input SpookyHashV2 for ordinary catalogue fingerprints.

Algorithm: Bob Jenkins, public domain, https://burtleburtle.net/bob/hash/spooky.html
Independent compact Python implementation; no Unity implementation is included.
This noncryptographic fingerprint is not an authenticity or DRM mechanism.
"""

from struct import pack, unpack_from
from scriptneko.sdk import GameAssetError

MASK = (1 << 64) - 1
MIX = (11, 32, 43, 31, 17, 28, 39, 57, 55, 54, 22, 46)
END = (44, 15, 34, 21, 38, 33, 10, 13, 38, 53, 42, 54)


def rotate(value, count):
    return ((value << count) | (value >> (64 - count))) & MASK


def fingerprint(raw):
    if type(raw) is not bytes or not 192 <= len(raw) <= 4 * 1024**2:
        raise GameAssetError(
            "limit", "Only bounded long native catalogues are qualified"
        )
    state = [0, 0, 0xDEADBEEFDEADBEEF] * 4
    full = len(raw) - len(raw) % 96
    for offset in range(0, full, 96):
        words = unpack_from("<12Q", raw, offset)
        for i, angle in enumerate(MIX):
            state[i] = (state[i] + words[i]) & MASK
            state[(i + 2) % 12] ^= state[(i + 10) % 12]
            state[(i + 11) % 12] ^= state[i]
            state[i] = rotate(state[i], angle)
            state[(i + 11) % 12] = (state[(i + 11) % 12] + state[(i + 1) % 12]) & MASK
    tail = bytearray(96)
    tail[: len(raw) - full] = raw[full:]
    tail[-1] = len(raw) - full
    words = unpack_from("<12Q", tail)
    for i in range(12):
        state[i] = (state[i] + words[i]) & MASK
    for _ in range(3):
        for i, angle in enumerate(END):
            a, b, c = (i + 11) % 12, (i + 1) % 12, (i + 2) % 12
            state[a] = (state[a] + state[b]) & MASK
            state[c] ^= state[a]
            state[b] = rotate(state[b], angle)
    return pack("<2Q", state[0], state[1]).hex().encode("ascii")
