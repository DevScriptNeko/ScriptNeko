# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for the optional MAMIYA Windows shell recipe."""

from hashlib import sha256
from io import BytesIO
import struct
from zlib import crc32

from PIL import Image

from scriptneko.sdk import GameAssetError, decode_png_rgba

from .delta import CHUNK, _check
from .delta_fixed_ranges import encode as encode_ranges
from .errors import PatchError


PROFILE = ("profile_mamiya_localization:steam-windows-1394930-launcher-icons", "1.4.0")
NAME = "MAMIYA.exe"
PIN = "2efc00e050ec9deedec601244bda96d0038f6ddf2a1f26b3fc834e7573d5322b"
SIZE = 104615424
SLOTS = (
    (16, 103794624, 1128),
    (24, 103795752, 2440),
    (32, 103798192, 4264),
    (48, 103802456, 9640),
    (256, 103812096, 48217),
)


def applies(profile, item):
    if (profile.get("profile_id"), profile.get("version")) != PROFILE:
        return False
    if item["name"] != NAME or item["path"] != NAME or item["original"]["sha256"] != PIN:
        raise PatchError("invalid_outputs")
    return True


def transparent_rgb_unchanged(stock, changed):
    return all(stock[i:i + 3] == changed[i:i + 3] for i in range(0, len(stock), 4) if not stock[i + 3])


def read_png(raw):
    offset = 8
    kinds = []
    while offset + 12 <= len(raw):
        size, kind = struct.unpack_from(">I4s", raw, offset)
        finish = offset + 12 + size
        if finish > len(raw):
            raise PatchError("output_changed")
        body = raw[offset + 8:finish - 4]
        if struct.unpack_from(">I", raw, finish - 4)[0] != crc32(kind + body):
            raise PatchError("output_changed")
        if kind == b"snPd" and any(body):
            raise PatchError("output_changed")
        kinds.append(kind)
        offset = finish
    # The writer only emits an optional private zero-fill before IEND.
    if kinds[-2:] == [b"snPd", b"IEND"]:
        del kinds[-2]
    if offset != len(raw) or len(kinds) < 3 or kinds[0] != b"IHDR" or kinds[-1] != b"IEND" or any(k != b"IDAT" for k in kinds[1:-1]):
        raise PatchError("output_changed")
    try:
        width, height, rgba = decode_png_rgba(raw)
    except GameAssetError as error:
        raise PatchError("output_changed") from error
    if (width, height) != (256, 256):
        raise PatchError("output_changed")
    return rgba


def verify_slot(before, after, side):
    if len(before) != len(after):
        raise PatchError("output_changed")
    if before == after:
        return
    if side == 256:
        if before[:33] != after[:33] or before[-12:] != after[-12:]:
            raise PatchError("output_changed")
        stock, changed = read_png(before), read_png(after)
        # A second decode independently verifies the resulting raster.
        with Image.open(BytesIO(after)) as picture:
            if picture.mode != "RGBA" or picture.tobytes() != changed:
                raise PatchError("output_changed")
    else:
        pixel_end = 40 + side**2 * 4
        if before[:40] != after[:40] or before[pixel_end:] != after[pixel_end:]:
            raise PatchError("output_changed")
        stock, changed = before[40:pixel_end], after[40:pixel_end]
    if stock[3::4] != changed[3::4] or not transparent_rgb_unchanged(stock, changed):
        raise PatchError("output_changed")


def encode(original, target, output, original_size, output_size, checkpoint=None, progress=None):
    if (original_size, output_size) != (SIZE, SIZE):
        raise PatchError("invalid_outputs")
    original.seek(0)
    digest = sha256()
    for block in iter(lambda: original.read(CHUNK), b""):
        _check(checkpoint)
        digest.update(block)
    if original.tell() != SIZE or digest.hexdigest() != PIN:
        raise PatchError("source_changed")
    for side, offset, count in SLOTS:
        original.seek(offset)
        target.seek(offset)
        verify_slot(original.read(count), target.read(count), side)
    original.seek(0)
    target.seek(0)
    result = encode_ranges(original, target, output, SIZE, tuple((at, n) for _, at, n in SLOTS), lambda: _check(checkpoint))
    if result["original_sha256"] != PIN:
        raise PatchError("source_changed")
    if progress:
        progress(SIZE)
    return result
