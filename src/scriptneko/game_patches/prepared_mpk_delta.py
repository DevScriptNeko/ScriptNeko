# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for the exact raw MPKs of the two prepared KB2j recipes."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from struct import Struct

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError


TABLE = "prepared_mpk_slots.json"
TABLE_SHA = "80f9488c477d8e6e765794c34cd429cc8d4846dc4c214ea97220947e3d93a4b3"
COMPANIONS = {
    "profile_steins_linear_prepared_bink2:steam-phone-720p",
    "profile_steins_darling_prepared_bink2:steam-credits-720p",
}
HEADER = 64
ENTRY = 256
ALIGNMENT = 2048
MEMBER_CAP = 256*1024**2
DIRECTORY_FIELDS = Struct("<IIQQQ")
COUNT = Struct("<I")


def require(ok, error="invalid_outputs"):
    if not ok:
        raise PatchError(error)


@lru_cache(maxsize=1)
def catalogue():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    require(sha256(raw).hexdigest() == TABLE_SHA)
    rows = json.loads(raw)
    require(rows.keys() == COMPANIONS)
    return rows


def matches(profile, item):
    profile_id = profile.get("profile_id")
    if profile_id not in COMPANIONS:
        return False
    witness = catalogue()[profile_id]
    require(profile.get("version") == witness["version"])
    scope = witness["stock"].get(item["name"])
    require(scope is not None and item["name"] == item["path"])
    require(item["original"] == {key:scope[key] for key in ("sha256","size")}, "source_changed")
    return True


def inspect(stock, target, source_size, result_size, scope, check):
    """Prove replacement records are exact, raw, allowed and strictly appended."""
    header = exact(stock,0,HEADER)
    require(header[:8] == b"MPK\0\0\0\x02\0" and exact(target,0,HEADER) == header)
    count, = COUNT.unpack_from(header,8)
    dir_size = count*ENTRY
    end = HEADER+dir_size
    require(scope["member_count"] <= count <= 100000 and end<source_size<result_size)
    before = exact(stock,HEADER,dir_size)
    after = exact(target,HEADER,dir_size)
    allowed = {(int(identity), name.encode("ascii")) for identity,name in scope["allowed"]}
    position = source_size
    changes = 0
    for slot in range(count):
        check()
        old = before[slot*ENTRY:(slot+1)*ENTRY]
        new = after[slot*ENTRY:(slot+1)*ENTRY]
        if old == new:
            continue
        require(old[:8] == new[:8] and old[32:] == new[32:])
        flag, identity, offset, size, raw = DIRECTORY_FIELDS.unpack_from(old)
        label, null, _ = old[32:].partition(b"\0")
        require(flag == 0 and null and (identity,label) in allowed)
        require(end <= offset <= source_size and offset % ALIGNMENT == 0 and size == raw
                and size <= min(MEMBER_CAP,source_size-offset))
        _, _, where, new_size, new_raw = DIRECTORY_FIELDS.unpack_from(new)
        aligned = (position+ALIGNMENT-1)//ALIGNMENT*ALIGNMENT
        require(where == aligned and new_size == new_raw and 0<new_size<=MEMBER_CAP
                and where+new_size <= result_size and not any(exact(target,position,where-position)))
        position = where+new_size
        changes += 1
    require(changes and position == result_size)
    return ((0,0,HEADER),(end,end,source_size-end))


def write(original, target, output, profile, item, checkpoint, progress=lambda _: None):
    require(matches(profile,item))
    source = item["original"]
    revised = item["output"]
    scope = catalogue()[profile["profile_id"]]["stock"][item["name"]]
    spans = inspect(original,target,source["size"],revised["size"],scope,checkpoint)
    result = encode(original,target,output,source["size"],revised["size"],spans,checkpoint=checkpoint)
    require(result["original_sha256"] == source["sha256"],"source_changed")
    require(result["output_sha256"] == revised["sha256"] and not result["literal_bytes"]
            and result["stock_copy_bytes"] > 0, "output_changed")
    progress(revised["size"])
    return result
