# SPDX-License-Identifier: GPL-3.0-only
"""Admit independently prepared WMV for the exact Kunado Steam movie archive."""

from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
from shutil import disk_usage
from struct import unpack_from
import sys
from uuid import UUID

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.game_patches.kunado_ofl_native import TITLE_PROFILE
from scriptneko.sdk import GameAssetError

from .game_patch_cinderella_compact import checked_copy
from .game_patch_root_letter_wmv import packet_trace, trace, trusted_tool
from .game_patch_seven_days_asf import DATA, HEADER, PROPERTIES, object_at, objects
from .game_patch_seven_days_guard import decoded_presentation_clock, playback, split

PROFILE = ("profile_kunado_speakers:windows-1934910-en-native-ui-prepared-wmv-v4", "1.5.0")
PREFIX = "scriptneko-kunado"
ARCHIVE = "video.xp3"
STOCK = (946_558_437, "118918d333a1099530540e406d66c216445b60ef4561662584b66b64236c92df")
CONFIG = {"variant": "standard-unprotected-chain-v1"}
SIMPLE_INDEX = UUID("33000890-e5b1-11cf-89f4-00a0c90349cb").bytes_le
TOOLS = (
    ("SCRIPTNEKO_KUNADO_FFPROBE", "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"),
    ("SCRIPTNEKO_KUNADO_FFMPEG", "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705"),
)
MEMBERS = json.loads(Path(__file__).with_name("kunado_wmv_catalog.json").read_bytes())["members"]
UPLOAD = {f"{PREFIX}/{name}": name for name in MEMBERS}
LIMIT = 256 * 1024**2


def require(condition, message, code="invalid"):
    if not condition:
        raise GameAssetError(code, message)


def selections(plan, extras, profile_lookup):
    rows = [row for row in extras if row["path"].split("/", 1)[0].casefold() == PREFIX]
    if not rows:
        return {}
    require(all(row["path"] in UPLOAD for row in rows) and len({row["path"] for row in rows}) == len(rows),
            "Choose unique qualified Kunado prepared movie paths", "conflict")
    profile = profile_lookup()
    require((profile["profile_id"], profile["version"]) in (PROFILE, TITLE_PROFILE),
            "The selected project does not use the exact Kunado movie profile", "lineage")
    require(all(0 < row["size"] <= LIMIT for row in rows), "A Kunado movie exceeds its size limit", "limit")
    require([(row["size"], row["sha256"]) for row in plan["files"] if row["name"] == row["path"] == ARCHIVE] == [STOCK],
            "Capture the exact original Kunado video archive", "lineage")
    return {UPLOAD[row["path"]]: row for row in rows}


def basic_index(path):
    end = path.stat().st_size
    with path.open("rb") as stream:
        prefix = stream.read(30)
        guid, header_end = object_at(prefix, 0, end)
        require(guid == HEADER and 30 <= header_end <= 64 * 1024, "Invalid Kunado ASF header")
        header = prefix + stream.read(header_end - 30)
        start, = (begin for identifier, begin, _ in objects(header, 30, header_end) if identifier == PROPERTIES)
        count, = unpack_from("<Q", header, start + 56)
        guid, data_end = object_at(stream.read(24), 0, end - header_end)
        require(guid == DATA and data_end >= 50, "Missing ASF data section")
        file_id = stream.read(16)
        stream.seek(header_end + data_end)
        prior = -1
        while stream.tell() < end:
            offset = stream.tell()
            guid, length = object_at(stream.read(24), 0, end - offset)
            if guid != SIMPLE_INDEX:
                stream.seek(offset + length)
                continue
            require(length >= 56 and stream.read(16) == file_id, "ASF index references another file")
            interval, maximum, entries = unpack_from("<QII", stream.read(16))
            require(interval and maximum and 0 < entries < 10_000 and length == 56 + entries * 6,
                    "Invalid ASF index length")
            for _ in range(entries):
                packet, span = unpack_from("<IH", stream.read(6))
                require(prior <= packet < count and span <= maximum and packet + span <= count,
                        "ASF seek entry escapes native packets")
                prior = packet
            return
    raise GameAssetError("invalid", "Prepared Kunado movie has no basic native seek index")


def windows_trace(path, expected, output, check):
    require(sys.platform == "win32", "Kunado prepared movies need native Windows ASF verification", "decoder_unavailable")
    helper = Path(__file__).with_name("game_patch_kunado_mf.py")
    report = trace(Path(sys.executable), ("-I", "-B", helper, path), output, check).splitlines()
    require(len(report) == expected + 1 and report[0] in {b"3231564e", b"32595559"},
            "Native Windows decoded picture geometry or count changed")
    try:
        clocks = [tuple(map(int, row.split())) for row in report[1:]]
    except ValueError as error:
        raise GameAssetError("invalid", "Windows returned invalid ASF clocks") from error
    require(all(len(row) == 2 for row in clocks) and all(a[0] < b[0] for a, b in zip(clocks, clocks[1:])),
            "Invalid native ASF presentation clock")
    return report[0], clocks


def validate(original, prepared, member, room, tools, check):
    duration = playback(original)
    require(0 < duration < 135 * 10_000_000 and playback(prepared) == duration, "Kunado ASF duration changed")
    basic_index(prepared)
    probe, decoder = tools
    stock, stock_packets = split(*packet_trace(probe, original, room / "stock.json", check))
    edited, edited_packets = split(*packet_trace(probe, prepared, room / "prepared.json", check))
    info = MEMBERS[member]
    video_fields = ("index", "codec_name", "codec_tag_string", "width", "height", "pix_fmt", "avg_frame_rate", "start_pts", "time_base")
    audio_fields = ("index", "codec_name", "codec_tag_string", "sample_rate", "channels", "channel_layout",
                    "start_pts", "time_base", "extradata_hash")
    require(all(stock["video"].get(key) == edited["video"].get(key) for key in video_fields)
            and (edited["video"]["width"], edited["video"]["height"], edited["video"]["codec_name"]) == (1280, 720, info["video"]),
            "Original Kunado picture codec or geometry changed")
    require(all(stock["audio"].get(key) == edited["audio"].get(key) for key in audio_fields)
            and edited["audio"]["codec_name"] == info["audio"]
            and stock_packets["audio"] == edited_packets["audio"] and len(stock_packets["audio"]) == info["audio_packets"],
            "Original Kunado encoded audio or its timing changed")
    old, new = (rows["video"] for rows in (stock_packets, edited_packets))
    keys = ("pts", "dts", "duration")
    before, after = ([tuple(row.get(key) for key in keys) for row in listed] for listed in (old, new))
    require(len(before) == info["frames"] and before == after and all(type(pts) is int and pts == dts for pts,dts,_ in after)
            and all(a[0] < b[0] for a,b in zip(after, after[1:])), "Kunado video packet clocks changed")
    require([row["data_hash"] for row in old] != [row["data_hash"] for row in new], "Prepared Kunado movie has no picture change")
    require(decoded_presentation_clock(decoder, prepared, room / "decode.log", check) == [row[0] for row in after],
            "Prepared Kunado decoded picture clock changed")
    require(windows_trace(original, info["frames"], room / "stock-ms.txt", check)
            == windows_trace(prepared, info["frames"], room / "prepared-ms.txt", check),
            "Windows Media Foundation output geometry or decoded clocks changed")


def same_prefix(original, edited, check):
    original.seek(0)
    edited.seek(0)
    head, output = original.read(19), edited.read(19)
    require(head[:11] == output[:11] and unpack_from("<Q", output, 11)[0] >= STOCK[0],
            "The rebuilt Kunado archive changed its original header structure")
    total = 19
    for block in iter(lambda: original.read(1024**2), b""):
        check()
        require(edited.read(len(block)) == block, "Prepared Kunado archive is not append-only")
        total += len(block)
    require(total == STOCK[0], "Original Kunado movie carrier changed unexpectedly")


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan, extras, lambda: profile)
    if not chosen:
        yield outputs, extras
        return
    native, = (row for row in outputs if row["name"] == ARCHIVE)
    require((native["size"], native["sha256"]) == STOCK and ARCHIVE in originals,
            "Prepared movie cannot overwrite a changed native Kunado export", "conflict")
    limit = STOCK[0] + sum(row["size"] for row in chosen.values()) + 2 * 1024**2
    require(disk_usage(scratch).free > limit * 2 + LIMIT * 2, "Insufficient space for native Kunado media staging", "limit")
    path = Path(originals[ARCHIVE])
    with ExitStack() as stack:
        from tempfile import TemporaryDirectory

        room = Path(stack.enter_context(TemporaryDirectory(dir=scratch, prefix="sn-kunado-asf-host-")))
        tools = tuple(stack.enter_context(trusted_tool(spec, check)) for spec in TOOLS)
        provider = stack.enter_context(runtime.plugins.operation("vn_kirikiri", invocation=_scope()))
        codec = provider.archive_codecs["vn_kirikiri:xp3"]
        original = stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True))
        require(hash_stream(original, STOCK[0], check) == {"size": STOCK[0], "sha256": STOCK[1]},
                "The captured Kunado stock archive changed", "source_changed")
        index = codec.inspect(original, CONFIG)
        require({member.name: member.size for member in index.members} == {name: info["size"] for name, info in MEMBERS.items()},
                "The stock Kunado movie index does not match its certified slots", "lineage")
        replacements, hashes = {}, {name: info["sha256"] for name, info in MEMBERS.items()}
        for name, extra in chosen.items():
            check()
            item, = (member for member in index.members if member.name == name)
            folder = room / name
            folder.mkdir()
            original_movie, prepared = folder / "original.wmv", folder / "prepared.wmv"
            with original_movie.open("xb") as stock:
                codec.read_member(original, index, item.key, stock, CONFIG)
            with original_movie.open("rb") as captured:
                require(hash_stream(captured, LIMIT, check)["sha256"] == hashes[name], "Captured Kunado member changed")
            expected = {key: extra[key] for key in ("size", "sha256")}
            checked_copy(extra["source"], prepared, expected, LIMIT, check, code="upload_changed")
            validate(original_movie, prepared, name, folder, tools, check)
            original_movie.unlink()
            replacements[item.key] = stack.enter_context(prepared.open("rb"))
            hashes[name] = expected["sha256"]
        revised = room / ARCHIVE
        with revised.open("xb") as output:
            codec.rebuild(original, index, replacements, output, CONFIG)
        with revised.open("rb") as fresh:
            same_prefix(original, fresh, check)
            rebuilt = codec.inspect(fresh, CONFIG)
            require([(item.key, item.name) for item in rebuilt.members] == [(item.key, item.name) for item in index.members],
                    "Rebuilt Kunado movie index changed name or order")
            for item in rebuilt.members:
                readback = room / "readback.wmv"
                with readback.open("xb") as writer:
                    codec.read_member(fresh, rebuilt, item.key, writer, CONFIG)
                with readback.open("rb") as clip:
                    require(hash_stream(clip, LIMIT, check)["sha256"] == hashes[item.name], "A rebuilt Kunado member differs")
                readback.unlink()
            fresh.seek(0)
            metadata = hash_stream(fresh, limit, check)
        yield ([dict(row, path=revised, **metadata) if row["name"] == ARCHIVE else row for row in outputs],
               [row for row in extras if row["path"] not in UPLOAD])

@contextmanager
def prepare_after(earlier, runtime, profile, plan, outputs, originals, extras, scratch, check):
    with earlier(runtime, profile, plan, outputs, originals, extras, scratch, check) as (base, remaining):
        with prepare(runtime, profile, plan, base, originals, remaining, scratch, check) as result:
            yield result
