# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative detached transport for Edo GAME2/3 and GAME7 galleries."""
from hashlib import sha256

from plugins.vn_dwpack.archive import HEADER, ROW, directory, member_data
from plugins.vn_hakuoki_gallery.gallery_tid import GalleryTid
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact

from . import edo_game6_gallery103_stock as previous
from . import edo_game6_story_stock as story


OWNER = "profile_hakuoki_edo_blossoms:windows-733340-en-"
GAME2, GAME3, GAME7 = "data/GAME00002.pac", "data/GAME00003.pac", "data/GAME00007.pac"
IDENTITIES = {
    (OWNER+"game2-game3-gallery-and-selected-story", "2.16.0"): (GAME2, GAME3),
    (OWNER+"game7-gallery-and-selected-story", "2.17.0"): (GAME7,),
}
PINS = {
    story.STORY: story.PINS[story.STORY],
    GAME2: {"size": 1_576_179_311, "sha256": "264fdbaa9b7e388c4aa0f33c3f1d731cc89006ba7ad7f1cbf6993f4d789bb689"},
    GAME3: {"size": 1_574_329_948, "sha256": "3e74c3ae3b10c18d129be9934bd9eb25a677150867db510ba1938417c8f66a9d"},
    GAME7: {"size": 1_454_269_662, "sha256": "cc8ea4207c8b71dbbaa164e5ec78143f89d7ca2355a18df0c91bd3702f75d175"},
}
TABLES = {
    GAME2: (2, "037a5e02187aafd2da82577c375b7940d9dba2e1eb6fc3841f95c8d62a55c683", 438, 438),
    GAME3: (3, "87fe506e8c33981a7284cf23d7f721357d774df0e9621484d35e74defbbed9a4", 678, 2127),
    GAME7: (7, "684107babe6c520cd1f5ecc33eb464a614c0c81384ccf5acbfae517f1e84efac", 986, 2309),
}
PNG = "adv/parts/icon.png"
RASTER_ID = "vn_hakuoki_edo_gallery_index:partition-gallery-pac-raster"
require = story.require


def selected(profile, plan, outputs, extras):
    parts = IDENTITIES.get((profile.get("profile_id"), profile.get("version")))
    if parts is None:
        return None
    expected = {story.STORY, *parts}
    files = plan["files"]
    rules = profile["sources"]
    require(not extras and len(files) == len(outputs) == len(rules) == len(expected))
    require(expected == {row["name"] for row in files} == {row["name"] for row in outputs}
            == {row["name"] for row in rules})
    for row in files:
        name = row["name"]
        if row["path"] != name or any(row[key] != value for key, value in PINS[name].items()):
            raise PatchError("source_changed")
    sources = {row["name"]: row for row in rules}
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
    for name in parts:
        spec = sources[name]
        part, table_sha, parents, count = TABLES[name]
        require(spec["archive"] == {"codec_id": RASTER_ID if part == 7 else ID, "version": "1.0.0",
                                   "config": {"variant": VARIANT, "part": part, "table_sha256": table_sha}})
        expected_rules = [{"pattern": "*.tid", "kind": "image",
            "codec": {"codec_id": "vn_hakuoki_gallery:tid", "version": "0.1.0", "config": story.IMAGE_CONFIG}}]
        if part == 7:
            expected_rules.append({"pattern": PNG, "kind": "image",
                "codec": {"codec_id": "resource_loose_raster:raster", "version": "1.0.0", "config": {"format": "png"}}})
        require(spec["rules"] == expected_rules and source_tables[part][0] == table_sha)
        catalogue = archive.table(part)
        require(catalogue["stock"] == PINS[name]["sha256"] and catalogue["count"] == count
                and len(catalogue["parents"]) == parents)
        allowed[name] = catalogue["parents"]
    return allowed


def direct_tid(before, after, spec):
    logical, name, offset, extent, header = spec
    require(logical is None and name is None and offset == 0 and header
            and extent == len(before) == len(after) and before != after
            and before[:128] == after[:128] and sha256(before[:128]).hexdigest() == header)
    codec = GalleryTid()
    initial = codec.decode(before, story.IMAGE_CONFIG)
    changed = codec.decode(after, story.IMAGE_CONFIG)
    require([(frame.frame_id, frame.width, frame.height) for frame in initial.frames] ==
            [(frame.frame_id, frame.width, frame.height) for frame in changed.frames])


def native_change(name, allow_png, leaves, before, after):
    require(bool(leaves))
    if leaves[0][0] is not None:
        require(all(row[0] is not None for row in leaves))
        allowed = {nested: {"extent": size, "header_sha256": header}
                   for _, nested, _, size, header in leaves}
        previous.validate_nested(before, after, allowed)
    elif name == PNG and allow_png:
        from plugins.vn_hakuoki_edo_gallery_index.edo_game7_raster_archive import PNGSHA, decode_png

        require(sha256(before).hexdigest() == PNGSHA and before != after
                and leaves == [[None, None, 0, len(before), None]])
        decode_png(after)
    else:
        require(len(leaves) == 1 and name.endswith(".tid"))
        direct_tid(before, after, leaves[0])


def copies(original, target, original_size, output_size, catalogue, *, allow_png, checkpoint):
    from plugins.vn_hakuoki_edo_gallery_index.archive import packed_digest

    old, base, _ = directory(original)
    new, next_base, _ = directory(target)
    require(len(old) == len(new) == len(catalogue) and base == next_base
            and exact(original, 0, HEADER.size) == exact(target, 0, HEADER.size))
    spans = []
    before_end = after_end = base
    for ordinal, (before, after, rule) in enumerate(zip(old, new, catalogue, strict=True)):
        checkpoint()
        name, expanded, flag, packed_sha, leaves = rule
        require(before.name == after.name == name and before.expanded == expanded
                and before.compressed == after.compressed == flag == 1
                and before.offset == before_end and after.offset == after_end)
        if name != PNG or not allow_png:
            require(after.expanded == expanded)
        seek = HEADER.size + ordinal * ROW.size
        require(exact(original, seek, 272) == exact(target, seek, 272))
        require(packed_digest(original, before.offset, before.stored) == packed_sha)
        unchanged = before.stored == after.stored and packed_digest(target, after.offset, after.stored) == packed_sha
        if unchanged:
            require(exact(original, seek, ROW.size-4) == exact(target, seek, ROW.size-4))
            previous.merge(spans, before.offset, after.offset, before.stored)
        else:
            native_change(name, allow_png, leaves, member_data(original, before), member_data(target, after))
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
    spans = copies(original, target, original_size, output_size, admission[name],
                  allow_png=name == GAME7, checkpoint=checkpoint)
    result = encode(original, target, output, original_size, output_size, spans, checkpoint)
    if (result["literal_bytes"] or result["original_sha256"] != item["original"]["sha256"]
            or result["output_sha256"] != item["output"]["sha256"]):
        raise PatchError("output_changed")
    return result
