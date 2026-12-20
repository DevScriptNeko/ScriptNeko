# SPDX-License-Identifier: GPL-3.0-only
"""Admit two exact B-picture intervals of the original WEE3 XP3 movies."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import disk_usage
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import zlib

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy, evidence
from .game_patch_tokyo_babel_mpeg import TOOLS, tables, trace
from .tokyo_mpeg_linear import compare_structure


ARCHIVE = "data.xp3"
STOCK = {"size": 1805628836, "sha256": "9587c61069ee4eee67791b9a525237e63aa3848da9ea550bd97e21d447bbb8e8"}
IDENTITY = ("profile_wee3_legacy:windows-527190-original-en-prepared-mpeg-v1", "1.2.0")
PREFIX = "scriptneko-wee3-original"
UPLOAD_PATHS = {f"{PREFIX}/opening.mpg": "opening", f"{PREFIX}/ending.mpg": "ending"}
EXTENT_PIN = "fbffe9e195c3c0a4b21dbb9c1202db5f465e733028032a57db45d80abf67c9dd"
ENGINE = "vn_kirikiri"
CODEC = ENGINE + ":wee3-legacy-iend-xp3"
CONFIG = {"variant": "wee3-legacy-unprotected-pinned-iend-v1"}
DECODER_ENV = "SCRIPTNEKO_WEE3_ORIGINAL_TRUSTED_FFMPEG"
MAGIC = b"XP3\r\n \n\x1a\x8bg\x01"
CHUNK = 1024**2


def require(ok, message, code="invalid"):
    if not ok:
        raise GameAssetError(code, message)


def extents():
    content = Path(__file__).with_name("wee3_original_mpeg_extents.json").read_bytes()
    require(sha256(content).hexdigest() == EXTENT_PIN, "Verified original WEE3 movie extents changed", "lineage")
    return json.loads(content)


def uploads(plan, extras, *, profile_lookup=None):
    declared = [row for row in plan["files"] if row["name"] == row["path"] == ARCHIVE]
    stock = len(declared) == 1 and evidence(declared[0]) == STOCK
    selected = {}
    for row in extras:
        path = row["path"]
        if stock:
            require(path.casefold() not in {"video/ed.mpg", "video/op.mpg", "ed.mpg", "op.mpg"},
                    "Use the original WEE3 prepared inputs for these native videos", "conflict")
        if path.partition("/")[0].casefold() != PREFIX:
            continue
        require(stock, "Capture the exact original WEE3 XP3 for prepared movies", "lineage")
        role = UPLOAD_PATHS.get(path)
        require(role and role not in selected, "Unknown or repeated original WEE3 prepared media path")
        selected[role] = row
    if not selected:
        return selected
    if profile_lookup is not None:
        profile = profile_lookup()
        require((profile["profile_id"], profile["version"]) == IDENTITY,
                "Choose the original WEE3 prepared movie profile", "lineage")
    geometry = extents()
    require(all(row["size"] == geometry[role]["size"] for role, row in selected.items()),
            "Prepared original WEE3 movie must have its exact stock size", "limit")
    return selected


@contextmanager
def tools(check):
    name = os.environ.get(DECODER_ENV)
    file = Path(name) if name else None
    require(file and file.is_absolute() and file.name.casefold() == "ffmpeg.exe",
            "Configure the pinned offline WEE3 MPEG decoder", "decoder_unavailable")
    with ExitStack() as stack:
        for tool, pin in TOOLS.items():
            try:
                stream = stack.enter_context(open_readonly(file.parent, tool, prevent_changes=True))
                observed = hash_stream(stream, 128 * CHUNK, check)
            except OSError as error:
                raise GameAssetError("decoder_unavailable", "Could not lease the pinned WEE3 decoder") from error
            require(observed["sha256"] == pin, "Configured WEE3 media tools differ from verified copies",
                    "decoder_unavailable")
        yield file, file.with_name("ffprobe.exe")


def frame_rows(decoder, path, out, check):
    args = ("-v", "error", "-nostdin", "-err_detect", "explode", "-xerror", "-protocol_whitelist", "file",
            "-f", "mpeg", "-threads", "3", "-copyts", "-i", path, "-map", "0:v:0", "-an",
            "-fps_mode", "passthrough", "-enc_time_base:v", "demux", "-threads:v", "1", "-c:v", "rawvideo",
            "-f", "framehash", "-hash", "sha256", "-")
    raw = trace(decoder, args, out, check, maximum=2 * CHUNK)
    require(b"#dimensions 0: 1280x720" in raw and b"#tb 0: 1/90000" in raw,
            "Original WEE3 movie time base or resolution changed")
    rows = [tuple(cell.strip() for cell in line.split(b",")) for line in raw.splitlines()
            if not line.startswith(b"#")]
    require(all(len(row) == 6 and row[0] == b"0" and row[4] == b"1382400" and len(row[5]) == 64
                for row in rows), "Original WEE3 MPEG frame table is invalid")
    return rows


def verify_movie(stock, candidate, facts, room, decoder, probe, check):
    with stock.open("rb") as before, candidate.open("rb") as after:
        compare_structure(before, after, facts, check)
    a_lanes, a_info, original = tables(probe, stock, room / "stock-packets.json", check)
    b_lanes, b_info, edited = tables(probe, candidate, room / "edited-packets.json", check)
    require(a_lanes == b_lanes and a_info == b_info and [row["codec_name"] for row in a_lanes] == ["mpeg1video", "mp2"],
            "Original WEE3 movie stream shape or clock changed")
    require(len(original) == len(edited), "Prepared original WEE3 packet count changed")
    changed = [(left, right) for left, right in zip(original, edited, strict=True) if left != right]
    require(len(changed) == 1 and all(left["stream_index"] == right["stream_index"] == 0
                     and set(left) == set(right) and all(left[key] == right[key] for key in left if key != "data_hash")
                     for left, right in changed), "Prepared original WEE3 changes protected packet clocks or audio")
    original_frames = frame_rows(decoder, stock, room / "stock-frames.txt", check)
    edited_frames = frame_rows(decoder, candidate, room / "edited-frames.txt", check)
    require(len(original_frames) == len(edited_frames) == facts["decoded_frames"],
            "Prepared original WEE3 decoded picture count changed")
    require(all(left[:-1] == right[:-1] for left, right in zip(original_frames, edited_frames, strict=True))
            and [i for i, pair in enumerate(zip(original_frames, edited_frames, strict=True)) if pair[0] != pair[1]]
            == [facts["frame"]], "Prepared original WEE3 changed pixels outside the exact verified B-picture")


def movie_record(index, facts):
    record = index.records[facts["slot"]]
    require(record.flags == 0 and record.name == facts["member"] and len(record.segments) == 1
            and record.original == record.stored == facts["size"]
            and sha256(record.raw).hexdigest() == facts["record_sha256"],
            "The original WEE3 sealed XP3 movie record changed", "conflict")
    segment = record.segments[0]
    require(segment.method == 0 and segment.offset == facts["offset"]
            and segment.stored == segment.original == facts["size"], "Original WEE3 movie segment changed", "conflict")
    return record


def native_chunk(tag, body):
    return tag + struct.pack("<Q", len(body)) + body


def write_updated_index(output, index, replacements):
    for block in index.blocks:
        data = b"".join(replacements.get(ordinal, raw) for _, raw, ordinal in block.chunks)
        output.write(bytes((block.flag,)))
        if block.flag & 1:
            compressed = zlib.compress(data)
            output.write(struct.pack("<QQ", len(compressed), len(data)))
            output.write(compressed)
        else:
            output.write(struct.pack("<Q", len(data)))
            output.write(data)
        if block.flag & 128:
            output.write(struct.pack("<Q", output.tell() + 8))


def copy_ranges(modified):
    keep = []
    position = 19
    for start, end in sorted(modified):
        require(position <= start < end <= STOCK["size"], "Prepared original WEE3 physical spans overlap", "lineage")
        if start - position >= 65536:
            keep.append((position, position, start - position))
        position = end
    if STOCK["size"] - position >= 65536:
        keep.append((position, position, STOCK["size"] - position))
    return tuple(keep)


def merge(runtime, native, original, selected, geometry, directory, decoder, probe, check):
    require(not native.get("copy_ranges") and not native.get("residual_blocks"),
            "Original WEE3 opened an incompatible prepared archive carrier", "conflict")
    carrier = directory / ARCHIVE
    checked_copy(native["path"], carrier, evidence(native), STOCK["size"] + 256 * CHUNK, check)
    prepared, updates, windows = {}, {}, []
    original = Path(original)
    with (runtime.plugins.operation(ENGINE, invocation=_scope()) as context,
          open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as exact,
          carrier.open("rb+") as output):
        codec = context.archive_codecs[CODEC]
        require(hash_stream(exact, STOCK["size"], check) == STOCK, "Original WEE3 XP3 stock changed", "source_changed")
        stock = codec.inspect(exact, CONFIG).state
        current = codec.inspect(output, CONFIG).state
        require(len(stock.records) == len(current.records) == 2208,
                "Original WEE3 XP3 native entry count changed", "conflict")
        for role, upload in selected.items():
            check()
            fact = geometry[role]
            source_record = movie_record(stock, fact)
            require(movie_record(current, fact) == source_record, "Native export changed a prepared WEE3 movie", "conflict")
            room = directory / role
            room.mkdir()
            original_movie, candidate = room / "original.mpg", room / "prepared.mpg"
            with original_movie.open("xb") as movie:
                for chunk in codec._member_blocks(exact, source_record):
                    check()
                    movie.write(chunk)
            with original_movie.open("rb") as movie:
                require(hash_stream(movie, fact["size"], check) == evidence(fact),
                        "Original WEE3 movie stock hash differs", "source_changed")
            checked_copy(upload["source"], candidate, evidence(upload), fact["size"], check, code="upload_changed")
            verify_movie(original_movie, candidate, fact, room, decoder, probe, check)
            checksum = 1
            with candidate.open("rb") as media:
                while block := media.read(CHUNK):
                    check()
                    checksum = zlib.adler32(block, checksum)
                for lo, hi in fact["physical_picture_ranges"]:
                    offset = fact["offset"] + lo
                    media.seek(lo)
                    output.seek(offset)
                    raw = media.read(hi - lo)
                    require(len(raw) == hi - lo, "Prepared WEE3 exact picture bytes were truncated")
                    output.write(raw)
                    windows.append((offset, fact["offset"] + hi))
            updates[fact["slot"]] = native_chunk(b"File", b"".join(
                native_chunk(tag, struct.pack("<I", checksum) if tag == b"adlr" else data)
                for tag, data, _ in source_record.chunks))
            prepared[fact["slot"]] = upload["sha256"]
            candidate.unlink()
            original_movie.unlink()
        # The normal SDK result may already have an appended index after its
        # text/graphics changes. Preserve that data and append its updated view.
        output.seek(0, 2)
        offset = output.tell()
        write_updated_index(output, current, updates)
        output.seek(len(MAGIC))
        output.write(struct.pack("<Q", offset))
        output.flush()
        ending = updates.get(geometry["ending"]["slot"])

        class Readback(type(codec)):
            @staticmethod
            def _allows_large_opaque_member(name, raw):
                return (ending is not None and name == geometry["ending"]["member"] and raw == ending
                        or type(codec)._allows_large_opaque_member(name, raw))

        fresh_reader = Readback(SimpleNamespace(check=check))
        fresh = fresh_reader.inspect(output, CONFIG).state
        require(fresh.index_offset == offset and len(fresh.records) == len(current.records)
                and all(after.raw == updates.get(i, before.raw) for i, (before, after)
                        in enumerate(zip(current.records, fresh.records, strict=True))),
                "Prepared original WEE3 XP3 readback changed unrelated index entries")
        for ordinal, expected_sha in prepared.items():
            digest = sha256()
            for block in fresh_reader._member_blocks(output, fresh.records[ordinal]):
                check()
                digest.update(block)
            require(digest.hexdigest() == expected_sha, "Prepared original WEE3 movie failed native readback")
        output.seek(0)
        fingerprint = hash_stream(output, native["size"] + CHUNK, check)
    return {**native, "path": carrier, **fingerprint, "copy_ranges": copy_ranges(windows)}


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    selected = uploads(plan, extras, profile_lookup=lambda: profile)
    if not selected:
        yield outputs, extras
        return
    candidates = [row for row in outputs if row["name"] == ARCHIVE]
    require(len(candidates) == 1 and ARCHIVE in originals, "Original WEE3 native export is missing", "conflict")
    native, = candidates
    require(disk_usage(scratch).free >= native["size"] + 1024**3,
            "Original WEE3 prepared movie merge lacks local scratch space", "disk_space")
    with tools(check) as (decoder, probe), TemporaryDirectory(dir=scratch, prefix="wee3-original-mpg-") as folder:
        replacement = merge(runtime, native, originals[ARCHIVE], selected, extents(), Path(folder), decoder, probe, check)
        consumed = {row["path"] for row in selected.values()}
        yield [replacement if row is native else row for row in outputs], [
            row for row in extras if row["path"] not in consumed]


@contextmanager
def prepare_after(before, pe, runtime, fatal_en, fault_two, oxenfree, profile, plan,
                  outputs, originals, extras, scratch, check):
    with before(pe, runtime, fatal_en, fault_two, oxenfree, profile, plan,
                outputs, originals, extras, scratch, check) as (native, pending):
        with prepare(runtime, profile, plan, native, originals, pending, scratch, check) as result:
            yield result
