# SPDX-License-Identifier: GPL-3.0-only
"""Validate three exact Root Letter movie revisions and promote them to native delta rows."""
from contextlib import contextmanager
from pathlib import Path
from struct import unpack_from
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import UUID
import json
import os
import subprocess

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .root_letter_wmv_stock import STOCK


PREFIX = "prepared-root-letter-wmv/"
MOVIES = "RootLetter_Data/StreamingAssets/MOVIE/Windows/en/"
ANCHOR = {
    "RootLetter_Data/resources.assets": (25_493_100, "a0c70aa19ee9b26e76e878d79c85b6c074313b5fbba0ab3a829fdcc1489b6030"),
    "RootLetter_Data/resources.assets.resS": (2_101_658_208, "ab412d30f163ec2e3bcf54c279593acdb6469fdccfbe954b15c7176b04ac1c30"),
}
DECODER = ("SCRIPTNEKO_ROOT_LETTER_TRUSTED_FFMPEG", "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705")
PROBE = ("SCRIPTNEKO_ROOT_LETTER_TRUSTED_FFPROBE", "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c")
MAX_MOVIE = 128 * 1024**2
MAX_TRACE = 8 * 1024**2
HEADER = "75b22630-668e-11cf-a6d9-00aa0062ce6c"
DATA = "75b22636-668e-11cf-a6d9-00aa0062ce6c"
PROPERTIES = "8cabdca1-a947-11cf-8ee4-00c00c205365"
STREAM = "b7dc0791-a9b7-11cf-8ee6-00c00c205365"
EXTENSION = "5fbf03b5-a92e-11cf-8ee3-00c00c205365"
HEADER_CONTENT = "d2d0a440-e307-11d2-97f0-00a0c95ea850"
CODECS = "86d15240-311d-11d0-a3a4-00a0c90348f6"
SIMPLE_INDEX = "33000890-e5b1-11cf-89f4-00a0c90349cb"
AUDIO_EXTENSION = (
    ("7c4346a9-efe0-4bfc-b229-393ede415c85", 33),  # Language List Object
    ("14e6a5cb-c672-4332-8399-a96952065b5a", 88),  # Extended Stream Properties Object
    ("c5f8cbea-5baf-4877-8467-aa8c44fa4cca", 110),  # Metadata Object
)


def require(cleared, message, code="invalid"):
    if not cleared:
        raise GameAssetError(code, message)


def root_letter_movie_uploads(plan, files):
    approved = {}
    tagged = [row for row in files if row["path"].casefold().startswith(PREFIX)]
    if not tagged:
        return approved
    plan_pins = {r["path"]: (r["size"], r["sha256"]) for r in plan["files"] if r["name"] == r["path"]}
    require(all(plan_pins.get(name) == pin for name, pin in ANCHOR.items()),
            "Prepared Root Letter movies require the exact captured English resources", "conflict")
    qualified = {path[len(MOVIES):]: path for path, native in STOCK.items() if plan_pins.get(path) == native[:2]}
    for row in tagged:
        label = row["path"][len(PREFIX):]
        require(row["path"].startswith(PREFIX) and label in qualified,
                "Prepared Root Letter movie does not name a qualified captured English carrier", "conflict")
        path = qualified[label]
        require(path not in approved and 0 < row["size"] <= MAX_MOVIE,
                "Prepared Root Letter movie must have a unique bounded payload")
        approved[path] = row
    return approved


def asf_object(raw, start, ceiling):
    require(start + 24 <= len(raw), "Root Letter ASF object header is truncated")
    size, = unpack_from("<Q", raw, start + 16)
    require(24 <= size <= ceiling - start, "Root Letter ASF object exceeds its native bounds")
    return str(UUID(bytes_le=raw[start:start+16])), start + size


def read_asf(path, audio, extended):
    """Admit only the qualified unprotected header, data and simple index layout."""
    size = path.stat().st_size
    with path.open("rb") as stream:
        initial = stream.read(30)
        kind, end = asf_object(initial, 0, size)
        require(kind == HEADER and len(initial) == 30 and 30 <= end <= 65536 and initial[28:] == b"\x01\x02",
                "Prepared Root Letter movie must be ASF with a bounded header")
        head = initial + stream.read(end - 30)
        require(len(head) == end, "Prepared Root Letter ASF header is truncated")
        kind, data_size = asf_object(stream.read(24), 0, size - end)
        require(kind == DATA and data_size >= 50, "Prepared Root Letter file lacks an ASF data object")
        stream.seek(end + data_size)
        kind, index_size = asf_object(stream.read(24), 0, size - stream.tell() + 24)
        require(kind == SIMPLE_INDEX and index_size >= 56 and end + data_size + index_size == size,
                "Prepared Root Letter ASF has an unsupported index or trailing content")
    wanted = (PROPERTIES, EXTENSION, HEADER_CONTENT) + (STREAM,) * (2 if audio else 1) + (CODECS,)
    require(unpack_from("<I", head, 24)[0] == len(wanted), "Prepared Root Letter ASF header table changed")
    offset = 30
    facts = None
    extension_data = None
    for expected in wanted:
        kind, stop = asf_object(head, offset, end)
        require(kind == expected, "Prepared Root Letter ASF adds an unqualified header object")
        if kind == PROPERTIES:
            require(stop - offset == 104, "Prepared Root Letter ASF file properties changed")
            length, created, packets, play, sent, preroll = unpack_from("<6Q", head, offset + 40)
            require(length == size and 0 < packets <= 60_000 and 0 < play - 10_000 * preroll <= 180 * 10_000_000,
                    "Prepared Root Letter ASF file length, packet count or duration is invalid")
            facts = created, play - 10_000 * preroll, sent, preroll
        elif kind == EXTENSION:
            child = offset + 46
            require(child <= stop and unpack_from("<I", head, offset + 42)[0] == stop - child,
                    "Prepared Root Letter ASF extension is truncated")
            for guid, count in AUDIO_EXTENSION if extended else ():
                obj, following = asf_object(head, child, stop)
                require(obj == guid and following - child == count,
                        "Prepared Root Letter ASF lacks the native language, stream or metadata object")
                child = following
            require(child == stop, "Prepared Root Letter ASF has unexpected extension objects")
            extension_data = head[offset:stop]
        elif kind == STREAM:
            require(stop - offset >= 78 and not unpack_from("<H", head, offset + 72)[0] & 0x8000,
                    "Prepared Root Letter ASF stream uses an unqualified protected or truncated layout")
        offset = stop
    require(offset == end and facts is not None and extension_data is not None,
            "Prepared Root Letter ASF has excess header objects")
    return facts, extension_data


@contextmanager
def trusted_tool(spec, checkpoint):
    setting, digest = spec
    value = os.getenv(setting)
    tool = Path(value) if value else None
    require(tool is not None and tool.is_absolute() and tool.suffix.lower() == ".exe",
            "The optional pinned Root Letter offline codec tools are unavailable", "decoder_unavailable")
    with open_readonly(tool.parent, tool.name, prevent_changes=True) as stream:
        require(hash_stream(stream, 128 * 1024**2, checkpoint=checkpoint)["sha256"] == digest,
                "Configured Root Letter offline codec tool fails its exact SHA-256", "decoder_unavailable")
        yield tool


def trace(tool, args, filename, checkpoint):
    environment = {key: value for key, value in os.environ.items() if key.upper() != "FFREPORT"}
    with filename.open("xb") as output, subprocess.Popen(
        [tool, *args], cwd=tool.parent, env=environment, stdin=subprocess.DEVNULL,
        stdout=output, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as proc:
        deadline = monotonic() + 180
        try:
            while proc.poll() is None:
                checkpoint()
                require(monotonic() < deadline and filename.stat().st_size <= MAX_TRACE,
                        "Root Letter movie validation exceeded its bounded offline budget", "decoder_timeout")
                try:
                    proc.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
            require(proc.returncode == 0 and filename.stat().st_size <= MAX_TRACE,
                    "Prepared Root Letter movie failed strict offline inspection")
        finally:
            if proc.poll() is None:
                proc.kill()
    return filename.read_bytes()


def packet_trace(tool, movie, output, checkpoint):
    fields = ("stream=index,codec_type,codec_name,codec_tag_string,width,height,pix_fmt,"
              "sample_rate,channels,channel_layout,start_pts,time_base,avg_frame_rate,extradata_hash:"
              "packet=stream_index,pts,dts,duration,flags,data_hash")
    args = ("-v", "error", "-protocol_whitelist", "file", "-f", "asf", "-show_streams", "-show_packets",
            "-show_data_hash", "sha256", "-show_entries", fields, "-of", "json", "-i", movie)
    try:
        value = json.loads(trace(tool, args, output, checkpoint))
        return value["streams"], value["packets"]
    except (ValueError, TypeError, KeyError) as error:
        raise GameAssetError("invalid", "Root Letter movie trace is malformed") from error


def frame_trace(tool, movie, output, checkpoint):
    args = ("-v", "error", "-xerror", "-err_detect", "explode", "-nostdin", "-protocol_whitelist", "file",
            "-f", "asf", "-threads", "2", "-copyts", "-i", movie, "-map", "0:v:0", "-an",
            "-fps_mode", "passthrough", "-enc_time_base", "demux", "-threads", "1",
            "-f", "framehash", "-hash", "sha256", "-")
    rows = trace(tool, args, output, checkpoint).splitlines()
    metadata = [line for line in rows if line.startswith(b"#")]
    frames = [line.split(b",") for line in rows if line and not line.startswith(b"#")]
    require(all(len(row) == 6 for row in frames), "Root Letter decoded frame trace is malformed")
    return metadata, frames


def validate_movie(probe, decoder, stock, candidate, work, contract, checkpoint):
    _, _, expected_frames, expected_audio, ranges, extended = contract
    require(read_asf(stock, expected_audio, extended) == read_asf(candidate, expected_audio, extended),
            "Prepared Root Letter movie changes required ASF header or playback duration")
    before, a = packet_trace(probe, stock, work / "before.json", checkpoint)
    after, b = packet_trace(probe, candidate, work / "after.json", checkpoint)
    require(before == after and len(before) == 1 + bool(expected_audio),
            "Prepared Root Letter movie changes native stream headers")
    video = before[0]
    require(video["codec_name"] == "wmv2" and video["width"] == 1600 and video["height"] == 900
            and (not expected_audio or before[1]["codec_name"] == "wmav2"),
            "Prepared Root Letter movie changes its native media codecs or dimensions")
    a_video = [row for row in a if row["stream_index"] == video["index"]]
    b_video = [row for row in b if row["stream_index"] == video["index"]]
    a_other = [row for row in a if row["stream_index"] != video["index"]]
    b_other = [row for row in b if row["stream_index"] != video["index"]]
    require(len(a_video) == len(b_video) == expected_frames and len(a_other) == expected_audio and a_other == b_other,
            "Prepared Root Letter movie changes frame count or original audio packets")
    require(all("K" in a_video[start]["flags"] and (stop == expected_frames or "K" in a_video[stop]["flags"])
                for start, stop in ranges),
            "Root Letter approved edit range fails its stock keyframe boundaries")
    for index, (left, right) in enumerate(zip(a_video, b_video, strict=True)):
        same = all(left.get(key) == right.get(key) for key in ("stream_index", "pts", "dts", "duration", "flags"))
        require(same and (any(start <= index < stop for start, stop in ranges) or left == right),
                "Prepared Root Letter movie changes a native timestamp or unqualified compressed picture")
    meta_a, frames_a = frame_trace(decoder, stock, work / "before.hash", checkpoint)
    meta_b, frames_b = frame_trace(decoder, candidate, work / "after.hash", checkpoint)
    require(meta_a == meta_b and len(frames_a) == len(frames_b) == expected_frames,
            "Prepared Root Letter movie changes decoded frame shape")
    changed = False
    for index, (left, right) in enumerate(zip(frames_a, frames_b, strict=True)):
        require(left[:-1] == right[:-1] and (any(start <= index < stop for start, stop in ranges) or left == right),
                "Prepared Root Letter movie changes decoded time or unqualified pixels")
        changed |= left[-1] != right[-1]
    require(changed, "Prepared Root Letter movie has no visible qualified edit")


@contextmanager
def prepare_root_letter_release(plan, outputs, originals, extras, release_root, checkpoint):
    selections = root_letter_movie_uploads(plan, extras)
    if not selections:
        yield outputs, extras
        return
    current = {row["name"]: row for row in outputs if row["name"] in selections}
    require(current.keys() == selections.keys() and all(
        (row["size"], row["sha256"]) == STOCK[name][:2] for name, row in current.items()),
        "Prepared Root Letter movie would overwrite a separate native export change", "conflict")
    pending = {}
    with (trusted_tool(PROBE, checkpoint) as probe, trusted_tool(DECODER, checkpoint) as decoder,
          TemporaryDirectory(dir=release_root, prefix="root-letter-wmv-") as temporary):
        for index, (name, row) in enumerate(selections.items()):
            room = Path(temporary) / str(index)
            room.mkdir()
            stock, supplied, snapshot = originals[name], row["source"], room / "replacement.wmv"
            with (open_readonly(stock.parent, stock.name, prevent_changes=True, writable_parents=True) as source,
                  open_readonly(supplied.parent, supplied.name, prevent_changes=True, writable_parents=True) as upload):
                require(hash_stream(source, MAX_MOVIE, checkpoint=checkpoint) ==
                        {"size": STOCK[name][0], "sha256": STOCK[name][1]},
                        "Captured Root Letter movie original changed", "source_changed")
                expected = {"size": row["size"], "sha256": row["sha256"]}
                require(hash_stream(upload, MAX_MOVIE, checkpoint=checkpoint) == expected,
                        "Prepared Root Letter upload changed after sealing", "upload_changed")
                upload.seek(0)
                with snapshot.open("xb") as target:
                    while chunk := upload.read(1024**2):
                        checkpoint()
                        target.write(chunk)
                validate_movie(probe, decoder, stock, snapshot, room, STOCK[name], checkpoint)
            with snapshot.open("rb") as handle:
                require(hash_stream(handle, MAX_MOVIE, checkpoint=checkpoint) == expected,
                        "Prepared Root Letter movie changed during validation", "upload_changed")
            pending[name] = {**current[name], "path": snapshot, **expected}
        names = {row["path"] for row in selections.values()}
        yield [pending.get(row["name"], row) for row in outputs], [row for row in extras if row["path"] not in names]
