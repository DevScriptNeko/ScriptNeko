# SPDX-License-Identifier: GPL-3.0-only
"""Detached stock-only transport for exact Edo 2.15 direct TID galleries."""
from hashlib import sha256

from plugins.vn_dwpack.archive import HEADER, ROW, directory, member_data
from plugins.vn_hakuoki_gallery.gallery_tid import GalleryTid
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact

from . import edo_game6_gallery103_stock as previous
from . import edo_game6_story_stock as story


IDENTITY = ("profile_hakuoki_edo_blossoms:windows-733340-en-game0-game1-gallery-and-selected-story", "2.15.0")
GAME0, GAME1 = "data/GAME00000.pac", "data/GAME00001.pac"
PINS = {
    story.STORY: story.PINS[story.STORY],
    GAME0: {"size": 1_585_042_803, "sha256": "2f426f30454b61d4eae4531a6b9411d87efcd56dcd625f91fcf153188862f3ba"},
    GAME1: {"size": 1_579_257_362, "sha256": "a53af2e6ef63a30f5b954c2d11f570fe8bc09985a4c066c9ce50ac91495fc315"},
}
TABLES = {
    GAME0: (0, "f67417509f44eb24c52559b1632832d38b5f01cb31f4c2cca625814a36fc3a66", 304),
    GAME1: (1, "025a1bf8ff28e109802ffee387fff32a8b2113cd379f13cf91196e353d89a715", 136),
}
require = story.require


def selected(profile, plan, outputs, extras):
    if (profile.get("profile_id"), profile.get("version")) != IDENTITY:
        return None
    inputs = plan["files"]
    require(not extras and len(inputs) == len(outputs) == len(profile["sources"]) == len(PINS))
    require(set(PINS) == {row["name"] for row in inputs} == {row["name"] for row in outputs}
            == {row["name"] for row in profile["sources"]})
    for row in inputs:
        name = row["name"]
        if row["path"] != name or any(row[key] != value for key, value in PINS[name].items()):
            raise PatchError("source_changed")
    sources = {row["name"]: row for row in profile["sources"]}
    require(all(row.get("sha256") == PINS[name]["sha256"] for name, row in sources.items()))
    require(sources[story.STORY]["archive"] == {"codec_id": "vn_dwpack:archive", "version": "1.0.0",
                                               "config": story.PAC_CONFIG})
    require(sources[story.STORY]["rules"] == [{"pattern": story.STORY_LEAF, "kind": "dialogue",
        "codec": {"codec_id": "vn_hakuoki_fixed_controls:edo-exact-english-story-quote-interiors",
                  "version": "1.0.0", "config": story.STORY_CONFIG}}])
    from plugins.vn_hakuoki_edo_gallery_index.archive import EdoGalleryArchive, ID, VARIANT
    from plugins.vn_hakuoki_edo_gallery_index.tables import TABLES as source_tables

    archive = EdoGalleryArchive(source_tables)
    allowed = {}
    for name, (part, table_sha, count) in TABLES.items():
        spec = sources[name]
        require(spec["archive"] == {"codec_id": ID, "version": "1.0.0",
                                   "config": {"variant": VARIANT, "part": part, "table_sha256": table_sha}})
        require(spec["rules"] == [{"pattern": "*.tid", "kind": "image",
            "codec": {"codec_id": "vn_hakuoki_gallery:tid", "version": "0.1.0", "config": story.IMAGE_CONFIG}}])
        require(source_tables[part][0] == table_sha)
        catalogue = archive.table(part)
        require(catalogue["stock"] == PINS[name]["sha256"] and catalogue["count"] == len(catalogue["parents"]) == count)
        allowed[name] = catalogue["parents"]
    return allowed


def direct(before, after, spec):
    logical, name, offset, extent, header = spec
    require(logical is None and name is None and offset == 0 and header
            and extent == len(before) == len(after) and before != after
            and before[:128] == after[:128] and sha256(before[:128]).hexdigest() == header)
    codec = GalleryTid()
    initial = codec.decode(before, story.IMAGE_CONFIG)
    changed = codec.decode(after, story.IMAGE_CONFIG)
    require([(frame.frame_id, frame.width, frame.height) for frame in initial.frames] ==
            [(frame.frame_id, frame.width, frame.height) for frame in changed.frames])


def copies(original, target, original_size, output_size, catalogue, checkpoint):
    from plugins.vn_hakuoki_edo_gallery_index.archive import packed_digest

    old, base, _ = directory(original)
    new, next_base, _ = directory(target)
    require(len(old) == len(new) == len(catalogue) and base == next_base and
            exact(original, 0, HEADER.size) == exact(target, 0, HEADER.size))
    spans = []
    before_end = after_end = base
    for ordinal, (before, after, rule) in enumerate(zip(old, new, catalogue, strict=True)):
        checkpoint()
        name, expanded, flag, packed_sha, leaves = rule
        require(name.endswith(".tid") and before.name == after.name == name and before.expanded == after.expanded == expanded
                and before.compressed == after.compressed == flag == 1
                and before.offset == before_end and after.offset == after_end and len(leaves) == 1)
        seek = HEADER.size + ordinal * ROW.size
        require(exact(original, seek, 272) == exact(target, seek, 272))
        require(packed_digest(original, before.offset, before.stored) == packed_sha)
        unchanged = before.stored == after.stored and packed_digest(target, after.offset, after.stored) == packed_sha
        if unchanged:
            require(exact(original, seek, ROW.size-4) == exact(target, seek, ROW.size-4))
            previous.merge(spans, before.offset, after.offset, before.stored)
        else:
            direct(member_data(original, before), member_data(target, after), leaves[0])
        before_end += before.stored
        after_end += after.stored
    require((before_end, after_end) == (original_size, output_size))
    return spans


def write(item, original, target, output, admission, checkpoint):
    name = item["name"]
    require(name in PINS and item["original"] == PINS[name] and item["path"] == name)
    if name == story.STORY:
        return story.write(item, original, target, output, checkpoint)
    size_before, size_after = item["original"]["size"], item["output"]["size"]
    spans = copies(original, target, size_before, size_after, admission[name], checkpoint)
    result = encode(original, target, output, size_before, size_after, spans, checkpoint)
    if (result["literal_bytes"] or result["original_sha256"] != item["original"]["sha256"]
            or result["output_sha256"] != item["output"]["sha256"]):
        raise PatchError("output_changed")
    return result
