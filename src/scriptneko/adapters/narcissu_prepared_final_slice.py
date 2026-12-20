# SPDX-License-Identifier: GPL-3.0-only
"""Assemble the exact Narcissu MPEG-1 final-I receiver from a local donor picture."""
from hashlib import sha256

from scriptneko.game_patches.delta_shifted_xor import encode

PIN = '8b3a465d65aefddea8648d824a6880e56ddac1f7eb7a2d7c18789c8e6db65453'
PREFIX = b'\x00\x00\x01'
PACK = 2048


def starts(body):
    offset = body.find(PREFIX)
    while offset >= 0:
        assert offset + 3 < len(body)
        yield offset, body[offset+3]
        offset = body.find(PREFIX, offset+4)

def payloads(body):
    """Accept only this structurally checked native MPEG-1 sector layout."""
    assert len(body) % PACK == 4 and body[-4:] == PREFIX+b'\xb9'
    offset = 0
    points = []
    for start in range(0, len(body)-4, PACK):
        assert body[start:start+4] == PREFIX+b'\xba' and body[start+4] >> 4 == 2
        at, end = start+12, start+PACK
        while at < end:
            assert body[at:at+3] == PREFIX and at+6 <= end
            kind = body[at+3]
            assert kind in (0xbb, 0xbe, 0xc0, 0xe0)
            stop = at+6+int.from_bytes(body[at+4:at+6], 'big')
            assert at+6 < stop <= end
            if kind == 0xe0:
                cur = at+6
                while cur < stop and body[cur] == 0xff:
                    cur += 1
                assert cur < stop
                if body[cur] & 0xc0 == 0x40:
                    cur += 2
                kind = body[cur] >> 4
                if body[cur] == 0x0f:
                    cur += 1
                else:
                    assert kind in (2, 3)
                    cur += 5 if kind == 2 else 10
                assert cur < stop
                points.append((offset, cur, stop))
                offset += stop-cur
            at = stop
        assert at == end
    return points


LENGTH = 84_701_188
FIRST_SLICE = 79_225_878
AFTER_SLICE = 79_242_546
FRAME = 4752
GEOMETRY_ASPECT_CLOCK = bytes.fromhex('32025814')
DONOR_LIMIT = 64 * 1024


def donor_slices(raw):
    if not 0 < len(raw) <= DONOR_LIMIT or not raw.startswith(PREFIX + b'\xb3'):
        raise ValueError('Expected a bounded MPEG-1 elementary video picture')
    if raw.endswith(PREFIX):
        raise ValueError('Truncated MPEG-1 start code')
    markers = list(starts(raw))
    kinds = [kind for _, kind in markers]
    if kinds[:3] != [0xb3, 0xb8, 0] or len(kinds) < 4:
        raise ValueError('Expected one sequence, GOP and intra picture')
    sequence_end, picture = (markers[index][0] for index in (1, 2))
    if sequence_end != 12 or raw[4:8] != GEOMETRY_ASPECT_CLOCK or raw[11] & 3:
        raise ValueError('Donor MPEG-1 geometry, clock or quantization matrices differ')
    if picture + 6 > markers[3][0] or (raw[picture+5] >> 3) & 7 != 1:
        raise ValueError('Expected an intra-coded MPEG-1 picture')
    tail = kinds[3:]
    if tail[-1] == 0xb7:
        if markers[-1][0] != len(raw)-4:
            raise ValueError('Unexpected bytes after the sequence end')
        tail = tail[:-1]
        finish = markers[-1][0]
    else:
        finish = len(raw)
    if not tail or tail != sorted(set(tail)) or tail[0] != 1 or tail[-1] > 38:
        raise ValueError('Expected ordered MPEG-1 slice rows from one picture')
    return raw[markers[3][0]:finish]


def stock_spans(original):
    if len(original) != LENGTH or sha256(original).hexdigest() != PIN:
        raise ValueError('Wrong installed Narcissu movie')
    chunks = []
    for offset, begin, end in payloads(original):
        start = max(FIRST_SLICE, offset)
        stop = min(AFTER_SLICE, offset + end - begin)
        if start < stop:
            chunks.append((start - FIRST_SLICE, begin + start - offset, stop - start))
    if len(chunks) != 9 or sum(length for _, _, length in chunks) != AFTER_SLICE - FIRST_SLICE:
        raise ValueError('The exact final-I program-stream payload spans changed')
    return chunks


def assemble(original, raw):
    chunks = stock_spans(original)
    slices = donor_slices(raw)
    slack = AFTER_SLICE - FIRST_SLICE - len(slices) - 4
    if slack <= 0:
        raise ValueError('Donor slices exceed the exact original payload extent')
    replacement = PREFIX + b'\xb2' + b'\xff' * slack + slices
    changed = bytearray(original)
    stock_copies = []
    position = 0
    for local, begin, length in chunks:
        if position < begin:
            stock_copies.append((position, position, begin - position))
        changed[begin:begin+length] = replacement[local:local+length]
        position = begin + length
    if position < len(original):
        stock_copies.append((position, position, len(original) - position))
    if changed == original:
        raise ValueError('Prepared picture leaves the movie unchanged')
    return changed, stock_copies


def write_stock_delta(source, target, output, copies, checkpoint=lambda: None):
    result = encode(source, target, output, LENGTH, LENGTH, copies, checkpoint=checkpoint)
    if result['original_sha256'] != PIN or result['literal_bytes']:
        raise ValueError('Stock-only movie transport does not match the installation')
    return result
