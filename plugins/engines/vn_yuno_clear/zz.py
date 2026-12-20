# SPDX-License-Identifier: GPL-3.0-only
"""Read only stock-confirmed SC3 fields of YU-NO's zz.scx.

Unsupported records stay physically intact. In the editor only, point each
unsupported slot at its own original terminator. On native export restore
the exact original pointers. No alternate command grammar is assumed.
"""
from hashlib import sha256
from struct import Struct

from .utf import MAX_MEMBER, fail

VARIANT = 'yuno-stored-cpk-7-14-zz-v2'
MEMBER = 878
TABLE = 30220
INDEX = Struct('<635I')
END = TABLE + INDEX.size
SIZE = 62650
HELD = (104, 400, 401, *range(403, 518))
RESUME = {104: 39630, 401: 51838, 517: 57487}
BODY = '06bce822e75288732a9cba75ebdbe4281c3589198f2eb8aa0e81749f605130ac'
POINTERS = 'd3c1bc681f5f515636cdafe07a30e72d9376051eccc9e3f219d4fc3430f902b3'


def check(ok):
    if not ok:
        fail('variant', 'Expected the original YU-NO zz.scx structure and preserved records')


def native_index(raw):
    check(SIZE <= len(raw) <= MAX_MEMBER)
    check(sha256(raw[:TABLE] + raw[END:SIZE]).hexdigest() == BODY)
    pointers = INDEX.unpack_from(raw, TABLE)
    protected = b''.join(raw[TABLE+4*i:TABLE+4*i+4] for i in HELD)
    check(sha256(protected).hexdigest() == POINTERS)
    check(len(set(pointers)) == len(pointers))
    for i, pointer in enumerate(pointers):
        check(END <= pointer < len(raw))
        if i not in HELD:
            check(not any(pointers[a] <= pointer < RESUME[b]
                          for a, b in ((104, 104), (400, 401), (403, 517))))
    return pointers


def project(raw):
    original = native_index(raw)
    pointers = list(original)
    for i in HELD:
        last = RESUME.get(i, original[i+1]) - 1
        check(original[i] < last < SIZE and raw[last] == 255)
        pointers[i] = last
    return raw[:TABLE] + INDEX.pack(*pointers) + raw[END:]


def restore(original, edited):
    expected = project(original)
    check(len(original) <= len(edited) <= MAX_MEMBER)
    check(edited[:TABLE] == expected[:TABLE] and edited[END:len(original)] == expected[END:])
    before = INDEX.unpack_from(expected, TABLE)
    after = list(INDEX.unpack_from(edited, TABLE))
    native = INDEX.unpack_from(original, TABLE)
    for i, offset in enumerate(after):
        if i in HELD:
            check(offset == before[i])
            after[i] = native[i]
        elif offset != before[i]:
            check(len(original) <= offset < len(edited))
    result = edited[:TABLE] + INDEX.pack(*after) + edited[END:]
    check(project(result) == edited)
    return result
