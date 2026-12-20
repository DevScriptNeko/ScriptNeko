# SPDX-License-Identifier: GPL-3.0-only
"""Private release-bound admission for fixed-extent prepared Tokyo Babel MPEG edits."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import disk_usage
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import GameLibraryPathError, open_readonly
from scriptneko.game_patches.reader import hash_stream

from .tokyo_mpeg_linear import compare_structure
from .tokyo_mpeg_scope import geometry
from .tokyo_mpeg_scope_index import MOVIES


PROFILE = ("profile_tokyo_babel_localization:windows-steam-443380-prepared-mpeg-v1", "1.2.0")
FULL_PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-prepared-mpeg-compact-mirror-v1', '1.3.0')
MULTIPART_PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-multipart-voice-mpeg-v1', '1.4.0')
from scriptneko.game_patches.tokyo_pe_author import PROFILE as PE_PROFILE
from scriptneko.game_patches.tokyo_pe_tabs import TAB_PROFILES

THUMBNAIL_PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-native-catalogs-v1', '1.5.0')
FOLDER = "scriptneko-tokyo-babel"
DECODER_ENV = "SCRIPTNEKO_TOKYO_BABEL_TRUSTED_FFMPEG"
TOOLS = {
    "ffmpeg.exe": "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705",
    "ffprobe.exe": "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c",
}
BASELINE = "c32b234164f71b42892cf3693dca430f800a9ebf89393372010138acd05c624e"
CENSUS = Path(__file__).with_name("tokyo_babel_mpeg_scope.json")
BLOCK = 1024 * 1024
MAX_TRACE = 10 * 1024**2


def require(condition, detail, code="invalid"):
    if not condition:
        raise GameAssetError(code, detail)


def reviewed():
    frozen = CENSUS.read_bytes()
    require(sha256(frozen).hexdigest() == BASELINE, "Tokyo Babel movie proof changed", "lineage")
    return json.loads(frozen)["movies"]


def selections(plan, rows, catalog=None):
    chosen = {}
    expected = None
    captured = {row["name"]: row for row in plan["files"] if row["name"] == row["path"]}
    for row in rows:
        path = row["path"]
        if path.split("/", 1)[0].casefold() != FOLDER:
            continue
        if expected is None:
            expected = MOVIES if catalog is None else catalog
            require(all((captured.get(name, {}).get("size"), captured.get(name, {}).get("sha256"))
                        == (facts["size"], facts["source_sha256"]) for name, facts in expected.items()),
                    "Capture the exact Tokyo Babel movie sources with the prepared movie recipe", "lineage")
        name = path.removeprefix(FOLDER + "/")
        require(name in expected and name not in chosen, "Unknown or repeated Tokyo Babel prepared movie", "conflict")
        require(row["size"] == expected[name]["size"], "Prepared Tokyo Babel movie size differs from stock", "limit")
        chosen[name] = row
    return chosen


@contextmanager
def trusted_tools(check):
    setting = os.environ.get(DECODER_ENV)
    decoder = Path(setting) if setting else None
    require(decoder and decoder.is_absolute() and decoder.name.casefold() == "ffmpeg.exe",
            "The optional pinned Tokyo Babel offline decoder is unavailable", "decoder_unavailable")
    with ExitStack() as stack:
        for name, pin in TOOLS.items():
            try:
                handle = stack.enter_context(open_readonly(decoder.parent, name, prevent_changes=True))
                read = hash_stream(handle, 128 * 1024**2, check)
            except (OSError, GameLibraryPathError) as error:
                raise GameAssetError("decoder_unavailable", "Cannot lease the Tokyo Babel movie decoder") from error
            require(read["sha256"] == pin, "Configured Tokyo Babel offline decoder differs from the approved copy",
                    "decoder_unavailable")
        yield decoder, decoder.with_name("ffprobe.exe")


def trace(tool, arguments, out, check, *, maximum=MAX_TRACE):
    environment = {key: value for key, value in os.environ.items() if key.upper() != "FFREPORT"}
    with out.open("xb") as output, subprocess.Popen([tool, *arguments], cwd=tool.parent, env=environment,
        stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as job:
        stop = monotonic() + 180
        try:
            while job.poll() is None:
                check()
                require(monotonic() <= stop and out.stat().st_size <= maximum,
                        "Tokyo Babel offline decoding exceeded its safe local bounds", "decoder_timeout")
                try:
                    job.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
            require(job.returncode == 0 and out.stat().st_size <= maximum,
                    "Tokyo Babel MPEG could not be decoded offline within its qualified contract")
        finally:
            if job.poll() is None:
                job.kill()
    return out.read_bytes()


def tables(probe, path, out, check):
    fields = ("format=format_name,duration,start_time:stream=index,codec_type,codec_name,width,height,pix_fmt,"
              "sample_rate,channels,time_base,start_pts,r_frame_rate:"
              "packet=stream_index,pts,dts,duration,flags,size,data_hash,pos")
    args = ("-v", "error", "-protocol_whitelist", "file", "-f", "mpeg", "-show_streams", "-show_packets",
            "-show_format", "-show_data_hash", "sha256", "-show_entries", fields, "-of", "json", "-i", path)
    parsed = json.loads(trace(probe, args, out, check))
    return parsed["streams"], parsed["format"], parsed["packets"]


def frame_rows(decoder, path, out, check):
    args = ("-v", "error", "-nostdin", "-err_detect", "explode", "-xerror", "-protocol_whitelist", "file",
            "-f", "mpeg", "-threads", "2", "-copyts", "-i", path, "-map", "0:v:0", "-an",
            "-fps_mode", "passthrough", "-enc_time_base:v", "demux", "-threads:v", "1", "-c:v", "rawvideo",
            "-f", "framehash", "-hash", "sha256", "-")
    raw = trace(decoder, args, out, check, maximum=2*BLOCK)
    require(b"#tb 0: 1/90000" in raw and b"#dimensions 0: 1024x576" in raw,
            "Tokyo Babel movie decode produced an unexpected timebase or picture size")
    rows = [tuple(cell.strip() for cell in line.split(b",")) for line in raw.splitlines()
            if not line.startswith(b"#")]
    require(all(len(row) == 6 and row[0] == b"0" and row[4] == b"884736" and len(row[5]) == 64
                for row in rows), "Invalid decoded Tokyo Babel frame record")
    return rows


def validate(stock, edited, facts, room, tools, check):
    with stock.open("rb") as a, edited.open("rb") as b:
        compare_structure(a, b, facts, check)
    decoder, probe = tools
    lanes, info, original_packets = tables(probe, stock, room/"stock-packets.json", check)
    new_lanes, new_info, new_packets = tables(probe, edited, room/"edited-packets.json", check)
    require(lanes == new_lanes and info == new_info and [row["codec_name"] for row in lanes]
            == (["mpeg1video", "mp2"] if facts["mp2"] else ["mpeg1video"]),
            "Tokyo Babel movie audio/video streams or runtime timing changed")
    video, = [row["index"] for row in lanes if row["codec_type"] == "video"]
    def skin(packet):
        return {key: value for key, value in packet.items()
                if key != "data_hash" or packet["stream_index"] != video}
    require(len(original_packets) == len(new_packets) and all(skin(old) == skin(new)
            for old, new in zip(original_packets, new_packets, strict=True)),
            "Tokyo Babel movie payload lengths, clocks or original audio packets changed")
    prior = frame_rows(decoder, stock, room/"stock-frames.txt", check)
    next_ = frame_rows(decoder, edited, room/"edited-frames.txt", check)
    require(len(prior) == len(next_) == facts["decoded_frames"], "Tokyo Babel movie frame count changed")
    allowed = set(p for low, high in facts["decoded_editable_windows"] for p in range(low, high))
    changed = []
    for i, (old, new) in enumerate(zip(prior, next_, strict=True)):
        require(old[:-1] == new[:-1], "Tokyo Babel decoded movie clocks changed")
        if old[-1] != new[-1]:
            require(i in allowed, "Edited Tokyo Babel movie altered pixels outside the verified picture interval")
            changed.append(i)
    require(changed, "The prepared Tokyo Babel MPEG has no decoded picture edit")
    return changed


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan, extras)
    if not chosen:
        yield outputs, extras
        return
    identity = profile["profile_id"], profile["version"]
    require(identity in {PROFILE, FULL_PROFILE, MULTIPART_PROFILE, THUMBNAIL_PROFILE, PE_PROFILE, *TAB_PROFILES}, "Select the Tokyo Babel prepared movie recipe", "lineage")
    catalog = None if identity in {FULL_PROFILE, MULTIPART_PROFILE, THUMBNAIL_PROFILE, PE_PROFILE, *TAB_PROFILES} else reviewed()
    require(disk_usage(scratch).free >= sum(row["size"] for row in chosen.values()) + 32 * BLOCK,
            "Insufficient room for verified Tokyo Babel movie input", "limit")
    translated = {row["name"]: row for row in outputs}
    with TemporaryDirectory(dir=scratch, prefix="sn-tokyo-babel-patch-") as storage, ExitStack() as handles:
        root = Path(storage)
        tools = handles.enter_context(trusted_tools(check))
        for name, upload in chosen.items():
            facts = geometry(name) if catalog is None else catalog[name]
            expected = {"size": facts["size"], "sha256": facts["source_sha256"]}
            previous = translated.get(name, {})
            require(all(previous.get(key) == value for key, value in expected.items()),
                    "Tokyo Babel prepared movie conflicts with a native workspace output", "conflict")
            stock = Path(originals[name])
            lease = handles.enter_context(open_readonly(stock.parent, stock.name,
                                                         prevent_changes=True, writable_parents=True))
            require(hash_stream(lease, facts["size"], check) == expected,
                    "The captured Tokyo Babel movie source changed", "source_changed")
            room = root / name
            room.mkdir()
            media = room / "verified.mpk"
            reviewed_upload = {key: upload[key] for key in expected}
            checked_copy(upload["source"], media, reviewed_upload, facts["size"], check, code="upload_changed")
            validate(stock, media, facts, room, tools, check)
            translated[name] = {**previous, **reviewed_upload, "path": media}
        hidden = {upload["path"] for upload in chosen.values()}
        yield [translated[row["name"]] for row in outputs], [row for row in extras if row["path"] not in hidden]
