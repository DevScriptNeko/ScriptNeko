# SPDX-License-Identifier: GPL-3.0-only
"""Admit a prepared opening for the exact Everlasting Summer Steam build."""

from contextlib import ExitStack, contextmanager
from fractions import Fraction
from pathlib import Path
import json
from os import environ
from shutil import disk_usage
from struct import unpack_from
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from .game_patch_cinderella_compact import checked_copy
from .game_patch_everlasting_ogg import (
    INPUT_LIMIT, SKELETON, STOCK_BYTES, STOCK_PATH, STOCK_SHA256, THEORA, VORBIS,
    codecs, frame_is_key, index_entries, read_pages, skeleton_headers, streams,
    theora_headers_and_frames,
)
from .game_patch_sona_media import capture
from .game_patch_everlasting_delta import residual_blocks


MOVIE = STOCK_PATH.as_posix()
PREFIX = "scriptneko-everlasting"
UPLOAD = PREFIX + "/opening.ogv"
SOURCE = {"size": STOCK_BYTES, "sha256": STOCK_SHA256}
PROFILES = {
    ('profile_everlasting_summer_en:steam-windows-en-lossless-images-and-source-roles', '0.9.0'),
    ('profile_everlasting_summer_en:steam-windows-en-opening-window-title-map', '0.8.0'),
    ('profile_everlasting_summer_graphics:steam-windows-ru-opening-window-title-map', '1.8.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-zh-opening-window-title-map', '0.3.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-fr-opening-window-title-map', '0.3.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-it-opening-window-title-map', '0.3.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-pt-opening-window-title-map', '0.3.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-es-opening-window-title-map', '0.3.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-tr-opening-window-title-map', '0.3.0'),
    ('profile_everlasting_summer_en:steam-windows-en-opening-window-title', '0.7.0'),
    ('profile_everlasting_summer_graphics:steam-windows-ru-opening-window-title', '1.7.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-zh-opening-window-title', '0.2.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-fr-opening-window-title', '0.2.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-it-opening-window-title', '0.2.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-pt-opening-window-title', '0.2.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-es-opening-window-title', '0.2.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-tr-opening-window-title', '0.2.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-zh-exact-v1', '0.1.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-fr-exact-v1', '0.1.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-it-exact-v1', '0.1.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-pt-exact-v1', '0.1.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-es-exact-v1', '0.1.0'),
    ('profile_everlasting_summer_extra_locales:steam-windows-tr-exact-v1', '0.1.0'),
    ("profile_everlasting_summer_en:steam-windows-qualified-opening-v5", "0.6.0"),
    ("profile_everlasting_summer_graphics:steam-windows-qualified-opening-v5", "1.6.0"),
}
DECODER_ENV = "SCRIPTNEKO_EVERLASTING_TRUSTED_FFPROBE"
TOOL_PIN = "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


def selections(plan, extras):
    selected = [row for row in extras if row["path"].split("/", 1)[0].casefold() == PREFIX]
    if not selected:
        return None
    require(len(selected) == 1 and selected[0]["path"] == UPLOAD,
            "Select exactly one prepared Everlasting Summer opening", "conflict")
    require(0 < selected[0]["size"] <= INPUT_LIMIT, "The prepared OGV exceeds the supported size", "limit")
    captured = [row for row in plan["files"] if row["name"] == row["path"] == MOVIE]
    require(len(captured) == 1 and all(captured[0].get(key) == value for key, value in SOURCE.items()),
            "Capture the exact Everlasting Summer opening before supplying a replacement", "lineage")
    return selected[0]


def structure(stock, prepared, check):
    try:
        before, after = (streams(read_pages(path, check=check)) for path in (stock, prepared))
        original = codecs(before)
        require(set(original) == {THEORA, VORBIS, SKELETON} and original == codecs(after),
                "Unexpected logical Ogg streams or identities")
        video, audio, skeleton = (original[kind] for kind in (THEORA, VORBIS, SKELETON))
        require([page.raw for page in before[audio]] == [page.raw for page in after[audio]],
                "The original encoded audio changed")
        headers, frames = theora_headers_and_frames(before[video])
        new_headers, new_frames = theora_headers_and_frames(after[video])
        require(headers == new_headers and len(frames) == len(new_frames) == 2696,
                "The video geometry, codec headers or length changed")
        require([(frame_is_key(packet), not packet) for packet in frames] == [
                    (frame_is_key(packet), not packet) for packet in new_frames],
                "Video keyframe or duplicate frame positions changed")
        require(frames != new_frames, "Prepared movie has no encoded change")
        previous = skeleton_headers(before[skeleton])
        current = skeleton_headers(after[skeleton])
        require(previous[0][:64] == current[0][:64] and previous[1:3] == current[1:3],
                "The Skeleton track metadata changed")
        expected_indexes = {video: 34, audio: 42}
        frame_by_offset = {}
        packets = 0
        for page in after[video]:
            if not page.flags & 1:
                frame_by_offset[page.offset] = packets - 3
            packets += sum(size < 255 for size in page.laces)
        for stock_index, new_index in zip(previous[3:], current[3:], strict=True):
            original_track, original_scale, original_entries = index_entries(stock_index)
            track, scale, entries = index_entries(new_index)
            require(track in expected_indexes and stock_index[:42] == new_index[:42] and original_track == track
                    and original_scale == scale and len(entries) == expected_indexes.pop(track)
                    and [time for _, time in original_entries] == [time for _, time in entries],
                    "A Skeleton seek table changed time, count or identity")
            offsets = {page.offset: page for page in after[track]}
            old_offsets = {page.offset: page for page in before[track]}
            for (old_offset, _), (offset, time) in zip(original_entries, entries, strict=True):
                page = offsets.get(offset)
                require(page is not None, "Skeleton seek offset escaped its Ogg stream")
                if track == video:
                    frame = round(Fraction(time * 30, scale))
                    require(not page.flags & 1 and frame_is_key(page.body) and frame_by_offset[offset] == frame,
                            "Video seek point missed its keyframe")
                else:
                    require(page.sequence == old_offsets[old_offset].sequence, "Audio seek point changed its packet")
        size, content = unpack_from("<QQ", current[0], 64)
        require(not expected_indexes and size == prepared.stat().st_size and content == after[video][2].offset,
                "The indexed Ogg content bounds changed")
    except GameAssetError:
        raise
    except (ValueError, StopIteration, IndexError) as error:
        raise GameAssetError("invalid", "Unsupported Everlasting Summer Ogg layout") from error


def probe(path, scratch, tool, check, *args):
    raw = capture(tool, ("-v", "error", "-protocol_whitelist", "file", "-f", "ogg", "-threads", "1",
                         *args, "-of", "json", path), scratch, check, seconds=150, limit=4 * 1024**2)
    try:
        return json.loads(raw)
    except ValueError as error:
        raise GameAssetError("invalid", "Could not read the local Ogg verification output") from error


def validate(stock, candidate, scratch, ffprobe, check):
    structure(stock, candidate, check)
    keys = "stream=index,codec_name,codec_type,width,height,pix_fmt,r_frame_rate,time_base,start_pts,duration_ts"
    jobs = (
        (("-show_entries", keys), "streams", 3),
        (("-select_streams", "v:0", "-show_packets", "-show_entries", "packet=pts,dts,duration"), "packets", 2696),
        (("-select_streams", "a:0", "-show_packets", "-show_entries", "packet=pts,dts,duration"), "packets", 6318),
        (("-select_streams", "v:0", "-show_frames", "-show_entries", "frame=pts,pkt_dts,duration,width,height,pix_fmt"),
         "frames", 2695),
    )
    for args, key, count in jobs:
        old, new = (probe(path, scratch, ffprobe, check, *args).get(key, []) for path in (stock, candidate))
        require(len(old) == count and old == new, "The native Everlasting Summer Ogg timeline changed")


@contextmanager
def configured_probe(check):
    tool = Path(environ.get(DECODER_ENV, ""))
    require(tool.is_absolute() and tool.name.casefold() == "ffprobe.exe",
            "Configure the qualified local Everlasting Summer ffprobe", "decoder_unavailable")
    with ExitStack() as lease:
        try:
            handle = lease.enter_context(open_readonly(tool.parent, tool.name, prevent_changes=True))
            actual = hash_stream(handle, 128 * 1024**2, check)["sha256"]
        except GameAssetError as error:
            if error.code in {"cancelled", "shutdown"}:
                raise
            raise GameAssetError("decoder_unavailable", "Could not verify the qualified local ffprobe") from error
        except (OSError, ValueError) as error:
            raise GameAssetError("decoder_unavailable", "Could not lease the qualified local ffprobe") from error
        require(actual == TOOL_PIN, "The configured Everlasting Summer ffprobe checksum differs", "decoder_unavailable")
        yield tool


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    selected = selections(plan, extras)
    if selected is None:
        yield outputs, extras
        return
    require((canonical_profile_id(profile["profile_id"]), profile["version"]) in PROFILES,
            "Select an exact Everlasting Summer opening recipe", "lineage")
    rows = [row for row in outputs if row["name"] == MOVIE]
    require(len(rows) == 1 and all(rows[0].get(key) == value for key, value in SOURCE.items()) and MOVIE in originals,
            "A prepared opening cannot replace a changed native export", "conflict")
    require(disk_usage(scratch).free > STOCK_BYTES + selected["size"] + 64 * 1024**2,
            "Insufficient space to verify the prepared Everlasting Summer opening", "limit")
    with TemporaryDirectory(dir=scratch, prefix="sn-everlasting-opening-") as directory, configured_probe(check) as tool:
        room = Path(directory)
        stock, candidate = room / "stock.ogv", room / "prepared.ogv"
        checked_copy(originals[MOVIE], stock, SOURCE, STOCK_BYTES, check, code="source_changed")
        expected = {key: selected[key] for key in ("size", "sha256")}
        checked_copy(selected["source"], candidate, expected, INPUT_LIMIT, check, code="upload_changed")
        validate(stock, candidate, room, tool, check)
        blocks = residual_blocks(stock,candidate,check)
        yield ([dict(row, path=candidate, **expected, residual_blocks=blocks) if row["name"] == MOVIE else row for row in outputs],
               [row for row in extras if row is not selected])
