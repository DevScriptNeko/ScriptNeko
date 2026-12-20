# SPDX-License-Identifier: GPL-3.0-only
"""Composable Until Then shared-media registration and exact source rules."""
from copy import deepcopy

from scriptneko.sdk import RasterImageCodec

from .lrc import CONFIG as LRC_CONFIG, FORMAT_ID as LRC_FORMAT, UntilThenLRC

PCK = "UntilThen.pck"
PIN = "303f6f2bba7e912b9868437ec75811c7a46c657e999f8032a6a0823b867b6ef0"
LRC_MEMBERS = (
    "modules/rhythm-minigame/assets/maps/Auld Lang Syne/AuldLangSyne.lrc",
    "modules/rhythm-minigame/assets/maps/Bahay Kubo/Bahay-Kubo.lrc",
    "modules/rhythm-minigame/assets/maps/LeronLeronSinta/Leron-Leron-Sinta.lrc",
)
ICON_MEMBER = "assets/meta/icon.png"
PNG_ID = "vn_godot_container:until-then-loose-png"
PNG_CONFIG = {"format": "png"}
ARCHIVE_ID = "vn_godot_container:pck"


def register_shared_media(context):
    context.register_format(UntilThenLRC())
    context.register_image_codec(RasterImageCodec(PNG_ID, "1.0.0"))


def extend_manifest(manifest):
    """Return provider declarations while preserving other format additions."""
    if manifest.get("id") != "vn_godot_container":
        raise ValueError("Shared Until Then media belongs to the Godot container provider")
    result = deepcopy(manifest)
    for field, value in (("capabilities", "formats"), ("formats", LRC_FORMAT), ("image_codecs", PNG_ID)):
        entries = result.setdefault(field, [])
        if value not in entries:
            entries.append(value)
    return result


def exact_rules():
    return [
        *(dict(pattern=member, kind="dialogue",
               codec=dict(codec_id=LRC_FORMAT, version="1.0.0", config=dict(LRC_CONFIG)))
          for member in LRC_MEMBERS),
        dict(pattern=ICON_MEMBER, kind="image",
             codec=dict(codec_id=PNG_ID, version="1.0.0", config=dict(PNG_CONFIG))),
    ]


def extend_source(source):
    """Add shared karaoke and icon to the same pinned PCK as locale resources."""
    if source.get("name") != PCK or source.get("sha256") != PIN:
        raise ValueError("Shared media rules require the verified Until Then PCK identity")
    result = deepcopy(source)
    archive = result["archive"]
    config = archive["config"]
    if (archive["codec_id"] != ARCHIVE_ID or "projection_suffixes" not in config
            or not isinstance(config["projection_suffixes"], (list, tuple))):
        raise ValueError("Shared media requires the existing plain PCK suffix projection")
    config["projection_suffixes"] = sorted(set(config["projection_suffixes"]) | {".lrc", ".png"})
    additions = exact_rules()
    by_path = {item["pattern"]: item for item in additions}
    remaining = []
    for existing in result["rules"]:
        match = by_path.get(existing["pattern"])
        if match is None:
            remaining.append(existing)
        elif match != existing:
            raise ValueError("A shared media path already has a different exact selector")
    # Make the exact shared paths authoritative even if other staging adds a
    # generic passthrough or a broader rule for these suffixes.
    result["rules"] = additions + remaining
    return result
