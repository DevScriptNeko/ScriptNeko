# SPDX-License-Identifier: GPL-3.0-only
import zlib
from scriptneko.sdk import GameAssetError

OWNER = 'vn_cupid_rtex2'


def check(ok):
    if not ok:
        raise GameAssetError(
            "variant", "Unexpected Cupid Parasite pair, data bounds or replacement"
        )


def rz(data):
    check(len(data) >= 8 and data[:2] == b"RZ")
    n = int.from_bytes(data[2:6], "big")
    check(0 < n <= 64 * 1024**2)
    obj = zlib.decompressobj()
    try:
        raw = obj.decompress(data[6:], n + 1)
    except zlib.error:
        raise GameAssetError("variant", "Invalid RZ stream") from None
    check(obj.eof and len(raw) == n and not obj.unused_data and not obj.unconsumed_tail)
    return raw


def pack(raw):
    return b"RZ" + len(raw).to_bytes(4, "big") + zlib.compress(raw)


