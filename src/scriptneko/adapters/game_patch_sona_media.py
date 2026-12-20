# SPDX-License-Identifier: GPL-3.0-only
"""Admit separately edited WebM for two exact Sona-Nyl movie members."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
from os import environ
from pathlib import Path
from shutil import disk_usage
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_webm import CLUSTER, CUES, EBML, INFO, SEEK, SEGMENT, TAGS, TRACKS, VOID, elements, fields, raw, unsigned


PROFILE = ("profile_sona_nyl_graphics:steam-windows-authored-delay-prepared-movies-v1", "1.7.0")
PROFILES = {PROFILE, ('profile_sona_nyl_graphics:steam-windows-two-exact-authored-statements-and-movies', '1.8.0'), ('profile_sona_nyl_graphics:steam-windows-exact-display-only-choice-prompts-and-movies', '1.9.0'), ('profile_sona_nyl_graphics:steam-windows-purple-display-choices-dialogue-and-movies', '1.10.0'), ('profile_sona_nyl_graphics:steam-windows-screen-local-choices-and-purple', '1.11.0'), ('profile_sona_nyl_graphics:steam-windows-exact-font-pause-speakers-and-movies', '1.12.0')}
ARCHIVE = "game/movie.rpa"
SOURCE_PIN = (52_118_366, "130883958816be18c9f695c9825fb13a3c9ca2d539a914cbe502076c85aaa7c4")
SOURCE_REQUIREMENTS = {
    ARCHIVE: SOURCE_PIN,
    "game/scenario.rpa": (18_091_723, "78884a9ea7e3ec4ef4c4e5865b9d0a9d3641ff5b681b49909fe5672c57411898"),
    "game/images.rpa": (1_114_488_515, "6b420681ae2e22204c0042edcd5db5460d8e8006cdfadfaed48187f1be7615af"),
}
MEMBERS = {
    "mov/0001.webm": (27_703_174, "a0a56ba9b65744014398f6d1bfe5d2ace882524d63357a1e8176866730b50297", 3149, 5253),
    "mov/0003.webm": (24_415_042, "d0365825de404c37632f08834e4c5da1fb78caf2d67ee6a31649ff6a9baa530a", 9111, 15201),
}
ARCHIVE_CONFIG = {"variant": "rpa-3.0-python2-single-segment-v1"}
ENTRY = "vn_renpy_container:rpa3-py2"
FOLDER = "scriptneko-sona"
UPLOADS = {FOLDER + "/" + member: member for member in MEMBERS}
DECODER_ENV = "SCRIPTNEKO_SONA_TRUSTED_FFMPEG"
TOOLS = {
    "ffmpeg.exe": "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705",
    "ffprobe.exe": "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c",
}
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = SOURCE_PIN[0] + len(MEMBERS) * MAX_MEMBER + 1024**2


def require(valid, error, code="invalid"):
    if not valid:
        raise GameAssetError(code, error)


def selections(plan, extras):
    rows = [row for row in extras if row["path"].split("/")[0].casefold() == FOLDER]
    if not rows:
        return {}
    require(len({row["path"] for row in rows}) == len(rows) and all(row["path"] in UPLOADS for row in rows),
            "Use one or both exact Sona-Nyl prepared WebM paths", "conflict")
    planned = {row["name"]: (row["size"], row["sha256"]) for row in plan["files"] if row["name"] == row["path"]}
    require(all(planned.get(name) == expected for name, expected in SOURCE_REQUIREMENTS.items()),
            "Prepared Sona-Nyl movies require the exact captured edition", "lineage")
    require(all(0 < row["size"] <= MAX_MEMBER for row in rows),
            "A Sona-Nyl WebM exceeds the native member limit", "limit")
    return {UPLOADS[row["path"]]: row for row in rows}


@contextmanager
def trusted_tools(check):
    path = Path(environ.get(DECODER_ENV, ""))
    require(path.is_absolute() and path.name.casefold() == "ffmpeg.exe",
            "Configure the optional pinned Sona-Nyl decoder tools", "decoder_unavailable")
    with ExitStack() as stack:
        for name, expected in TOOLS.items():
            try:
                stream = stack.enter_context(open_readonly(path.parent, name, prevent_changes=True))
                observed = hash_stream(stream, 128 * 1024**2, check)
            except (OSError, ValueError) as error:
                if isinstance(error, GameAssetError) and error.code in {"cancelled", "shutdown"}:
                    raise
                raise GameAssetError("decoder_unavailable", "Cannot lease the pinned Sona-Nyl decoder tools") from error
            require(observed["sha256"] == expected, "A configured Sona-Nyl decoder differs from the qualified tools",
                    "decoder_unavailable")
        yield path, path.with_name("ffprobe.exe")


def capture(tool, args, room, check, *, seconds=150, limit=12 * 1024**2):
    logs = room / "bounded-tool-output.bin"
    with logs.open("w+b") as sink:
        try:
            process = subprocess.Popen([str(tool), *map(str, args)], cwd=str(tool.parent), stdin=subprocess.DEVNULL,
                                       stdout=sink, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as error:
            raise GameAssetError("decoder_unavailable", "Cannot launch the pinned Sona-Nyl decoder") from error
        with process:
            deadline = monotonic() + seconds
            try:
                while True:
                    check()
                    try:
                        status = process.wait(timeout=.25)
                    except subprocess.TimeoutExpired:
                        require(logs.stat().st_size <= limit and monotonic() <= deadline,
                                "A Sona-Nyl decoder exceeded its bounded work", "decoder_timeout")
                    else:
                        require(status == 0, "Sona-Nyl offline WebM verification failed")
                        break
            finally:
                if process.poll() is None:
                    process.kill()
        sink.seek(0)
        output = sink.read(limit + 1)
        require(len(output) <= limit, "A Sona-Nyl decoder exceeded its output bound", "limit")
        return output


def webm_header(path, check):
    """Check the permitted container subset before passing clips to codecs."""
    try:
        with path.open("rb") as file:
            header, segment = elements(file, 0, path.stat().st_size, 2)
            require((header.key, segment.key) == (EBML, SEGMENT), "Expected a single WebM segment")
            ebml = fields(file, header, {0x4286, 0x42F7, 0x42F2, 0x42F3, 0x4282, 0x4287, 0x4285})
            require(raw(file, ebml[0x4282], 4) == b"webm" and tuple(
                unsigned(file, ebml[key]) for key in (0x4286, 0x42F7, 0x42F2, 0x42F3, 0x4287, 0x4285))
                == (1, 1, 4, 8, 4, 2), "Unexpected WebM document type or versions")
            unique, cluster_count = {}, 0
            for item in elements(file, segment.data_start, segment.end, 4096):
                check()
                if item.key == CLUSTER:
                    cluster_count += 1
                elif item.key not in {VOID, SEEK}:
                    require(item.key in {INFO, TRACKS, TAGS, CUES} and item.key not in unique,
                            "Unexpected, linked or repeated WebM element")
                    unique[item.key] = item
            require(INFO in unique and TRACKS in unique and cluster_count, "Missing WebM layout metadata")
            info = fields(file, unique[INFO], {0x4489}, {0x2AD7B1, 0x4D80, 0x5741, 0x73A4, 0x4461, 0xBF})
            scale = unsigned(file, info[0x2AD7B1]) if 0x2AD7B1 in info else 1_000_000
            require(scale == 1_000_000, "Expected millisecond WebM timestamps")
            video, sound = elements(file, unique[TRACKS].data_start, unique[TRACKS].end, 2)
            require(video.key == sound.key == 0xAE, "Expected one video and one Opus track")
            common = {0xD7, 0x73C5, 0x83, 0x86}
            optional = {0x88, 0x9C, 0x22B59C, 0x23E383, 0x55AA, 0x536E, 0x6DE7, 0x6DF8, 0x55EE}
            picture = fields(file, video, common | {0xE0}, optional | {0x63A2})
            audio = fields(file, sound, common | {0xE1, 0x63A2, 0x56AA, 0x56BB}, optional)
            require(tuple((unsigned(file, lane[0xD7]), unsigned(file, lane[0x83]), raw(file, lane[0x86], 16))
                          for lane in (picture, audio)) == ((1, 1, b"V_VP9"), (2, 2, b"A_OPUS")),
                    "Unexpected WebM tracks or codecs")
            return raw(file, audio[0x63A2], 128), unsigned(file, audio[0x56AA]), unsigned(file, audio[0x56BB])
    except GameAssetError:
        raise
    except (ValueError, OSError) as error:
        raise GameAssetError("invalid", "Unsupported Sona-Nyl WebM container layout") from error


def description(path, room, ffprobe, check):
    groups = (
        "stream=index,codec_type,codec_name,profile,width,height,pix_fmt,r_frame_rate,color_range,color_space,"
        "color_transfer,color_primaries,time_base,start_pts,sample_rate,channels,extradata_hash",
        "packet=stream_index,pts,dts,duration,flags,data_hash,size:"
        "packet_side_data=side_data_type,skip_samples,discard_padding,skip_reason,discard_reason",
        "format=duration,format_name", "chapter=id",
    )
    base = ("-v", "error", "-protocol_whitelist", "file", "-f", "webm", "-show_data_hash", "sha256", "-of", "json")
    header = json.loads(capture(ffprobe, (*base, "-show_entries", ":".join((groups[0], *groups[2:])), path), room, check))
    audio = json.loads(capture(ffprobe, (*base, "-select_streams", "a:0", "-show_entries", groups[1], path), room, check))
    require(set(header.get("format", {})) == {"duration", "format_name"} and not header.get("chapters"),
            "Unsupported Sona-Nyl WebM presentation streams")
    return header, audio.get("packets", [])


def decoded(path, room, ffmpeg, check):
    args = ("-nostdin", "-v", "error", "-xerror", "-err_detect", "explode", "-copyts", "-protocol_whitelist",
            "file", "-f", "webm", "-threads", "4", "-i", path)
    raw_frames = capture(ffmpeg, (*args, "-map", "0:v:0", "-fps_mode", "passthrough", "-enc_time_base:v", "1/1000",
                                 "-c:v", "rawvideo", "-threads:v", "1", "-f", "framehash", "-hash", "sha256", "-"),
                         room, check, limit=2 * 1024**2)
    require(b"#tb 0: 1/1000" in raw_frames, "Unexpected Sona-Nyl clock unit")
    frames = []
    for line in raw_frames.splitlines():
        if line.startswith(b"#"):
            continue
        fields_ = [value.strip() for value in line.split(b",")]
        require(len(fields_) == 6 and fields_[0] == b"0" and fields_[4] == b"1382400",
                "Unexpected Sona-Nyl decoded frame record")
        frames.append((fields_[1:4], fields_[5]))
    pcm = capture(ffmpeg, (*args, "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "hash", "-hash", "sha256", "-"),
                  room, check, limit=256)
    require(pcm.startswith(b"SHA256=") and len(pcm.strip()) == 71, "Unexpected Sona-Nyl decoded sound record")
    return frames, pcm


def validate(source, candidate, member, room, tools, check):
    stock_header = webm_header(source, check)
    require(webm_header(candidate, check) == stock_header, "Opus headers, codec delay or preroll changed")
    ffmpeg, ffprobe = tools
    reference, stock_audio = description(source, room, ffprobe, check)
    edited, edited_audio = description(candidate, room, ffprobe, check)
    require(reference == edited, "WebM tracks, clock, geometry or duration changed")
    require(len(stock_audio) == MEMBERS[member][3] and stock_audio == edited_audio
            and stock_audio[0]["side_data_list"][0].get("skip_samples") == 312
            and stock_audio[-1]["side_data_list"][0].get("discard_padding") == (392 if member == "mov/0001.webm" else 856),
            "Original Opus packets, timing or trimming changed")
    stock_frames, stock_pcm = decoded(source, room, ffmpeg, check)
    frames, pcm = decoded(candidate, room, ffmpeg, check)
    require(len(stock_frames) == MEMBERS[member][2] and [entry[0] for entry in frames] == [
        entry[0] for entry in stock_frames], "Decoded Sona-Nyl frame timing changed")
    require(pcm == stock_pcm, "Decoded original Opus samples changed")
    require(any(new[1] != old[1] for new, old in zip(frames, stock_frames, strict=True)),
            "The prepared Sona-Nyl movie has no picture change")


def capture_member(codec, archive, index, member, path):
    with path.open("xb") as sink:
        codec.read_member(archive, index, member.key, sink, ARCHIVE_CONFIG)


@contextmanager
def prepare_sona_release(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan, extras)
    if not chosen:
        yield outputs, extras
        return
    require((profile["profile_id"], profile["version"]) in PROFILES, "Select the exact Sona-Nyl movie recipe", "lineage")
    native = [row for row in outputs if row["name"] == ARCHIVE]
    require(len(native) == 1 and (native[0]["size"], native[0]["sha256"]) == SOURCE_PIN,
            "Prepared movie cannot overwrite a changed native export", "conflict")
    prepared_sizes = [row["size"] for row in chosen.values()]
    minimum = SOURCE_PIN[0] * 2 + 2 * sum(prepared_sizes) + max(*prepared_sizes, *[facts[0] for facts in MEMBERS.values()]) + 128 * 1024**2
    require(disk_usage(scratch).free >= minimum, "Insufficient room for verified Sona-Nyl movie staging", "limit")
    stock = Path(originals[ARCHIVE])
    with TemporaryDirectory(dir=scratch, prefix="sn-sona-media-release-") as name, ExitStack() as stack:
        room = Path(name)
        tools = stack.enter_context(trusted_tools(check))
        provider = stack.enter_context(runtime.plugins.operation("vn_renpy_container", invocation=_scope()))
        codec = provider.archive_codecs[ENTRY]
        source = stack.enter_context(open_readonly(stock.parent, stock.name, prevent_changes=True, writable_parents=True))
        require(hash_stream(source, SOURCE_PIN[0], check) == {"size": SOURCE_PIN[0], "sha256": SOURCE_PIN[1]},
                "The captured Sona-Nyl movie archive changed", "source_changed")
        source.seek(0)
        index = codec.inspect(source, ARCHIVE_CONFIG)
        require(tuple((entry.name, entry.size) for entry in index.members) == tuple(
            (member, facts[0]) for member, facts in MEMBERS.items()), "Unexpected Sona-Nyl native movie index")
        replacements, member_pins = {}, {}
        carrier = room / "movie.rpa"
        for entry in index.members:
            member_pins[entry.name] = MEMBERS[entry.name][1]
            extra = chosen.get(entry.name)
            if extra is None:
                continue
            suffix = Path(entry.name).name
            original, prepared = room / ("stock-" + suffix), room / ("prepared-" + suffix)
            capture_member(codec, source, index, entry, original)
            with original.open("rb") as stream:
                require(hash_stream(stream, MEMBERS[entry.name][0], check)["sha256"] == member_pins[entry.name],
                        "Native Sona-Nyl movie member changed", "source_changed")
            expected = {key: extra[key] for key in ("sha256", "size")}
            checked_copy(extra["source"], prepared, expected, MAX_MEMBER, check, code="upload_changed")
            validate(original, prepared, entry.name, room, tools, check)
            replacements[entry.key] = stack.enter_context(prepared.open("rb"))
            member_pins[entry.name] = extra["sha256"]
        with carrier.open("xb") as destination:
            codec.rebuild(source, index, replacements, destination, ARCHIVE_CONFIG)
        with carrier.open("rb") as result:
            reopened = codec.inspect(result, ARCHIVE_CONFIG)
            require(tuple(entry.name for entry in reopened.members) == tuple(MEMBERS),
                    "Sona-Nyl movie member identities changed during rebuild")
            for entry in reopened.members:
                capture = room / ("reopened-" + Path(entry.name).name)
                capture_member(codec, result, reopened, entry, capture)
                with capture.open("rb") as clip:
                    require(hash_stream(clip, MAX_MEMBER, check)["sha256"] == member_pins[entry.name],
                            "A Sona-Nyl movie member changed during rebuild")
                capture.unlink()
            result.seek(0)
            metadata = hash_stream(result, MAX_ARCHIVE, check)
        updated = [dict(row, path=carrier, **metadata) if row["name"] == ARCHIVE else row for row in outputs]
        remaining = [row for row in extras if row["path"] not in UPLOADS]
        yield updated, remaining
