# SPDX-License-Identifier: GPL-3.0-only
"""Closed structural validation for prepared Until Then HDR texture carriers."""
from hashlib import sha256
from struct import Struct

from scriptneko.sdk import GameAssetError


ARRAY_HEADER = Struct("<4s8I")
LAYER_HEADER = Struct("<IHHII")
MIP_HEADER = Struct("<4s9I2H2I")
MAX_TEXTURE = 64 * 1024**2
HDR_ROOT = "prepared-hdr/"
HDR_MEMBERS = {
    ".godot/imported/Ch2Sc1a_LMGI.exr-0c20bfb5640c25088115f174ae397957.ctexarray": (
        40894708, "ab033dd2f8c0fa6a74ac9cb0337f1491a0ca59bb3ab44f6cb5f9bd52207ec7a6"),
    ".godot/imported/Ch2Sc4_EventNight.exr-f70a27072715e4cce347415674c3bc99.ctexarray": (
        50331812, "8df7f24d7d64b46c2d9b5dd4467b0a4e34c19d0df3d6e29beafafb5c3236db33"),
    ".godot/imported/Ch2Sc6_Night.exr-f0435c5d7a5b6471acfef12c7f36d29a.ctexarray": (
        40894708, "3d6c38ce5e06963e5997848ad804de7b594acf113f9535d9a835dd23c68d7151"),
    ".godot/imported/Ch2Sc8_NicoleNight.exr-78cbd3eb9f9a4bc7117bdff9955fb262.ctexarray": (
        37748964, "5e0a87dd7d14ca4e4e8aecbfa0f3c489015f80dcbf4efe5de25a593195287ded"),
    ".godot/imported/Ch2Sc9a_Event.exr-652d632e0c209b02ddc0201e97c1bedb.ctexarray": (
        50331812, "e198a0c1721379931c6e8d253d8e90add26f4f8f5c6cfad04d4e984904fec8c8"),
    ".godot/imported/satara_night_2k.hdr-048d9ddd5a9678438f6e0c084d32bc90.ctex": (
        11184864, "b22d9f4b2c304f46b9166e758e339a1fb52b2057421590dcb14727ecae34c798"),
    ".godot/imported/twilight.exr-aeb19c19dd1a8eb3b521b8d6050251be.ctexarray": (
        44040340, "04c305495780c51b1d776e0520da88c059af4a380ed7e74e96dce9b69aa91cc7"),
}


def invalid():
    return GameAssetError("invalid", "The prepared HDR texture does not preserve the installed native layout")


def array_parts(raw):
    magic, version, count, *flags = ARRAY_HEADER.unpack_from(raw)
    if magic != b"GSTL" or version != 1 or not 1 <= count <= 16 or any(flags):
        raise invalid()
    cursor = ARRAY_HEADER.size
    canvas = None
    for _ in range(count):
        storage, width, height, mips, descriptor = LAYER_HEADER.unpack_from(raw, cursor)
        if ((storage, mips, descriptor) != (0, 0, 14)
                or not (1 <= width <= 1024 and 1 <= height <= 1024)
                or canvas not in (None, (width, height))):
            raise invalid()
        canvas = (width, height)
        start = cursor + LAYER_HEADER.size
        end = start + width * height * 6
        if end > len(raw):
            raise invalid()
        yield cursor, start, end
        cursor = end
    if cursor != len(raw):
        raise invalid()


def mip_parts(raw):
    (magic, version, width, height, flags, limit, x, y, z, storage, native_w, native_h,
     after, descriptor) = MIP_HEADER.unpack_from(raw)
    if (magic != b"GST2" or (version, storage, descriptor) != (1, 0, 16)
            or (width, height) != (2048, 1024) or (width, height) != (native_w, native_h)
            or flags != 209715200 or limit != 0xffffffff or (x or y or z) or after != 11):
        raise invalid()
    cursor = MIP_HEADER.size
    for i in range(after + 1):
        end = cursor + width * height * 4
        if end > len(raw):
            raise invalid()
        yield 0 if i == 0 else cursor, cursor, end
        cursor = end
        width, height = max(1, width // 2), max(1, height // 2)
    if cursor != len(raw):
        raise invalid()


def validate_hdr(stock, supplied, expected_length, expected_digest, check):
    if (not 0 < expected_length <= MAX_TEXTURE or len(stock) != len(supplied)
            or len(stock) != expected_length or sha256(stock).hexdigest() != expected_digest):
        raise invalid()
    original, target = memoryview(stock), memoryview(supplied)
    is_array = original[:4] == b"GSTL"
    parts = array_parts if is_array else mip_parts
    if is_array:
        if original[:ARRAY_HEADER.size] != target[:ARRAY_HEADER.size]:
            raise invalid()
        try:
            import numpy as np
        except ImportError as exc:
            raise GameAssetError("dependency", "Prepared Until Then RGBH textures require NumPy") from exc
    for header, start, end in parts(original):
        check()
        if original[header:start] != target[header:start]:
            raise invalid()
        if is_array:
            words = np.frombuffer(target[start:end], dtype="<u2")
            if ((words & 0x7c00) == 0x7c00).any():
                raise invalid()
