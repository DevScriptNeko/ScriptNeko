# SPDX-License-Identifier: GPL-3.0-only
"""Proposed patch extra integration; this module is private until ordinary replay."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import GameLibraryPathError, open_readonly
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.reader import hash_stream

from .prepared_kb2j_core import DONOR_LIMIT, MIB, OUTPUT_LIMIT, SCOPES, InvalidWindow, rebuild


FOLDER = "scriptneko-prepared-kb2j"
UPLOAD = f"{FOLDER}/interval.bk2"
DECODER_ENV = "SCRIPTNEKO_TRUSTED_KB2J_DECODER"
DECODER_SHA = "76f875b220251f06520a4597158a3cbe69f03d5f168406a12f6fe53cb3fd9513"
PROFILES = {
    ("profile_chaos_child_prepared_bink2:steam-title-720p-3832581", "1.0.0"): SCOPES["970570"],
    ("profile_steins_linear_prepared_bink2:steam-phone-720p", "1.0.0"): SCOPES["930910"],
    ("profile_steins_darling_prepared_bink2:steam-credits-720p", "1.0.0"): SCOPES["970560"],
}
HEX = re.compile(rb"[a-f0-9]{64}")


def require(condition, detail, code="invalid"):
    if not condition:
        raise GameAssetError(code, detail)


def identity(profile):
    return profile.get("profile_id"), profile.get("version")


def select(plan, extras, profile_lookup):
    donors = [row for row in extras if row["path"].partition("/")[0].casefold() == FOLDER]
    supplied = {row["path"].casefold() for row in extras}
    known_movies = {name.casefold() for scope in PROFILES.values()
                    for name in (scope.carrier, scope.untouched_sibling)}
    if not donors and known_movies.isdisjoint(supplied):
        return None
    profile = profile_lookup()
    scope = PROFILES.get(identity(profile))
    if scope is not None:
        protected = {scope.carrier.casefold(), scope.untouched_sibling.casefold()}
        require(protected.isdisjoint(supplied),
                "A prepared KB2j recipe conflicts with a raw movie replacement", "conflict")
    if not donors:
        return None
    require(scope is not None, "Choose the exact optional prepared KB2j edition", "lineage")
    require(len(donors) == 1 and donors[0]["path"] == UPLOAD, "Unknown or repeated KB2j interval")
    require(HEADER_MIN < donors[0]["size"] <= DONOR_LIMIT, "Prepared KB2j upload exceeds its limit", "limit")
    captured = [row for row in plan["files"] if row["name"] == scope.carrier]
    require(len(captured) == 1 and captured[0]["path"] == scope.carrier
            and (captured[0]["size"], captured[0]["sha256"]) == (scope.stock_size, scope.stock_sha256)
            and any(source["name"] == scope.carrier and source.get("archive", {}).get("codec_id")
                    == "resource_loose_raster:single-file" for source in profile["sources"]),
            "Capture the exact matching 720p native movie", "lineage")
    require(not any(row["path"].casefold() == scope.untouched_sibling.casefold() for row in plan["files"]),
            "The untouched resolution sibling must remain outside this recipe", "lineage")
    return scope, donors[0]


HEADER_MIN = 52


@contextmanager
def decoder_lease(check):
    setting = os.environ.get(DECODER_ENV)
    tool = Path(setting) if setting else None
    require(tool and tool.is_absolute() and tool.name.casefold() == "ffmpeg.exe",
            "Select the locally available approved KB2j verification tool", "decoder_unavailable")
    try:
        with open_readonly(tool.parent, tool.name, prevent_changes=True) as file:
            digest = hash_stream(file, 128*MIB, check)
            require(digest["sha256"] == DECODER_SHA, "The local KB2j verification tool differs",
                    "decoder_unavailable")
            yield tool
    except (OSError, GameLibraryPathError) as error:
        raise GameAssetError("decoder_unavailable", "Cannot lease the local KB2j verification tool") from error


def frame_rows(raw, count):
    headers = tuple(line for line in raw.splitlines() if line.startswith(b"#") and b"," not in line)
    require(b"#dimensions 0: 1280x720" in headers and any(line.startswith(b"#tb 0: ") for line in headers),
            "KB2j video decoder returned unexpected dimensions or timebase")
    rows = [tuple(cell.strip() for cell in line.split(b",")) for line in raw.splitlines()
            if line and not line.startswith(b"#")]
    require(len(rows) == count and all(len(row) == 6 and row[0] == b"0"
            and all(value.isdigit() for value in row[1:5]) and HEX.fullmatch(row[5]) for row in rows),
            "KB2j decoder returned invalid frame records or count")
    return tuple(line for line in headers if line.startswith((b"#tb 0: ", b"#dimensions 0: "))), rows


def frame_manifest(tool, path, out, count, check):
    args = ("-v", "error", "-nostdin", "-xerror", "-protocol_whitelist", "file",
            "-threads", "2", "-i", path, "-map", "0:v:0", "-an", "-fps_mode", "passthrough",
            "-threads:v", "2", "-f", "framehash", "-hash", "sha256", "pipe:1")
    try:
        return frame_rows(trace(tool, args, out, check, maximum=MIB), count)
    except GameAssetError as error:
        raise GameAssetError("invalid", "KB2j offline frame verification failed") from error


def compare_frames(stock, donor, revised, first, end):
    old_format, before = stock
    donor_format, replacement = donor
    new_format, after = revised
    require(old_format == donor_format == new_format
            and [row[:5] for row in before] == [row[:5] for row in after],
            "The rebuilt KB2j timeline differs from the original")
    require(before[:first] == after[:first] and before[end:] == after[end:],
            "The rebuilt KB2j changed a frame outside the approved interval")
    require([(row[4], row[5]) for row in after[first:end]] == [(row[4], row[5]) for row in replacement]
            and before[first:end] != after[first:end],
            "The rebuilt KB2j must reproduce the standalone prepared interval and change a picture")


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    selected = select(plan, extras, lambda: profile)
    if not selected:
        yield outputs, extras
        return
    scope, upload = selected
    expected = {"size": scope.stock_size, "sha256": scope.stock_sha256}
    captures = [row for row in outputs if row["name"] == scope.carrier]
    protected_sibling = scope.untouched_sibling.casefold()
    require(len(captures) == 1 and all(captures[0].get(key) == val for key, val in expected.items())
            and not any(row["name"].casefold() == protected_sibling for row in outputs),
            "An existing native output conflicts with this KB2j interval", "conflict")
    captured = captures[0]
    with TemporaryDirectory(dir=scratch, prefix="sn-prepared-kb2j-") as path, decoder_lease(check) as decoder:
        room = Path(path)
        donor = room/"donor.bk2"
        checked_copy(upload["source"], donor, {key: upload[key] for key in ("sha256", "size")},
                     DONOR_LIMIT, check, code="upload_changed")
        original, output = Path(originals[scope.carrier]), room/"revised.bk2"
        with open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as leased:
            require(hash_stream(leased, scope.stock_size, check) == expected,
                    "The leased KB2j source changed", "source_changed")
            try:
                with donor.open("rb") as uploaded, output.open("xb") as destination:
                    ranges = rebuild(leased, uploaded, destination, scope, check=check)
            except InvalidWindow as error:
                raise GameAssetError("invalid", str(error)) from error
            compare_frames(
                frame_manifest(decoder, original, room/"stock.txt", scope.count, check),
                frame_manifest(decoder, donor, room/"prepared.txt", scope.end-scope.first, check),
                frame_manifest(decoder, output, room/"revised.txt", scope.count, check),
                scope.first, scope.end,
            )
        with output.open("rb") as revised:
            proof = hash_stream(revised, OUTPUT_LIMIT, check)
        item = {**captured, **proof, "path": output, "kb2j_stock_ranges": ranges}
        yield [item if row is captured else row for row in outputs], [row for row in extras if row is not upload]


def after(previous, profile, plan, originals, scratch, check):
    @contextmanager
    def composed():
        with previous as (outputs, extras):
            with prepare(profile, plan, outputs, originals, extras, scratch, check) as result:
                yield result
    return composed()


def matches_output(profile, name, path):
    scope = PROFILES.get(identity(profile))
    return scope is not None and name == path == scope.carrier


def encode_output(profile, name, original, revised, destination, stock_size, output_size, ranges, check):
    scope = PROFILES.get(identity(profile))
    require(scope is not None and name == scope.carrier and scope.stock_size == stock_size and bool(ranges),
            "Unexpected target for temporary KB2j delta construction", "lineage")
    result = encode(original, revised, destination, stock_size, output_size, ranges, checkpoint=check)
    require(result["original_sha256"] == scope.stock_sha256 and result["literal_bytes"] == 0,
            "KB2j patch transport cannot contain independent stock literals")
    return result
