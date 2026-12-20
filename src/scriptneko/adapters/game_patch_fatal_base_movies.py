# SPDX-License-Identifier: GPL-3.0-only
"""Admit edited material for five named members of Fatal Twelve's stock movies.rpa."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError
from .game_patch_cinderella_compact import checked_copy, evidence
from .game_patch_kanon_openings import trace, trusted_tool
from .game_patch_fatal_en_opening import FORMAT, PINS, TOOLS, fields_equal, require, tags_same, unprotected_matroska


from .game_patch_fatal_en_opening import JPEG_PROFILE, PROFILE_UI, SIX_PROFILE as PROFILE
PREFIX = "scriptneko-fatal-base-movies/"
CARRIER = "game/movies.rpa"
PIN = {"size": 195_567_485, "sha256": "4574c9d0e40de049a4939f6511eb7e82cc581595319a8a19a3aebb2c51555635"}
# Type, video codec, playback duration, video frames, audio packets, retained compressed VP8 prefix.
MOVIES = {
    "ED_BAD.mkv": (b"matroska", "theora", "74.300000", 2061, 3534, 0),
    "ED_MHR_UNH.mkv": (b"matroska", "theora", "259.192000", 7411, 15081, 0),
    "ED_TRUE.mkv": (b"matroska", "theora", "256.055000", 7392, 16414, 0),
    "OP.mkv": (b"matroska", "vp8", "102.002000", 3057, 6144, 2819),
    "sp_logo_reveal.webm": (b"webm", "vp8", "5.960000", 150, 283, 124),
}
MAX_MOVIE = 160 * 1024**2
MAX_OUTPUT = 800 * 1024**2


def select_uploads(plan, extras):
    requested = [row for row in extras if row["path"].split("/", 1)[0].casefold() == PREFIX[:-1]]
    if not requested:
        return {}
    pins = {row["name"]: evidence(row) for row in plan["files"] if row["name"] == row["path"]}
    require(pins.get(CARRIER) == PIN and all(pins.get(name) == expected for name, expected in PINS.items()),
            "Capture the exact stock Fatal Twelve English archives and base movies.rpa", "lineage")
    chosen = {}
    for row in requested:
        name = row["path"].removeprefix(PREFIX)
        require(row["path"].startswith(PREFIX) and name in MOVIES and name not in chosen,
                "Select a unique qualified Fatal Twelve movie member", "conflict")
        require(0 < row["size"] <= MAX_MOVIE, "Prepared Fatal Twelve base movie exceeds its allowed size", "limit")
        chosen[name] = row
    return chosen


def gather(probe, path, folder, prefix, check):
    start = ("-v", "error", "-max_alloc", "67108864", "-protocol_whitelist", "file", "-f", "matroska")
    end = ("-of", "json", "-i", path)
    report = json.loads(trace(probe, (*start, "-show_format", "-show_streams", "-show_chapters", "-show_data_hash",
                            "sha256", *end), folder / (prefix + "-metadata.json"), check))
    listed = "packet=stream_index,pts,dts,duration,size,flags,data_hash"
    report["packets"] = json.loads(trace(probe, (*start, "-show_packets", "-show_data_hash", "sha256",
                                   "-show_entries", listed, *end), folder / (prefix + "-packets.json"), check))["packets"]
    return report


def frames(decoder, path, log, check):
    # Reduce decoded output to a small fingerprint after strict full resolution decode.
    args = ("-v", "error", "-nostdin", "-xerror", "-err_detect", "explode", "-max_alloc", "67108864",
            "-protocol_whitelist", "file", "-f", "matroska", "-threads", "2", "-copyts",
            "-i", path, "-map", "0:v:0", "-an", "-vf", "scale=32:18:flags=area", "-fps_mode", "passthrough",
            "-enc_time_base:v", "demux", "-threads:v", "1", "-f", "framehash", "-hash", "sha256", "-")
    lines = trace(decoder, args, log, check).splitlines()
    return [tuple(part.strip() for part in line.split(b",")) for line in lines if line and not line.startswith(b"#")]


def validate_movie(tools, before, after, details, room, check):
    doc_type, video, duration, video_count, audio_count, preserved = details
    code_id = b"V_THEORA" if video == "theora" else b"V_VP8"
    unprotected_matroska(before, doc_type=doc_type, video_id=code_id)
    unprotected_matroska(after, doc_type=doc_type, video_id=code_id)
    probe, decoder = tools
    a, b = (gather(probe, path, room, label, check)
            for path, label in ((before, "before"), (after, "after")))
    require(a.get("chapters") == b.get("chapters") == [] and len(a["streams"]) == len(b["streams"]) == 2,
            "Fatal Twelve base movie stream or chapter topology changed")
    shape = ("format_name", "start_time", "duration", "nb_streams")
    require(fields_equal(a["format"], b["format"], shape) and a["format"]["duration"] == duration,
            "Fatal Twelve base movie duration changed")
    tags_same(a["format"], b["format"], {"encoder"})
    common = ("codec_type", "codec_name", "index", "start_pts", "time_base", "disposition")
    video_keys = common + ("width", "height", "pix_fmt", "avg_frame_rate", "sample_aspect_ratio", "display_aspect_ratio",
                           "color_range", "color_space", "color_transfer", "color_primaries", "chroma_location")
    sound_keys = common + ("sample_rate", "channels", "channel_layout", "extradata_hash", "extradata_size")
    require([row["codec_name"] for row in a["streams"]] == [video, "vorbis"]
            and (a["streams"][0]["width"], a["streams"][0]["height"]) == (1280, 720),
            "Exact native Fatal Twelve media codecs or geometry are unavailable")
    for old, new, keys in zip(a["streams"], b["streams"], (video_keys, sound_keys), strict=True):
        require(fields_equal(old, new, keys), "Fatal Twelve base movie stream properties changed")
        tags_same(old, new, {"encoder", "duration"})
    changed = False
    clocks = ("pts", "dts", "duration")
    payload = ("flags", "size", "data_hash")
    require(all(len(data["packets"]) == video_count + audio_count for data in (a, b)),
            "Fatal Twelve base movie contains foreign or missing packets")
    for stream, amount in enumerate((video_count, audio_count)):
        stock, prepared = ([row for row in group["packets"] if row["stream_index"] == stream] for group in (a, b))
        require(len(stock) == len(prepared) == amount, "Fatal Twelve base movie packet count changed")
        for ordinal, (old, new) in enumerate(zip(stock, prepared, strict=True)):
            check()
            require(fields_equal(old, new, clocks), "Fatal Twelve base movie packet clock changed")
            if stream == 1 or ordinal < preserved:
                require(fields_equal(old, new, payload), "Original Vorbis or retained VP8 packets changed")
            else:
                changed |= not fields_equal(old, new, ("size", "data_hash"))
    require(changed, "Prepared Fatal Twelve base movie has no changed video payload")
    source, modified = (frames(decoder, path, room / label, check) for path, label in
                        ((before, "before.frames"), (after, "after.frames")))
    require(len(source) == len(modified) == video_count and source[:preserved] == modified[:preserved]
            and all(len(x) == len(y) == 6 and x[:-1] == y[:-1] for x, y in zip(source, modified, strict=True)),
            "Decoded Fatal Twelve frame timing or retained VP8 frames changed")


def members(index):
    result = {item.name.removeprefix("movies/"): item for item in index.members if item.name.startswith("movies/")}
    require(set(result) == MOVIES.keys() and len(result) == len(index.members) and
            all(0 < row.size <= MAX_MOVIE for row in result.values()),
            "The stock Fatal Twelve base movie table does not contain the five exact admitted paths", "lineage")
    return result


def write_member(codec, source, index, item, path):
    with path.open("xb") as stream:
        codec.read_member(source, index, item.key, stream, FORMAT)


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = select_uploads(plan, extras)
    if not chosen:
        yield outputs, extras
        return
    require((profile["profile_id"], profile["version"]) in (PROFILE, JPEG_PROFILE, PROFILE_UI),
            "Select the Fatal Twelve six-movie English recipe", "lineage")
    row = next((item for item in outputs if item["name"] == CARRIER), None)
    require(row is not None and evidence(row) == PIN and CARRIER in originals,
            "The sealed SDK export has already altered Fatal Twelve base movies.rpa", "conflict")
    original = Path(originals[CARRIER])
    with TemporaryDirectory(dir=scratch, prefix="sn-fatal-en-base-carriers-") as temporary, ExitStack() as close:
        root = Path(temporary)
        tools = tuple(close.enter_context(trusted_tool(name, pin, check)) for name, pin in TOOLS)
        rebuilt = root / "movies.rpa"
        donor_paths = {}
        with runtime.plugins.operation("vn_renpy_container", invocation=_scope()) as context:
            codec = context.archive_codecs["vn_renpy_container:rpa3-py2"]
            with open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as original_file:
                require(hash_stream(original_file, PIN["size"], check) == PIN,
                        "The captured Fatal Twelve base archive changed", "source_changed")
                original_file.seek(0)
                native = codec.inspect(original_file, FORMAT)
                parts = members(native)
                for ordinal, (name, item) in enumerate(chosen.items()):
                    check()
                    room = root / str(ordinal)
                    room.mkdir()
                    stock, donor = room / "stock.movie", room / "prepared.movie"
                    checked_copy(item["source"], donor, evidence(item), MAX_MOVIE, check, code="upload_changed")
                    write_member(codec, original_file, native, parts[name], stock)
                    try:
                        validate_movie(tools, stock, donor, MOVIES[name], room, check)
                    except GameAssetError:
                        raise
                    except (OSError, ValueError, TypeError, KeyError) as error:
                        raise GameAssetError("invalid", "Prepared Fatal Twelve base movie failed native validation") from error
                    stock.unlink()
                    donor_paths[name] = donor
                with ExitStack() as inputs, rebuilt.open("xb") as target:
                    streams = {parts[name].key: inputs.enter_context(path.open("rb"))
                               for name, path in donor_paths.items()}
                    codec.rebuild(original_file, native, streams, target, FORMAT)
            with rebuilt.open("rb") as candidate:
                inventory = codec.inspect(candidate, FORMAT)
                rewritten = members(inventory)
                for ordinal, (name, original_upload) in enumerate(chosen.items()):
                    readback = root / f"readback-{ordinal}"
                    write_member(codec, candidate, inventory, rewritten[name], readback)
                    with readback.open("rb") as stream:
                        require(hash_stream(stream, MAX_MOVIE, check) == evidence(original_upload),
                                "The prepared Fatal Twelve movie changed during native archive rebuild")
                    readback.unlink()
                candidate.seek(0)
                fingerprint = hash_stream(candidate, MAX_OUTPUT, check)
        consumed = {row["path"] for row in chosen.values()}
        yield ([{**item, "path": rebuilt, **fingerprint} if item is row else item for item in outputs],
               [item for item in extras if item["path"] not in consumed])


@contextmanager
def prepare_after(runtime, original, before, prior, profile, plan, outputs, originals, extras, scratch, check):
    with original(runtime, before, prior, profile, plan, outputs, originals, extras, scratch, check) as (base, remaining):
        with prepare(runtime, profile, plan, base, originals, remaining, scratch, check) as result:
            yield result
