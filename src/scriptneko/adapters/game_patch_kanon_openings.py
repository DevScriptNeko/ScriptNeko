# SPDX-License-Identifier: GPL-3.0-only
"""Verify prepared Kanon opening media and expose native patch copy hints."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.reader import hash_stream

from .kanon_opening_stock import STOCK


PREFIX = "scriptneko-kanon-opening/"
IDENTITY = ("profile_kanon_openings:windows-en-prepared-openings-v1", "1.0.0")
TOOLS = (
    ("SCRIPTNEKO_KANON_TRUSTED_FFPROBE", "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"),
    ("SCRIPTNEKO_KANON_TRUSTED_FFMPEG", "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705"),
)
MAX_FILE = 250_000_000
MAX_TRACE = 12 * 1024**2


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


def kanon_movie_uploads(plan, rows):
    captured = {row["name"]: row for row in plan["files"] if row["name"] == row["path"]}
    selected = {}
    for row in rows:
        value = row["path"]
        if not value.casefold().startswith(PREFIX):
            continue
        name = value.removeprefix(PREFIX)
        require(name in STOCK and name not in selected, "Unknown or repeated Kanon opening carrier")
        expected = STOCK[name]
        pin = captured.get(expected["path"])
        require(pin and (pin["size"], pin["sha256"]) == (expected["size"], expected["sha256"]),
                "Capture the exact Kanon stock opening before applying a prepared edit", "lineage")
        require(0 < row["size"] <= MAX_FILE, "Prepared Kanon opening exceeds the allowed extent", "limit")
        selected[name] = row
    return selected


@contextmanager
def trusted_tool(setting, pin, checkpoint):
    value = os.getenv(setting)
    tool = Path(value) if value else None
    require(tool and tool.is_absolute() and tool.suffix.casefold() == ".exe",
            "Approved offline Kanon movie tools are unavailable", "decoder_unavailable")
    with open_readonly(tool.parent, tool.name, prevent_changes=True) as opened:
        require(hash_stream(opened, 128 * 1024**2, checkpoint)["sha256"] == pin,
                "Configured Kanon movie tool differs from its approved SHA-256", "decoder_unavailable")
        yield tool


def trace(program, arguments, filename, checkpoint):
    environment = {key: value for key, value in os.environ.items() if key.upper() != "FFREPORT"}
    with filename.open("xb") as out, subprocess.Popen(
        [program, *arguments], env=environment, cwd=program.parent, stdin=subprocess.DEVNULL,
        stdout=out, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        deadline = monotonic() + 180
        try:
            while process.poll() is None:
                checkpoint()
                require(monotonic() < deadline and filename.stat().st_size < MAX_TRACE,
                        "Kanon movie inspection exceeded its safe local bounds", "decoder_timeout")
                try:
                    process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
            require(process.returncode == 0 and filename.stat().st_size < MAX_TRACE,
                    "Prepared Kanon movie failed strict offline inspection")
        finally:
            if process.poll() is None:
                process.kill()
    return filename.read_bytes()


def packet_table(probe, path, out, checkpoint):
    fields = ("format=duration:stream=index,codec_type,codec_name,profile,width,height,pix_fmt,sample_rate,channels,"
              "start_pts,time_base,extradata_hash,extradata_size,channel_layout,color_range,color_space,"
              "color_transfer,color_primaries,chroma_location,sample_aspect_ratio,r_frame_rate:"
              "packet=stream_index,pts,dts,duration,flags,data_hash,pos,size"
              ":packet_side_data")
    return json.loads(trace(probe, ["-v", "error", "-protocol_whitelist", "file", "-f", "webm",
        "-show_streams", "-show_packets", "-show_format", "-show_data_hash", "sha256",
        "-show_entries", fields, "-of", "json", "-i", path], out, checkpoint))


def frame_table(decoder, path, out, checkpoint):
    lines = trace(decoder, ["-v", "error", "-nostdin", "-xerror", "-err_detect", "explode",
        "-protocol_whitelist", "file", "-f", "webm", "-threads", "3", "-copyts", "-i", path,
        "-map", "0:v:0", "-an", "-fps_mode", "passthrough", "-enc_time_base:v", "demux",
        "-threads:v", "1", "-f", "framehash", "-hash", "sha256", "-"], out, checkpoint).splitlines()
    return [line.split(b",") for line in lines if line and not line.startswith(b"#")]


def packet_extent(stream, row):
    position, size = int(row["pos"]), int(row["size"])
    require(position >= 0 and 0 < size <= 8_000_000, "Kanon WebM packet extent is unsupported")
    stream.seek(position)
    header = stream.read(4)
    require(len(header) == 4 and header[0] == 0x81 + row["stream_index"] and header[3] & 0x06 == 0,
            "Kanon WebM packet does not use the expected unlaced SimpleBlock form")
    payload = stream.read(size)
    require(len(payload) == size and row["data_hash"] == "SHA256:" + sha256(payload).hexdigest(),
            "Kanon WebM parser and native packet positions disagree")
    return position + 4, size


def copy_hints(native, prepared, matches, checkpoint):
    """Coalesce byte-verified equal runs, including equal bytes between adjacent packets."""
    anchors = []
    with native.open("rb") as a, prepared.open("rb") as b:
        for old, new in matches:
            checkpoint()
            first, size = packet_extent(a, old)
            second, other_size = packet_extent(b, new)
            require(size == other_size, "Kanon packet copy range differs")
            anchors.append((first, second, size))
        resulted = []
        prior = None
        for source, target, size in sorted(anchors, key=lambda row: row[1]):
            if prior:
                a0, b0, count = prior
                gap = target - (b0 + count)
                if 0 <= gap <= 128 * 1024 and source - target == a0 - b0:
                    a.seek(a0 + count)
                    b.seek(b0 + count)
                    if a.read(gap) == b.read(gap):
                        prior = (a0, b0, count + gap + size)
                        continue
                require(gap >= 0, "Kanon copy ranges overlap")
                if count >= BLOCK:
                    resulted.append(prior)
            prior = (source, target, size)
        if prior and prior[2] >= BLOCK:
            resulted.append(prior)
    return tuple(resulted)


def qualified_metadata(before, after):
    if len(before["streams"]) != 2 or len(after["streams"]) != 2:
        return False
    old_format = before["format"].get("tags", {})
    new_format = after["format"].get("tags", {})
    if set(new_format) - {"ENCODER", "SOFTWARE", "DATE"}:
        return False
    if new_format.get("ENCODER") not in (old_format.get("ENCODER"), "Lavf62.12.100"):
        return False
    if any(new_format[key] != old_format.get(key) for key in ("SOFTWARE", "DATE") if key in new_format):
        return False
    for index, (old, new) in enumerate(zip(before["streams"], after["streams"], strict=True)):
        old_tags, new_tags = old.get("tags", {}), new.get("tags", {})
        if set(new_tags) - {"ENCODER", "DURATION"}:
            return False
        if "ENCODER" in new_tags and new_tags["ENCODER"] != old_tags.get("ENCODER"):
            return False
        durations = {old_tags.get("DURATION")}
        if index == 1:
            durations.add("00:02:33.580000000")
        if new_tags.get("DURATION") not in durations:
            return False
        before_flags, after_flags = old.get("disposition", {}), new.get("disposition", {})
        if before_flags == after_flags:
            continue
        if index != 0 or before_flags.get("default") != 1 or after_flags != {**before_flags, "default": 0}:
            return False
    return True


def validate_movie(probe, decoder, native, target, work, stock, checkpoint):
    before = packet_table(probe, native, work / "stock.json", checkpoint)
    after = packet_table(probe, target, work / "edited.json", checkpoint)
    # Remuxer-identifying tags and track defaults on the sole video/audio
    # tracks are not part of the codec, packet clock or source scope contract.
    shapes = [[{key: value for key, value in row.items() if key not in ("tags", "disposition")}
               for row in table["streams"]] for table in (before, after)]
    require(shapes[0] == shapes[1] and before["format"]["duration"] == after["format"]["duration"]
            and [row["codec_name"] for row in before["streams"]] == ["vp9", "vorbis"]
            and before["format"]["duration"] == "153.570000" and qualified_metadata(before, after),
            "Kanon movie stream shape or duration changed")
    visible = {n for begin, end in stock["visible"] for n in range(begin, end)}
    coded = {n for begin, end in stock["coded"] for n in range(begin, end)}
    matching = []
    count = [0, 0]
    streams = [[row for row in proof["packets"] if row["stream_index"] == stream]
               for proof in (before, after) for stream in (0, 1)]
    for stream in (0, 1):
        a, b = streams[stream], streams[2+stream]
        require(len(a) == len(b) == stock["packet_counts"][stream], "Kanon movie packet count changed")
        for index, (old, new) in enumerate(zip(a, b, strict=True)):
            checkpoint()
            require(all(old.get(field) == new.get(field) for field in ("pts", "dts", "duration", "side_data_list")),
                    "Kanon movie packet clock changed")
            require(old["flags"] == new["flags"] or stream == 0 and index in visible
                    and old["flags"] == "___" and new["flags"] == "K__",
                    "Kanon packet flags changed outside an approved edit")
            equal = (old["size"], old["data_hash"]) == (new["size"], new["data_hash"])
            require(equal or stream == 0 and index in coded, "Prepared Kanon movie changes unapproved packet bytes")
            if equal:
                matching.append((old, new))
            count[stream] += 1
    a = frame_table(decoder, native, work / "stock.frames", checkpoint)
    b = frame_table(decoder, target, work / "edited.frames", checkpoint)
    require(len(a) == len(b) == count[0] and all(len(row) == 6 for row in (*a, *b)),
            "Prepared Kanon decoded video frame count differs")
    changed = False
    for index, (old, new) in enumerate(zip(a, b, strict=True)):
        require(old[:-1] == new[:-1] and (old[-1] == new[-1] or index in visible),
                "Prepared Kanon movie changes unqualified decoded pixels")
        changed |= old[-1] != new[-1]
    require(changed, "Prepared Kanon movie has no visible edit")
    return copy_hints(native, target, matching, checkpoint)


@contextmanager
def prepare_kanon_opening_release(profile, plan, outputs, originals, extras, release_dir, checkpoint):
    selected = kanon_movie_uploads(plan, extras)
    if not selected:
        yield outputs, extras
        return
    require((profile.get("profile_id"), profile.get("version")) == IDENTITY,
            "Use the exact Kanon managed opening recipe", "lineage")
    by_name = {row["name"]: row for row in outputs}
    prepared = {}
    with (trusted_tool(*TOOLS[0], checkpoint) as probe, trusted_tool(*TOOLS[1], checkpoint) as decoder,
          TemporaryDirectory(prefix="kanon-openings-", dir=release_dir) as directory):
        for name, upload in selected.items():
            stock = STOCK[name]
            path = stock["path"]
            output = by_name.get(path)
            require(output and (output["size"], output["sha256"]) == (stock["size"], stock["sha256"]),
                    "Prepared Kanon movie would replace a regular native export change", "conflict")
            work = Path(directory) / name
            work.mkdir()
            original, source = Path(originals[path]), Path(upload["source"])
            replacement = work / "candidate.webm"
            with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as data:
                expected = {"size": upload["size"], "sha256": upload["sha256"]}
                require(hash_stream(data, MAX_FILE, checkpoint) == expected, "Sealed Kanon movie changed", "upload_changed")
                data.seek(0)
                with replacement.open("xb") as out:
                    while block := data.read(1024**2):
                        checkpoint()
                        out.write(block)
            with open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as data:
                require(hash_stream(data, MAX_FILE, checkpoint) == {"size": stock["size"], "sha256": stock["sha256"]},
                        "Captured Kanon movie original changed", "source_changed")
                hints = validate_movie(probe, decoder, original, replacement, work, stock, checkpoint)
            prepared[path] = {**output, **expected, "path": replacement, "copy_ranges": hints}
        consumed = {row["path"] for row in selected.values()}
        yield [prepared.get(row["name"], row) for row in outputs], [row for row in extras if row["path"] not in consumed]
