# SPDX-License-Identifier: GPL-3.0-only
"""Detached stock-only writer for exact Edo 2.14 GAME4, GAME5 and selected story."""
from plugins.vn_dwpack.archive import HEADER, ROW, directory, member_data
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact

from . import edo_game6_gallery103_stock as previous
from . import edo_game6_story_stock as story


IDENTITY = ("profile_hakuoki_edo_blossoms:windows-733340-en-game4-game5-gallery-and-selected-story", "2.14.0")
GAME4, GAME5 = "data/GAME00004.pac", "data/GAME00005.pac"
PINS = {
    story.STORY: story.PINS[story.STORY],
    GAME4: {"size": 1_574_184_677, "sha256": "8608b674eb896475cc7cdd91b14088151d5a35a145bfb143e7a5cde08d572857"},
    GAME5: {"size": 1_579_576_775, "sha256": "284626f0fd38c177b1c7e63feb1d77a4e7b06e1fb19b5ecc83253bde414284f0"},
}
TABLES = {
    GAME4: (4, "657fbe7902353a1917bcdb2df1dbe6708ccd3f8f38b5e9f067d2f352e272e373", 475, 6273),
    GAME5: (5, "492386cba6c354c5206beb847fcef984682437685e69406e9431feaca4459c5b", 252, 3192),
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
    for name, (part, table_sha, parents, leaves) in TABLES.items():
        spec = sources[name]
        require(spec["archive"] == {"codec_id": ID, "version": "1.0.0",
                                   "config": {"variant": VARIANT, "part": part, "table_sha256": table_sha}})
        require(spec["rules"] == [{"pattern": "gallery/*", "kind": "image",
            "codec": {"codec_id": "vn_hakuoki_gallery:tid", "version": "0.1.0", "config": story.IMAGE_CONFIG}}])
        require(source_tables[part][0] == table_sha)
        catalogue = archive.table(part)
        require(catalogue["stock"] == PINS[name]["sha256"] and catalogue["count"] == leaves
                and len(catalogue["parents"]) == parents)
        allowed[name] = catalogue["parents"]
    return allowed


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
        require(before.name == after.name == name and before.expanded == after.expanded == expanded
                and before.compressed == after.compressed == flag == 1
                and before.offset == before_end and after.offset == after_end)
        seek = HEADER.size + ordinal * ROW.size
        require(exact(original, seek, 272) == exact(target, seek, 272))
        require(packed_digest(original, before.offset, before.stored) == packed_sha)
        unchanged = before.stored == after.stored and packed_digest(target, after.offset, after.stored) == packed_sha
        if unchanged:
            require(exact(original, seek, ROW.size-4) == exact(target, seek, ROW.size-4))
            previous.merge(spans, before.offset, after.offset, before.stored)
        else:
            require(leaves and all(row[0] is not None for row in leaves))
            approved = {name_: {"extent": amount, "header_sha256": header}
                        for _logical, name_, _at, amount, header in leaves}
            previous.validate_nested(member_data(original, before), member_data(target, after), approved)
        before_end += before.stored
        after_end += after.stored
    require((before_end, after_end) == (original_size, output_size))
    return spans


def write(item, original, target, output, admission, checkpoint):
    name = item["name"]
    require(name in PINS and item["original"] == PINS[name] and item["path"] == name)
    if name == story.STORY:
        return story.write(item, original, target, output, checkpoint)
    original_size, output_size = item["original"]["size"], item["output"]["size"]
    spans = copies(original, target, original_size, output_size, admission[name], checkpoint)
    result = encode(original, target, output, original_size, output_size, spans, checkpoint)
    if (result["literal_bytes"] or result["original_sha256"] != item["original"]["sha256"]
            or result["output_sha256"] != item["output"]["sha256"]):
        raise PatchError("output_changed")
    return result
