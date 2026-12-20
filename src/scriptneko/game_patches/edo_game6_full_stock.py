# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only transport for the exact full Edo GAME6 catalogue."""
from . import edo_game6_gallery103_stock as shared
from . import edo_game6_story_stock as stock


IDENTITY = ("profile_hakuoki_edo_blossoms:windows-733340-en-game6-exact-gallery-all", "2.13.0")
TABLE = "0f087cc282b1172d3bab60cd3cf739444d7c45a36c556de2aeb457e6edb52f32"


def selected(profile, plan, outputs, extras):
    if (profile.get("profile_id"), profile.get("version")) != IDENTITY:
        return None
    stock.validate_plan(plan, outputs, extras)
    from plugins.vn_hakuoki_edo_game6_index.edo_game6_archive import CONFIG, ID, scope

    sources = {row["name"]: row for row in profile["sources"]}
    stock.require(len(profile["sources"]) == 2 and set(sources) == set(stock.PINS))
    gallery = sources[stock.GALLERY]
    story = sources[stock.STORY]
    stock.require(CONFIG["table_sha256"] == TABLE and gallery["archive"] ==
                  {"codec_id": ID, "version": "1.0.0", "config": CONFIG})
    stock.require(gallery["rules"] == [{"pattern": "gallery/*", "kind": "image",
        "codec": {"codec_id": "vn_hakuoki_gallery:tid", "version": "0.1.0", "config": stock.IMAGE_CONFIG}}])
    stock.require(story["rules"] == [{"pattern": stock.STORY_LEAF, "kind": "dialogue",
        "codec": {"codec_id": "vn_hakuoki_fixed_controls:edo-exact-english-story-quote-interiors",
                  "version": "1.0.0", "config": stock.STORY_CONFIG}}])
    leaves = [{"outer": outer, "nested": nested, "extent": size, "header_sha256": header}
              for outer, _parent_size, _packed_sha256, rows in scope()
              for _ordinal, nested, _offset, size, header in rows]
    stock.require(len(leaves) == 5012)
    return leaves


def write(item, original, target, output, leaves, checkpoint):
    return shared.write(item, original, target, output, leaves, checkpoint)
