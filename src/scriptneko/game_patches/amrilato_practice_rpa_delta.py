# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only v2 C/X delivery for the exact Amrilato practice archive recipe."""

from gzip import GzipFile
from hashlib import sha256
import re
from struct import pack

from scriptneko.game_assets.profile_ids import canonical_profile_id
from .delta import BLOCK, CHUNK, MAGIC, MAX_BYTES, _check, _xor
from .errors import PatchError
from .reader import hash_stream

PROFILE = ("profile_expression_amrilato_combined:windows-en-practice-display-v5", "1.7.0")
STOCK = {
    "game/archive.rpa": (648_189_308, "c8a8a4d8c89ac50448ff9354908299edc007b5e8357f9e0c74c1c6faa3985746"),
    "game/data.rpa": (21_950_243, "9de06071a19d83d7325d8b24e130d96a5987dccb5f4f16c6ddba502c4adecf15"),
    "game/script.rpa": (14_797_199, "bc92c98ad60ed563359054e6c16b651c5bf69248da74bcc834bfbc61a62ab91d"),
}
RPA_HEADER = re.compile(rb"RPA-3\.0 ([0-9a-f]{16}) ([0-9a-f]{8})\n")
HEADER_BYTES = 34


def applies(profile, name, path, original):
    if (canonical_profile_id(profile.get("profile_id")), profile.get("version")) not in (PROFILE, ("profile_expression_amrilato_combined:windows-en-custom-speech-v6", "1.8.0")):
        return False
    if name != path or STOCK.get(name) != (original.get("size"), original.get("sha256")):
        raise PatchError("invalid_outputs")
    return True


def prefix(stream, size):
    stream.seek(0)
    matched = RPA_HEADER.fullmatch(stream.read(HEADER_BYTES))
    if matched is None or not HEADER_BYTES <= int(matched[1], 16) < size:
        raise PatchError("invalid_outputs")
    return int(matched[1], 16), matched[2]


def exact(handle, offset, width):
    handle.seek(offset)
    data = handle.read(width)
    if len(data) != width:
        raise PatchError("source_changed")
    return data


def encode(original, target, output, *, name, original_size, output_size, checkpoint=None, progress=None):
    if (name not in STOCK or original_size != STOCK[name][0]
            or not 2 * BLOCK <= original_size < output_size <= MAX_BYTES):
        raise PatchError("invalid_outputs")
    source_index, source_key = prefix(original, original_size)
    target_index, target_key = prefix(target, output_size)
    if not source_index < original_size <= target_index or target_key != source_key:
        raise PatchError("invalid_outputs")
    original.seek(0)
    stock = hash_stream(original, original_size, checkpoint)
    if (stock["size"], stock["sha256"]) != STOCK[name]:
        raise PatchError("source_changed")
    target.seek(0)
    digest = sha256()
    position = copied = xored = 0
    with GzipFile(fileobj=output, mode="wb", compresslevel=6, mtime=0, filename="") as wire:
        wire.write(MAGIC + pack("<QQ", original_size, output_size))
        while position < output_size:
            _check(checkpoint)
            remaining = output_size - position
            width = BLOCK if remaining >= 2 * BLOCK else remaining
            anchor = min(position, original_size - width)
            baseline = exact(original, anchor, width)
            changed = target.read(width)
            if len(changed) != width:
                raise PatchError("output_changed")
            first, end = max(position, HEADER_BYTES), min(position + width, original_size)
            if first < end:
                expected = (baseline[first - anchor:end - anchor] if anchor == position
                            else exact(original, first, end - first))
                if changed[first - position:end - position] != expected:
                    raise PatchError("output_changed")
            digest.update(changed)
            if width == BLOCK and baseline == changed:
                wire.write(b"C" + pack("<QI", anchor, width))
                copied += width
            else:
                wire.write(b"X" + pack("<QI", anchor, width))
                wire.write(_xor(baseline, changed))
                xored += width
            position += width
            if progress:
                progress(position)
        if target.read(1):
            raise PatchError("output_changed")
        wire.write(b"E")
    return dict(original_sha256=stock["sha256"], output_sha256=digest.hexdigest(),
                stock_copy_bytes=copied, stock_xor_bytes=xored, literal_bytes=0)
