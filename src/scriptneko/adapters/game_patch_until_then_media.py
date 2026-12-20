# SPDX-License-Identifier: GPL-3.0-only
"""Merge prepared movies and HDR textures into the exact installed Until Then PCK."""
from contextlib import contextmanager, ExitStack, nullcontext
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from shutil import disk_usage
from struct import unpack
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import Cancellation
from .game_patch_until_then_hdr import HDR_ROOT, HDR_MEMBERS, validate_hdr


ARCHIVE = "UntilThen.pck"
ARCHIVE_SIZE = 3_488_040_345
ARCHIVE_SHA256 = "303f6f2bba7e912b9868437ec75811c7a46c657e999f8032a6a0823b867b6ef0"
PROVIDER = "vn_godot_container"
CODEC = "vn_godot_container:pck"
VARIANT = "pck-v2-godot-4.1.4-editor16-plain-exact-v1"
EXTRA_ROOT = "prepared-media/"
MAX_VIDEO = 32 * 1024**2
PROBE_ENV = "SCRIPTNEKO_UNTIL_THEN_TRUSTED_FFPROBE"
PROBE_SHA256 = "54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c"
MEMBERS = frozenset((
    "assets/videos/rdvt/ch1sc1b/ageofkings.ogv",
    "assets/videos/rdvt/ch1sc1b/dalgona.ogv",
    "assets/videos/rdvt/ch1sc1b/thrift.ogv",
    "assets/videos/rdvt/ch1sc1b/umbrella.ogv",
    "assets/videos/rdvt/ch1sc3/angryme.ogv",
    "assets/videos/rdvt/ch1sc3/fitcheck.ogv",
    "assets/videos/rdvt/ch1sc3/hertz.ogv",
    "assets/videos/rdvt/ch1sc5/adulting.ogv",
    "assets/videos/rdvt/ch1sc5/aita.ogv",
    "assets/videos/rdvt/ch1sc5/cats.ogv",
    "scenes/_main/ch4sc4b/assets/videos/flashback_ch2sc2c.ogv",
    "ui/components/CCVideo/Bad_Apple.ogv",
))
THEORA, VORBIS = b"\x80theora", b"\x01vorbis"


def selections(plan, extras):
    if not any(row["name"] == row["path"] == ARCHIVE and row["size"] == ARCHIVE_SIZE
               and row["sha256"] == ARCHIVE_SHA256 for row in plan["files"]):
        return {}
    result = {}
    for extra in extras:
        path = extra["path"]
        if path.casefold().startswith(HDR_ROOT):
            member = path[len(HDR_ROOT):]
            if not path.startswith(HDR_ROOT) or member not in HDR_MEMBERS or member in result:
                raise GameAssetError("conflict", "Prepared Until Then HDR textures require their exact native paths under prepared-hdr/")
            if extra["size"] != HDR_MEMBERS[member][0]:
                raise GameAssetError("invalid", "The prepared Until Then HDR texture has the wrong native size")
        elif path.casefold().startswith(EXTRA_ROOT):
            member = path[len(EXTRA_ROOT):]
            if not path.startswith(EXTRA_ROOT) or member not in MEMBERS or member in result:
                raise GameAssetError("conflict", "Prepared Until Then clips must use their exact native paths under prepared-media/")
            if not 0 < extra["size"] <= MAX_VIDEO:
                raise GameAssetError("limit", "Prepared Until Then clips are limited to 32 MiB each")
        else:
            continue
        result[member] = extra
    return result


def invalid():
    return GameAssetError("invalid", "Prepared Until Then movie does not preserve native headers, frame times and audio")


def ogg_witnesses(raw, check):
    streams = {}
    position = 0
    while position < len(raw):
        check()
        page = position
        if raw[page:page + 5] != b"OggS\0" or page + 27 > len(raw):
            raise invalid()
        flags, serial, sequence = unpack("<B8xII", raw[page + 5:page + 22])
        count = raw[page + 26]
        table = raw[page + 27:page + 27 + count]
        position = page + 27 + count + sum(table)
        if flags & ~7 or len(table) != count or not count or position > len(raw):
            raise invalid()
        if serial not in streams:
            codec = raw[page + 27 + count:page + 34 + count]
            if len(streams) >= 2 or codec not in (THEORA, VORBIS):
                raise invalid()
            streams[serial] = [codec, 0, False, False, sha256(), [], bytearray()]
        stream = streams[serial]
        codec, expected, pending, ended, fingerprint, headers, packet = stream
        if ended or expected != sequence or bool(flags & 2) != (sequence == 0) or bool(flags & 1) != pending:
            raise invalid()
        fingerprint.update(memoryview(raw)[page:position])
        offset = page + 27 + count
        if codec == THEORA and len(headers) < 3:
            for size in table:
                packet.extend(raw[offset:offset + size])
                offset += size
                if len(packet) > 64 * 1024:
                    raise invalid()
                if size < 255:
                    headers.append(bytes(packet))
                    packet.clear()
                    if len(headers) == 3:
                        break
        stream[1:4] = [expected + 1, table[-1] == 255, bool(flags & 4)]
    qualified = {stream[0]: stream for stream in streams.values()}
    if set(qualified) != {THEORA, VORBIS} or any(row[2] or not row[3] for row in streams.values()):
        raise invalid()
    video, audio = qualified[THEORA], qualified[VORBIS]
    if len(video[5]) != 3:
        raise invalid()
    return tuple(video[5]), audio[4].digest(), video[4].digest()


@contextmanager
def probe_executable(check):
    value = os.environ.get(PROBE_ENV)
    path = Path(value) if value else None
    if path is None or not path.is_absolute() or path.suffix.lower() != ".exe":
        raise GameAssetError("decoder_unavailable", "The optional pinned Until Then offline decoder is unavailable")
    with ExitStack() as stack:
        try:
            locked = stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True))
            observed = hash_stream(locked, 128 * 1024**2, check)
        except OSError as error:
            raise GameAssetError("decoder_unavailable", "The Until Then offline decoder cannot be opened") from error
        if observed["sha256"] != PROBE_SHA256:
            raise GameAssetError("decoder_unavailable", "The Until Then offline decoder does not match its trusted hash")
        yield path


def frame_clock(probe, clip, work, check):
    argv = [str(probe), "-v", "error", "-protocol_whitelist", "file", "-f", "ogg",
            "-threads", "1", "-select_streams", "v:0", "-show_frames",
            "-show_entries", "frame=pts,pkt_dts,duration,width,height,pix_fmt", "-of", "json", str(clip)]
    prefix = work / "frames.json"
    errors = work / "probe-errors.txt"
    limit = 1024**2
    with prefix.open("wb") as output, errors.open("wb") as stderr, subprocess.Popen(
            argv, cwd=probe.parent, stdin=subprocess.DEVNULL, stdout=output, stderr=stderr,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as command:
        deadline = monotonic() + 90
        try:
            while command.poll() is None:
                check()
                if monotonic() >= deadline or max(prefix.stat().st_size, errors.stat().st_size) > limit:
                    raise GameAssetError("limit", "Until Then movie decoding exceeded its bound")
                try:
                    command.wait(timeout=.15)
                except subprocess.TimeoutExpired:
                    continue
            if command.returncode or errors.stat().st_size or prefix.stat().st_size > limit:
                raise invalid()
        finally:
            if command.poll() is None:
                command.kill()
    try:
        frames = json.loads(prefix.read_bytes())["frames"]
        if not isinstance(frames, list) or not 1 <= len(frames) <= 2400 or any(
                not isinstance(row, dict) or "pts" not in row for row in frames):
            raise invalid()
        return frames
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise invalid() from error


def validate_clip(stock, supplied, probe, work, check):
    stock_headers, stock_audio, stock_video = ogg_witnesses(stock, check)
    new_headers, new_audio, new_video = ogg_witnesses(supplied, check)
    if (stock_headers, stock_audio) != (new_headers, new_audio) or stock_video == new_video:
        raise invalid()
    base, edit = work / "original.ogv", work / "replacement.ogv"
    base.write_bytes(stock)
    edit.write_bytes(supplied)
    if frame_clock(probe, base, work, check) != frame_clock(probe, edit, work, check):
        raise invalid()


def merge(runtime, outputs, originals, prepared, work, probe, check):
    matching = [row for row in outputs if row["name"] == ARCHIVE]
    if len(matching) != 1:
        raise GameAssetError("lineage", "Prepared assets require a sealed Until Then export")
    native, = matching
    target = work / ARCHIVE
    attachment_bytes = sum(row["size"] for row in prepared.values())
    if disk_usage(work).free < native["size"] + attachment_bytes + 256 * 1024**2:
        raise GameAssetError("limit", "Not enough storage to merge the prepared Until Then assets")
    config = {"variant": VARIANT, "projection_names": sorted(prepared)}
    original, baseline = (Path(path) for path in (originals[ARCHIVE], native["path"]))
    invocation = replace(_scope(), cancellation=Cancellation(check))
    with runtime.plugins.operation(PROVIDER, invocation=invocation) as context, ExitStack() as stack:
        codec = context.archive_codecs[CODEC]
        stock = stack.enter_context(open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True))
        exported = stack.enter_context(open_readonly(baseline.parent, baseline.name, prevent_changes=True, writable_parents=True))
        if hash_stream(exported, native["size"], check) != {"size": native["size"], "sha256": native["sha256"]}:
            raise GameAssetError("output_changed", "The sealed Until Then export changed before the prepared asset merge")
        stock_index = codec.inspect(stock, config)
        delivered = codec.inspect(exported, config)
        by_name = {member.name: member for member in stock_index.members}
        sealed = {member.name: member for member in delivered.members}
        if by_name.keys() != prepared.keys() or by_name.keys() != sealed.keys():
            raise GameAssetError("lineage", "The declared asset does not match the installed Until Then archive")
        replacements = {}
        for name, extra in prepared.items():
            check()
            before, baseline_media = BytesIO(), BytesIO()
            codec.read_member(stock, stock_index, by_name[name].key, before, config)
            codec.read_member(exported, delivered, sealed[name].key, baseline_media, config)
            if before.getbuffer() != baseline_media.getbuffer():
                raise GameAssetError("conflict", "The SDK export already changed a selected Until Then asset")
            path = extra["source"]
            with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as upload:
                data = upload.read(extra["size"] + 1)
            if len(data) != extra["size"] or sha256(data).hexdigest() != extra["sha256"]:
                raise GameAssetError("upload_changed", "The prepared Until Then asset changed after upload")
            if name in HDR_MEMBERS:
                size, digest = HDR_MEMBERS[name]
                if before.getbuffer() == data:
                    raise GameAssetError("invalid", "The prepared Until Then HDR texture has no changes")
                validate_hdr(before.getbuffer(), data, size, digest, check)
            else:
                validate_clip(before.getvalue(), data, probe, work, check)
            replacements[sealed[name].key] = BytesIO(data)
        with target.open("x+b") as merged:
            codec.rebuild(exported, delivered, replacements, merged, config)
            merged.flush()
            fresh = codec.inspect(merged, config)
            for member in fresh.members:
                observation = BytesIO()
                codec.read_member(merged, fresh, member.key, observation, config)
                if sha256(observation.getbuffer()).hexdigest() != prepared[member.name]["sha256"]:
                    raise GameAssetError("invalid", "A prepared Until Then asset failed fresh native readback")
            merged.seek(0)
            measured = hash_stream(merged, native["size"] + 2 * attachment_bytes, check)
    validated_members = {name: row["sha256"] for name, row in prepared.items()}
    return [({**row, "path": target, **measured,
              "until_then_validated_prepared_members_sha256": validated_members}
             if row is native else row) for row in outputs]


@contextmanager
def prepare_until_then_release(runtime, plan, outputs, originals, extras, room, check):
    prepared = selections(plan, extras)
    if not prepared:
        yield outputs, extras
        return
    probe_context = probe_executable(check) if MEMBERS.intersection(prepared) else nullcontext()
    with probe_context as probe, TemporaryDirectory(dir=room, prefix="until-then-media-") as scratch:
        try:
            final = merge(runtime, outputs, originals, prepared, Path(scratch), probe, check)
        except GameAssetError:
            raise
        except (OSError, ValueError) as error:
            if getattr(error, "code", None) in {"cancelled", "shutdown", "source_changed"}:
                raise
            raise GameAssetError("invalid", "The prepared Until Then assets failed native merging") from error
        consumed = {row["path"] for row in prepared.values()}
        yield final, [row for row in extras if row["path"] not in consumed]
