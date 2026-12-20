# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock-relative raw MPK writer for the isolated six-carrier Steam recipe."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.prepared_mpk_delta import inspect


PROFILE = ("profile_steins_gate_steam:steam-412830-local-full-mpk-4434295", "1.1.0")
TABLE = "steins_steam_full_mpk_scope.json"
PIN = "8389f7886974eee0326450613f74973e515fff40e79f582d0e1d7b4bf8f4fbdf"


@lru_cache(maxsize=1)
def scope():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise PatchError("invalid_outputs")
    record = json.loads(raw)
    if tuple(record["profile"]) != PROFILE or len(record["stock"]) != 6:
        raise PatchError("invalid_outputs")
    return record["stock"]


def applies(profile, item):
    if profile.get("profile_id") != PROFILE[0]:
        return False
    allowed = scope()
    name = item["name"]
    if profile.get("version")!=PROFILE[1] or name!=item["path"] or name not in allowed:
        raise PatchError("invalid_outputs")
    base = allowed[name]
    if item["original"]!={key:base[key] for key in ("sha256","size")}:
        raise PatchError("source_changed")
    return True


def write(stock, target, output, profile, item, check, progress):
    if not applies(profile,item):
        raise PatchError("invalid_outputs")
    reference, desired = item["original"], item["output"]
    spans = inspect(stock,target,reference["size"],desired["size"],scope()[item["name"]],check)
    outcome = encode(stock,target,output,reference["size"],desired["size"],spans,checkpoint=check)
    if outcome["original_sha256"]!=reference["sha256"]:
        raise PatchError("source_changed")
    if outcome["output_sha256"]!=desired["sha256"] or outcome["literal_bytes"] or not outcome["stock_copy_bytes"]:
        raise PatchError("output_changed")
    progress(desired["size"])
    return outcome
