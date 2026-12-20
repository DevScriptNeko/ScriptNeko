# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only transport for the exact 103-image Edo GAME6 catalogue."""
from hashlib import sha256
import json

from plugins.vn_dwpack.archive import HEADER, ROW, directory, member_data
from plugins.vn_hakuoki_gallery.cl3_facts import walk_offsets
from plugins.vn_hakuoki_gallery.gallery_tid import GalleryTid
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact

from . import edo_game6_story_stock as narrow


IDENTITY = ("profile_hakuoki_edo_blossoms:windows-733340-en-game6-exact-gallery-103", "2.12.0")
ADMISSION = "52d90b80fc6758d51a8b058548751dcd7175804a24b32971e0c11e52929b1da3"


def selected(profile, plan, outputs, extras):
    if (profile.get("profile_id"), profile.get("version")) != IDENTITY:
        return None
    narrow.validate_plan(plan, outputs, extras)
    spec, = (row for row in profile["sources"] if row["name"] == narrow.GALLERY)
    config = spec["archive"]["config"]
    wire = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    narrow.require(sha256(wire).hexdigest() == ADMISSION)
    return config["qualified_leaves"]


def merge(copies, origin, destination, count):
    if copies and (copies[-1][0] + copies[-1][2], copies[-1][1] + copies[-1][2]) == (origin, destination):
        source, target, previous = copies.pop()
        copies.append((source, target, previous + count))
    else:
        copies.append((origin, destination, count))


def validate_nested(old, new, allowed):
    codec = GalleryTid()
    before = list(walk_offsets(old))
    narrow.require(before == list(walk_offsets(new)) and len(old) == len(new))
    known = [(at, extent, allowed[name]) for name, at, extent, _ in before if name in allowed]
    changed = False
    cursor = 0
    for at, extent, spec in sorted(known, key=lambda row: row[0]):
        narrow.require(cursor <= at and old[cursor:at] == new[cursor:at])
        initial, revised = old[at:at + extent], new[at:at + extent]
        narrow.require(extent == spec["extent"] and sha256(initial[:128]).hexdigest() == spec["header_sha256"]
                       and initial[:128] == revised[:128])
        if initial != revised:
            left = codec.decode(initial, narrow.IMAGE_CONFIG)
            right = codec.decode(revised, narrow.IMAGE_CONFIG)
            narrow.require([(frame.frame_id, frame.width, frame.height) for frame in left.frames] ==
                           [(frame.frame_id, frame.width, frame.height) for frame in right.frames])
            changed = True
        cursor = at + extent
    narrow.require(changed and old[cursor:] == new[cursor:])


def gallery_copies(original, target, original_size, output_size, selected_leaves, checkpoint):
    old, base, _ = directory(original)
    new, next_base, _ = directory(target)
    narrow.require(len(old) == len(new) == 421 and base == next_base and
                   exact(original, 0, HEADER.size) == exact(target, 0, HEADER.size))
    groups = {}
    for leaf in selected_leaves:
        groups.setdefault(leaf["outer"], {})[leaf["nested"]] = leaf
    before_end = after_end = base
    copies = []
    for ordinal, (before, after) in enumerate(zip(old, new, strict=True)):
        checkpoint()
        narrow.require(before.name == after.name and before.expanded == after.expanded
                       and before.compressed == after.compressed == 1
                       and before.offset == before_end and after.offset == after_end)
        seek = HEADER.size + ordinal * ROW.size
        narrow.require(exact(original, seek, 272) == exact(target, seek, 272))
        scoped = groups.get(before.name)
        changed = False
        if scoped:
            left, right = member_data(original, before), member_data(target, after)
            changed = left != right
            if changed:
                validate_nested(left, right, scoped)
        if not changed:
            narrow.require(before.stored == after.stored and
                           exact(original, seek, ROW.size - 4) == exact(target, seek, ROW.size - 4))
            merge(copies, before.offset, after.offset, before.stored)
        before_end += before.stored
        after_end += after.stored
    narrow.require((before_end, after_end) == (original_size, output_size))
    return copies


def write(item, original, target, output, selected_leaves, checkpoint):
    if item["name"] == narrow.STORY:
        return narrow.write(item, original, target, output, checkpoint)
    narrow.require(item["name"] == item["path"] == narrow.GALLERY and item["original"] == narrow.PINS[narrow.GALLERY])
    previous, current = item["original"]["size"], item["output"]["size"]
    copies = gallery_copies(original, target, previous, current, selected_leaves, checkpoint)
    result = encode(original, target, output, previous, current, copies, checkpoint)
    if (result["literal_bytes"] or result["original_sha256"] != item["original"]["sha256"]
            or result["output_sha256"] != item["output"]["sha256"]):
        raise PatchError("output_changed")
    return result
