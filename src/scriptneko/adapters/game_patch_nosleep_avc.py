# SPDX-License-Identifier: GPL-3.0-only
"""Verify scoped prepared AVC access units and graft them into exact No Sleep originals."""

from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path
from struct import pack
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .nosleep_avc_stock import STOCK
from .nosleep_avc_title_groups import TITLE_PROFILE, TITLE_STOCK
from scriptneko.game_patches.nosleep_finale_avc_stock import PROFILE as FINALE_PROFILE, SLOT as FINALE_SLOT, STOCK as FINALE_STOCK

from scriptneko.game_patches.nosleep_finale_extra_stock import PROFILE as EXTRA_PROFILE, STOCKS as EXTRA_SLOTS

from scriptneko.game_patches.nosleep_finale_union_stock import PROFILE as UNION_PROFILE, STOCKS as UNION_SLOTS

FINALE_CATALOG = {**TITLE_STOCK, FINALE_SLOT: FINALE_STOCK}
EXTRA_CATALOG = {**FINALE_CATALOG, **EXTRA_SLOTS}
UNION_CATALOG = {**EXTRA_CATALOG, **UNION_SLOTS}


MAGIC = b"NSAVC1\x00\x00"
PREFIX = "scriptneko-nosleep-avc"
VERSION = "1.3.0"
PROFILE_IDS = frozenset(
    f"profile_nosleep_native_assets:{locale}-native-linked-avc-v3"
    for locale in ("en", "ja", "zh_cn", "zh_tw")
)
FFMPEG_PIN = "1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705"
FFMPEG_SETTING = "SCRIPTNEKO_NOSLEEP_TRUSTED_FFMPEG"
SPS = bytes.fromhex("674d4029d900780227e5c044000003000400000300f03c60c920")
PPS = frozenset(bytes.fromhex(value) for value in (
    "68ebc08cb2", "68ebc132c8", "68ebccb2", "68ebc112c8", "68ebc084b2", "68ebc0c4b2",
))
CHUNK = 1024**2
FRAME_SIZE = 1920 * 1080 * 3 // 2


def supports_profile(identity, version):
    return ((identity, version) in (TITLE_PROFILE, FINALE_PROFILE, EXTRA_PROFILE, UNION_PROFILE) or (identity in PROFILE_IDS and version == VERSION)
            or (identity, version) in (('profile_nosleep_native_assets:en-native-linked-launcher-v4', '1.4.0'), ('profile_nosleep_native_assets:en-native-linked-launcher-display-v5', '1.5.0')))


def require(value, message, code="invalid"):
    if not value:
        raise GameAssetError(code, message)


def upload_limit(groups):
    return len(MAGIC) + 4 + sum(4 + sum(4 + size for _, size in spans) for spans in groups.values())


def stock_for(profile):
    identity = (profile.get("profile_id"), profile.get("version"))
    if identity == UNION_PROFILE:
        return UNION_CATALOG
    if identity == EXTRA_PROFILE:
        return EXTRA_CATALOG
    if identity == FINALE_PROFILE:
        return FINALE_CATALOG
    return TITLE_STOCK if identity == TITLE_PROFILE else STOCK


def nosleep_avc_uploads(plan, uploads, *, profile=None, profile_lookup=None):
    matching = [upload for upload in uploads if upload["path"].partition("/")[0].casefold() == PREFIX]
    if not matching:
        return {}
    profile = profile_lookup() if profile_lookup is not None else (profile or {})
    catalog = stock_for(profile)
    stocks = {row["name"]: row for row in plan["files"] if row["path"] == row["name"]}
    result = {}
    for upload in matching:
        parent, _, label = upload["path"].partition("/")
        require(parent == PREFIX and label.endswith(".nsavc"), "Invalid No Sleep prepared AVC path")
        slot = label.removesuffix(".nsavc")
        require(slot in catalog and slot not in result, "Unknown or duplicate No Sleep prepared AVC slot")
        path, size, digest, groups = catalog[slot]
        match = stocks.get(path)
        require(match and (match["size"], match["sha256"]) == (size, digest),
                "Capture the exact No Sleep movie original before adding prepared video", "lineage")
        require(len(MAGIC)+8 < upload["size"] <= upload_limit(groups), "No Sleep prepared AVC exceeds its bounded extent")
        result[slot] = upload
    return result


def access_units(body):
    units = []
    position = 0
    while position < len(body):
        length = int.from_bytes(body[position:position+4], "big")
        start, stop = position + 4, position + 4 + length
        require(0 < length and stop <= len(body) and not body[start] & 0x80, "Invalid AVC NAL extent")
        units.append(body[start:stop])
        require(len(units) <= 6, "Unexpected number of AVC NAL units")
        position = stop
    return units


def _types(units):
    return [unit[0] & 31 for unit in units]


def _approved_packet(body, first):
    units = access_units(body)
    require(_types(units) == ([9, 7, 8, 5] if first else [9, 1]), "Unexpected prepared AVC frame layout")
    if first:
        require(units[1] == SPS and units[2] in PPS, "Prepared AVC encoder configuration is unsupported")
    return units


def _uint(source):
    raw = source.read(4)
    require(len(raw) == 4, "Truncated prepared AVC integer")
    return int.from_bytes(raw, "big")


def prepared_groups(payload, groups):
    source = BytesIO(payload)
    require(source.read(len(MAGIC)) == MAGIC, "Unknown prepared AVC file format")
    count = _uint(source)
    require(1 <= count <= len(groups), "No Sleep prepared AVC has an invalid group count")
    seen = set()
    for _ in range(count):
        start = _uint(source)
        require(start in groups and start not in seen, "No Sleep prepared AVC has an unqualified or repeated group")
        seen.add(start)
        replacement = []
        for index, (_, size) in enumerate(groups[start]):
            length = _uint(source)
            require(0 < length <= size and (size == length or size - length >= 6), "AVC sample exceeds its stock extent")
            body = source.read(length)
            require(len(body) == length, "Truncated prepared AVC packet")
            _approved_packet(body, index == 0)
            replacement.append(body)
        yield start, replacement
    require(not source.read(1), "Trailing bytes in prepared AVC delivery")


@contextmanager
def trusted_ffmpeg(checkpoint):
    setting = os.getenv(FFMPEG_SETTING)
    tool = Path(setting) if setting else None
    require(tool is not None and tool.is_absolute() and tool.suffix.casefold() == ".exe",
            "The pinned No Sleep offline decoder is unavailable", "decoder_unavailable")
    with open_readonly(tool.parent, tool.name, prevent_changes=True) as opened:
        require(hash_stream(opened, 128 * CHUNK, checkpoint=checkpoint)["sha256"] == FFMPEG_PIN,
                "Configured No Sleep decoder does not match its trusted SHA-256", "decoder_unavailable")
        yield tool


def _decode_group(tool, room, name, packets, checkpoint):
    require(len(packets) in (20, 30), "Unsupported stock AVC group length")
    bitstream, trace = room / f"{name}.h264", room / f"{name}.hash"
    with bitstream.open("xb") as stream:
        for packet in packets:
            for nal in access_units(packet):
                stream.write(b"\x00\x00\x00\x01" + nal)
    env = {key: value for key, value in os.environ.items() if key.upper() != "FFREPORT"}
    command = [tool, "-v", "error", "-nostdin", "-xerror", "-err_detect", "explode", "-protocol_whitelist", "file",
               "-f", "h264", "-threads", "2", "-i", bitstream, "-map", "0:v:0", "-an",
               "-fps_mode", "passthrough", "-threads:v", "1", "-f", "framehash", "-hash", "sha256", "-"]
    with trace.open("xb") as output, subprocess.Popen(
        command, cwd=tool.parent, env=env, stdin=subprocess.DEVNULL,
        stdout=output, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        deadline = monotonic() + 40
        try:
            while process.poll() is None:
                checkpoint()
                require(monotonic() < deadline and trace.stat().st_size < 32 * 1024,
                        "Prepared AVC decode exceeded its bound", "decoder_timeout")
                try:
                    process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
            require(process.returncode == 0 and trace.stat().st_size < 32 * 1024, "Prepared AVC failed strict decode")
        finally:
            if process.poll() is None:
                process.kill()
    lines = trace.read_bytes().splitlines()
    require(b"#dimensions 0: 1920x1080" in lines, "Prepared AVC dimensions changed")
    frames = [line.split(b",") for line in lines if line and not line.startswith(b"#")]
    require(len(frames) == len(packets) and all(len(row) == 6 and int(row[4]) == FRAME_SIZE for row in frames),
            "Prepared AVC decode did not produce the exact stock group frame count")
    return frames


def _filler(body, size):
    spare = size - len(body)
    return (body + pack(">I", spare-4) + b"\x0c" + b"\xff" * (spare-6) + b"\x80") if spare else body


def _patch_slot(source, replacement, upload, stock, tool, room, checkpoint):
    _, size, digest, stock_groups = stock
    limit = upload_limit(stock_groups)
    sealed = {"size": upload["size"], "sha256": upload["sha256"]}
    input_path = Path(upload["source"])
    with (open_readonly(input_path.parent, input_path.name, prevent_changes=True, writable_parents=True) as prepared,
          open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as stock):
        require(hash_stream(prepared, limit, checkpoint=checkpoint) == sealed,
                "Prepared AVC changed after sealing", "upload_changed")
        prepared.seek(0)
        groups = list(prepared_groups(prepared.read(limit + 1), stock_groups))
        require(hash_stream(stock, size, checkpoint=checkpoint) == {"size": size, "sha256": digest},
                "Captured No Sleep movie original changed", "source_changed")
        for start, packets in groups:
            original = []
            for offset, length in stock_groups[start]:
                stock.seek(offset)
                original.append(stock.read(length))
            baseline = _decode_group(tool, room, f"{start}-stock", original, checkpoint)
            edited = _decode_group(tool, room, f"{start}-replacement", packets, checkpoint)
            require(all(a[:-1] == b[:-1] for a, b in zip(baseline, edited, strict=True))
                    and any(a[-1] != b[-1] for a, b in zip(baseline, edited, strict=True)),
                    "Prepared AVC must preserve frame ordering and change a decoded picture")
        stock.seek(0)
        with replacement.open("x+b") as output:
            while chunk := stock.read(CHUNK):
                checkpoint()
                output.write(chunk)
            for start, packets in groups:
                for packet, (offset, length) in zip(packets, stock_groups[start], strict=True):
                    output.seek(offset)
                    output.write(_filler(packet, length))
            output.seek(0)
            result = hash_stream(output, size, checkpoint=checkpoint)
            require(result["size"] == size and result["sha256"] != digest, "Prepared AVC failed fixed-extent output")
    return result


@contextmanager
def prepare_nosleep_avc_release(profile, plan, outputs, originals, extras, release_dir, checkpoint):
    selected = nosleep_avc_uploads(plan, extras, profile=profile)
    if not selected:
        yield outputs, extras
        return
    require(supports_profile(profile.get("profile_id"), profile.get("version")),
            "Select No Sleep's exact prepared-movie recipe", "lineage")
    catalog = stock_for(profile)
    by_name = {row["name"]: row for row in outputs}
    replacements = {}
    with (trusted_ffmpeg(checkpoint) as tool,
          TemporaryDirectory(dir=release_dir, prefix="nosleep-avc-") as scratch):
        for slot, upload in selected.items():
            checkpoint()
            name, size, digest, _ = catalog[slot]
            old = by_name.get(name)
            require(old and (old["size"], old["sha256"]) == (size, digest),
                    "Prepared AVC would replace a native export change", "conflict")
            room = Path(scratch) / slot
            room.mkdir()
            candidate = room / "prepared.bundle"
            evidence = _patch_slot(Path(originals[name]), candidate, upload, catalog[slot], tool, room, checkpoint)
            replacements[name] = {**old, "path": candidate, **evidence}
        consumed = {row["path"] for row in selected.values()}
        yield [replacements.get(row["name"], row) for row in outputs], [row for row in extras if row["path"] not in consumed]
