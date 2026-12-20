# SPDX-License-Identifier: GPL-3.0-only
"""Validate prepared videos against the exact English Milk Outside archive."""

from scriptneko.game_patches.reader import hash_stream
from . import game_patch_sound_drop_guard as tools


MEMBERS = {
    "tl/english/images/intro.mkv": (
        "9f4be19812fb9fd396b44a6f6de56f62c7617c9636633502df45af2c9b3e3851", 3228, 4125, "107.754000"),
    "images/end.mkv": (
        "36c325d02f91eaf3e2f42bc6ade84448f154df37c5182780870739e69769d3fd", 590, 905, "23.640000"),
    "images/eyez.mkv": (
        "3e0890eb68a535e582fe950bcf721c37b9f222dc044463a354ead42b08a062b0", 59, 76, "1.984000"),
}


def pin_file(path, check):
    with path.open("rb") as stream:
        return hash_stream(stream, 224 * 1024**2, check)["sha256"]


def validate(original, candidate, member, room, check, binaries):
    require = tools.require
    require(member in MEMBERS, "Unsupported movie route")
    pin, video_frames, audio_packets, duration = MEMBERS[member]
    for path in (original, candidate):
        require(0 < path.stat().st_size <= 224 * 1024**2, "Movie exceeds the bounded size", "limit")
    require(pin_file(original, check) == pin, "Prepared movie does not match the exact original route", "lineage")
    require(pin_file(candidate, check) != pin, "Prepared movie must differ from the original")
    for path in (original, candidate):
        tools.matroska(path)
    old, new = [tools.probe(path, room, binaries, check, ["-show_format", "-show_streams", "-show_chapters"],
                            maximum=128 * 1024) for path in (original, candidate)]
    require(old.get("chapters") == new.get("chapters") == [], "Native movie chapter mismatch")
    format_keys = ("format_name", "start_time", "duration", "nb_streams", "nb_programs")
    require(tools.identity(old["format"], format_keys) == tools.identity(new["format"], format_keys)
            and new["format"]["duration"] == duration, "Native movie duration or stream count changed")
    require(tools.tags(old["format"]) == tools.tags(new["format"]), "Native movie metadata changed")
    require(len(old["streams"]) == len(new["streams"]) == 2
            and [v["codec_name"] for v in old["streams"]] == ["vp9", "mp3"], "Unexpected movie streams")
    for before, after in zip(old["streams"], new["streams"], strict=True):
        shared = ("index", "codec_type", "codec_name", "time_base", "start_pts", "disposition")
        kind = (("width", "height", "pix_fmt", "sample_aspect_ratio", "color_range", "color_space",
                 "color_transfer", "color_primaries", "profile") if before["codec_type"] == "video" else
                ("channels", "sample_rate", "channel_layout", "extradata_size", "extradata_hash"))
        fields = [f"{key} ({before.get(key)!r} → {after.get(key)!r})" for key in shared + kind
                  if before.get(key) != after.get(key)]
        if tools.tags(before) != tools.tags(after):
            fields.append("tags")
        require(not fields, f'Native {before["codec_type"]} stream metadata changed: {", ".join(fields)}')
    for selector, count in (("v:0", video_frames), ("a:0", audio_packets)):
        entries = "packet=pts,dts,duration"
        if selector == "a:0":
            entries += ",flags,data_hash,size"
            entries += ":packet_side_data=side_data_type,skip_samples,discard_padding,skip_reason,discard_reason"
        before, after = [tools.probe(path, room, binaries, check,
                                    ["-select_streams", selector, "-show_entries", entries]).get("packets", [])
                         for path in (original, candidate)]
        require(len(before) == count and before == after, "Native encoded audio, packet timing or trimming changed")
    decoded = [frame_records(path, room, check, binaries[0]) for path in (original, candidate)]
    require(all(len(rows) == video_frames for rows in decoded), "Native decoded frame count changed")
    require([row[:5] for row in decoded[0]] == [row[:5] for row in decoded[1]], "Native decoded frame timing changed")
    changed = sum(before[5] != after[5] for before, after in zip(*decoded, strict=True))
    require(changed > 0, "Prepared movie has no decoded edit")
    return {"video_frames": video_frames, "audio_packets": audio_packets, "changed_frames": changed,
            "native_audio_bytes_and_clocks_exact": True, "native_stream_geometry_and_clocks_exact": True}


def frame_records(path, room, check, ffmpeg):
    output = tools.capture(ffmpeg, ["-nostdin", "-v", "error", "-xerror", "-err_detect", "explode", "-copyts",
        "-protocol_whitelist", "file", "-f", "matroska", "-threads", "4", "-i", path, "-map", "0:v:0",
        "-fps_mode", "passthrough", "-enc_time_base:v", "1/1000", "-c:v", "rawvideo", "-threads:v", "1",
        "-f", "framehash", "-hash", "sha256", "-"], room, check, seconds=300, maximum=1024**2)
    tools.require(b"#tb 0: 1/1000" in output, "Native frame clock unit changed")
    rows = [tuple(part.strip() for part in line.split(b",")) for line in output.splitlines()
            if not line.startswith(b"#")]
    tools.require(all(len(row) == 6 and row[0] == b"0" and row[4] == b"3110400" for row in rows),
                  "Unexpected decoded native frame geometry")
    return rows

