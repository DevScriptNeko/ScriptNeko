# SPDX-License-Identifier: GPL-3.0-only
"""Admit a prepared Clockwork MPEG-2 bracket on its exact captured baseline."""
from hashlib import sha256
import re

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta import BLOCK


PROFILE = ("profile_clockwork_ley_line:windows-en-ge3-rank-prepared-mpeg2-v1", "1.4.0")
FILM = "movie/opening.mpg"
FOLDER = "scriptneko-clockwork"
UPLOAD = f"{FOLDER}/{FILM}"
SIZE = 209_905_668
STOCK = "eb932703801ad6ffaa8bf98f5afdae71b43629e3ac817d5aef250763deb70bfa"
PACK = 2048
MARK = b"\0\0\1"
START_CODE = re.compile(rb"\x00\x00\x01(.)", re.DOTALL)

# Coded-order picture bounds in the continuous video elementary stream of
# the exact stock program stream. They cover display frames [662, 719).
PICTURES = (
    (38694564, 38785982), (38785982, 38808564), (38808564, 38831161), (38831161, 38898649),
    (38898649, 38929549), (38929549, 38970447), (38970447, 39064967), (39064967, 39123951),
    (39123951, 39182160), (39182160, 39287606), (39287606, 39356567), (39356567, 39424511),
    (39424511, 39514415), (39514415, 39568754), (39568754, 39626494), (39626524, 39784641),
    (39784641, 39838337), (39838337, 39888902), (39888902, 39983559), (39983559, 40037763),
    (40037763, 40096845), (40096845, 40196254), (40196254, 40263256), (40263256, 40326338),
    (40326338, 40433361), (40433361, 40501739), (40501739, 40566954), (40566954, 40670093),
    (40670093, 40737773), (40737773, 40806422), (40806452, 41026164), (41026164, 41074266),
    (41074266, 41126089), (41126089, 41214026), (41214026, 41268828), (41268828, 41331790),
    (41331790, 41423557), (41423557, 41482629), (41482629, 41536130), (41536130, 41632821),
    (41632821, 41687276), (41687276, 41744791), (41744791, 41848364), (41848364, 41899431),
    (41899431, 41943628), (41943658, 42172438), (42172438, 42215721), (42215721, 42261650),
    (42261650, 42352422), (42352422, 42394740), (42394740, 42432217), (42432217, 42541600),
    (42541600, 42575439), (42575439, 42614987), (42614987, 42684551), (42828877, 42896509),
    (42896509, 42962306),
)


def require(valid, detail, code="invalid"):
    if not valid:
        raise GameAssetError(code, detail)


def select_upload(plan, files):
    rows = [row for row in files if row["path"].split("/", 1)[0].casefold() == FOLDER]
    if not rows:
        return None
    require(len(rows) == 1 and rows[0]["path"] == UPLOAD,
            "Use the exact reserved Clockwork prepared opening path", "conflict")
    captured = [row for row in plan["files"] if row["name"] == row["path"] == FILM]
    require(len(captured) == 1 and (captured[0]["size"], captured[0]["sha256"]) == (SIZE, STOCK),
            "Prepared Clockwork opening requires the exact captured source movie", "lineage")
    require(rows[0]["size"] == SIZE, "Prepared Clockwork MPEG-2 must retain the original size")
    return rows[0]


def video_span(pack):
    require(len(pack) == PACK and pack[:4] == MARK + b"\xba" and pack[4] & 0xc0 == 0x40,
            "Clockwork opening source has an unexpected MPEG-2 pack", "source_changed")
    position, captured = 14 + (pack[13] & 7), None
    while position < PACK:
        require(position + 6 <= PACK and pack[position:position + 3] == MARK,
                "Clockwork opening source pack has an invalid packet boundary", "source_changed")
        kind = pack[position + 3]
        content = position + 6
        stop = content + int.from_bytes(pack[position + 4:content], "big")
        require((content < stop or kind == 0xbe) and stop <= PACK and kind in (0xbb, 0xbc, 0xbe, 0xc0, 0xe0),
                "Clockwork opening source has an unexpected packet", "source_changed")
        if kind == 0xe0:
            require(captured is None and content + 3 < stop and pack[content] & 0xc0 == 0x80,
                    "Expected a unique Clockwork video PES extent", "source_changed")
            start = content + 3 + pack[content + 2]
            require(start < stop, "Clockwork video PES has no payload", "source_changed")
            captured = (start, stop)
        position = stop
    return captured


def verify_picture(old, new):
    if old == new:
        return False
    clear = "Prepared Clockwork movie changes native picture metadata or slice types"
    require(len(old) == len(new) and new.startswith(MARK + b"\0") and len(new) >= 16, clear)
    require(int.from_bytes(old[4:8], "big") >> 19 == int.from_bytes(new[4:8], "big") >> 19, clear)
    markers = [(row.start(), row[1][0]) for row in START_CODE.finditer(new)]
    require(len(markers) == 47 and markers[0] == (0, 0) and markers[1][1] == 0xb5
            and [code for _, code in markers[2:]] == list(range(1, 46)), clear)
    ext = markers[1][0] + 4
    require(ext + 5 <= markers[2][0] and new[ext] >> 4 == 8, clear)
    # A progressive complete frame at 4:2:0. Allow motion/quantizer fields.
    require(new[ext+2] & 3 == 3 and new[ext+3] & 2 == 0
            and new[ext+4] & 0x80 != 0 and new[ext+4] & 0x40 == 0, clear)
    return True


def verify_mpeg2(before, after, expected, checkpoint):
    require(expected["size"] == SIZE, "Prepared Clockwork MPEG-2 must retain the original size")
    old_digest, new_digest = sha256(), sha256()
    logical = index = changed = 0
    old_picture, new_picture = bytearray(), bytearray()
    spans, equal_start = [], 0
    before.seek(0)
    after.seek(0)
    end = SIZE - 4
    for physical in range(0, end, PACK):
        if physical % BLOCK == 0:
            checkpoint()
        old, new = before.read(PACK), after.read(PACK)
        require(len(old) == len(new) == PACK, "Clockwork MPEG-2 file ended inside a pack")
        old_digest.update(old)
        new_digest.update(new)
        if old != new:
            if physical - equal_start >= BLOCK:
                spans.append((equal_start, equal_start, physical - equal_start))
            equal_start = physical + PACK
        sector = video_span(old)
        if sector is None:
            require(old == new, "Prepared Clockwork movie edits a non-video pack")
            continue
        head, tail = sector
        logical_stop = logical + tail - head
        cursor = 0
        while index < len(PICTURES):
            start, stop = PICTURES[index]
            if logical_stop <= start:
                break
            low = head + max(logical, start) - logical
            high = head + min(logical_stop, stop) - logical
            require(cursor <= low < high <= tail, "Clockwork MPEG-2 approved picture geometry changed", "source_changed")
            require(old[cursor:low] == new[cursor:low], "Prepared Clockwork movie edits an unapproved sector range")
            old_picture.extend(old[low:high])
            new_picture.extend(new[low:high])
            cursor = high
            if logical_stop < stop:
                break
            require(len(new_picture) == stop - start, "Clockwork picture extent has been truncated")
            changed += verify_picture(old_picture, new_picture)
            old_picture.clear()
            new_picture.clear()
            index += 1
        require(old[cursor:] == new[cursor:], "Prepared Clockwork movie edits an unapproved sector range")
        logical = logical_stop
    tail, proposed = before.read(4), after.read(4)
    require(tail == proposed == MARK + b"\xb9" and not before.read(1) and not after.read(1),
            "Clockwork MPEG-2 end extent differs")
    old_digest.update(tail)
    new_digest.update(proposed)
    require(index == len(PICTURES) and changed > 0, "Prepared Clockwork movie contains no approved change")
    require(old_digest.hexdigest() == STOCK, "Clockwork captured movie SHA-256 differs", "source_changed")
    require(new_digest.hexdigest() == expected["sha256"], "Prepared Clockwork upload SHA-256 differs", "upload_changed")
    if SIZE - equal_start >= BLOCK:
        spans.append((equal_start, equal_start, SIZE - equal_start))
    return tuple(spans)


def admit_clockwork_movie(plan, outputs, originals, extras, checkpoint, *, profile):
    candidate = select_upload(plan, extras)
    if candidate is None:
        return extras
    require(profile and (profile.get("profile_id"), profile.get("version")) in (PROFILE, ('profile_clockwork_ley_line:windows-en-qualified-shared-ge-prepared-mpeg2-v1', '1.4.1')),
            "Use the exact Clockwork prepared MPEG-2 recipe", "lineage")
    matches = [row for row in outputs if row["name"] == FILM]
    require(len(matches) == 1 and (matches[0]["size"], matches[0]["sha256"]) == (SIZE, STOCK),
            "Prepared movie would overwrite a regular native edit", "conflict")
    original, uploaded = originals[FILM], candidate["source"]
    with (open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as before,
          open_readonly(uploaded.parent, uploaded.name, prevent_changes=True, writable_parents=True) as after):
        ranges = verify_mpeg2(before, after, candidate, checkpoint)
    matches[0].update(path=uploaded, size=SIZE, sha256=candidate["sha256"], copy_ranges=ranges)
    return [row for row in extras if row is not candidate]
