# SPDX-License-Identifier: GPL-3.0-only
"""Bounded bridge to pinned, separately ZLIB-licensed Unity Crunch.

No game resources, runtime or encryption are involved. Native block and RGBA
rows retain their supplied order; per-game image views handle orientation.
"""

import ctypes
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import sys

from scriptneko.sdk import GameAssetError

MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 32 * 1024**2


def fail(message):
    raise GameAssetError("crunch", message)


@dataclass(frozen=True)
class CrunchInfo:
    width: int
    height: int
    levels: int
    native_format: int
    userdata0: int = 0
    userdata1: int = 0

    def geometry(self):
        values = (
            self.width,
            self.height,
            self.levels,
            self.native_format,
            self.userdata0,
            self.userdata1,
        )
        if (
            any(type(v) is not int for v in values)
            or not 1 <= self.width <= 8192
            or not 1 <= self.height <= 8192
            or not 1 <= self.levels <= max(self.width, self.height).bit_length()
            or self.native_format not in (28, 29)
            or not 0 <= self.userdata0 < 2**32
            or not 0 <= self.userdata1 < 2**32
        ):
            fail("Invalid bounded Crunch texture geometry")
        dims = tuple(
            (max(1, self.width >> i), max(1, self.height >> i))
            for i in range(self.levels)
        )
        if sum(w * h for w, h in dims) > MAX_PIXELS:
            fail("Crunch mip chain exceeds its pixel budget")
        return dims


@lru_cache(maxsize=1)
def library():
    if sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8:
        fail("The qualified native Crunch helper is not available for this platform")
    path = Path(__file__).resolve().parent / "native" / "scriptneko_crunch.dll"
    try:
        dll = ctypes.CDLL(str(path), winmode=0x1000 | 0x100)
    except OSError as e:
        raise GameAssetError(
            "crunch", "The qualified native Crunch helper could not be loaded"
        ) from e
    ptr, u32 = ctypes.c_void_p, ctypes.c_uint32
    dll.sn_crunch_info.argtypes = (ptr, u32, ctypes.POINTER(u32))
    dll.sn_crunch_info.restype = ctypes.c_int
    dll.sn_crunch_unpack.argtypes = (ptr, u32, u32, ptr, u32)
    dll.sn_crunch_unpack.restype = ctypes.c_int
    dll.sn_crunch_encode.argtypes = (
        ptr,
        u32,
        u32,
        u32,
        u32,
        u32,
        u32,
        u32,
        ctypes.POINTER(u32),
    )
    dll.sn_crunch_encode.restype = ptr
    dll.sn_crunch_pack.argtypes = dll.sn_crunch_encode.argtypes
    dll.sn_crunch_pack.restype = ptr
    dll.sn_crunch_free.argtypes = (ptr,)
    dll.sn_crunch_free.restype = None
    if hasattr(dll,'sn_crunch_features'):
        dll.sn_crunch_features.argtypes=()
        dll.sn_crunch_features.restype=u32
    return dll


def inspect(raw):
    if type(raw) is not bytes or not 64 <= len(raw) <= MAX_BYTES:
        fail("Expected a bounded immutable Crunch payload")
    values = (ctypes.c_uint32 * 6)()
    if not library().sn_crunch_info(raw, len(raw), values):
        fail("Crunch header, checksum, format or extent is invalid")
    if values[3] not in (0, 2):
        fail("Only ordinary DXT1/DXT5 Crunch is qualified")
    info = CrunchInfo(
        values[0],
        values[1],
        values[2],
        28 if values[3] == 0 else 29,
        values[4],
        values[5],
    )
    info.geometry()
    return info


def unpack(raw):
    info = inspect(raw)
    out = []
    for level, (w, h) in enumerate(info.geometry()):
        size = ((w + 3) // 4) * ((h + 3) // 4) * (8 if info.native_format == 28 else 16)
        buffer = ctypes.create_string_buffer(size)
        if not library().sn_crunch_unpack(raw, len(raw), level, buffer, size):
            fail("Crunch mip chain could not be transcoded")
        out.append(buffer.raw)
    return info, tuple(out)


def encode(info, rgba_levels):
    """Recompress full mip levels; CRN is lossy, even at maximum quality.

    Callers must not present this as a pixel-exact edit or silently use it in
    a host contract that requires unchanged unselected pixels/views.
    """
    dll=library()
    if hasattr(dll,'sn_crunch_features') and not dll.sn_crunch_features()&2:
        fail('This exact Crunch helper intentionally excludes lossy RGBA compression')
    if type(info) is not CrunchInfo or type(rgba_levels) is not tuple:
        fail("Expected qualified Crunch geometry and native RGBA mip rows")
    dims = info.geometry()
    if len(dims) != len(rgba_levels) or any(
        type(raw) is not bytes or len(raw) != w * h * 4
        for (w, h), raw in zip(dims, rgba_levels)
    ):
        fail("Crunch input must preserve every native mip extent")
    rgba = b"".join(rgba_levels)
    storage = ctypes.create_string_buffer(rgba)
    size = ctypes.c_uint32()
    pointer = library().sn_crunch_encode(
        storage,
        len(rgba),
        info.width,
        info.height,
        info.levels,
        0 if info.native_format == 28 else 2,
        info.userdata0,
        info.userdata1,
        ctypes.byref(size),
    )
    if not pointer:
        fail("Crunch encoder rejected the bounded texture")
    try:
        if not 64 <= size.value <= MAX_BYTES:
            fail("Crunch encoder output exceeds its byte budget")
        result = ctypes.string_at(pointer, size.value)
    finally:
        library().sn_crunch_free(pointer)
    if inspect(result) != info:
        fail("Crunch encoder changed native texture geometry or identity")
    return result


def pack_blocks(info, levels):
    """Losslessly entropy-pack native BC1/BC3 blocks into the same CRN format."""
    if type(info) is not CrunchInfo or type(levels) is not tuple:
        fail("Expected original Crunch geometry and immutable native block levels")
    dims = info.geometry()
    stride = 8 if info.native_format == 28 else 16
    if len(dims) != len(levels) or any(
        type(raw) is not bytes or len(raw) != ((w + 3) // 4) * ((h + 3) // 4) * stride
        for (w, h), raw in zip(dims, levels)
    ):
        fail("Exact Crunch blocks must retain every native mip extent")
    payload = b"".join(levels)
    storage = ctypes.create_string_buffer(payload)
    size = ctypes.c_uint32()
    pointer = library().sn_crunch_pack(
        storage,
        len(payload),
        info.width,
        info.height,
        info.levels,
        0 if info.native_format == 28 else 2,
        info.userdata0,
        info.userdata1,
        ctypes.byref(size),
    )
    if not pointer:
        fail("Exact Crunch codebooks exceed their bounded format or packing failed")
    try:
        if not 64 <= size.value <= MAX_BYTES:
            fail("Exact Crunch output exceeds its byte budget")
        result = ctypes.string_at(pointer, size.value)
    finally:
        library().sn_crunch_free(pointer)
    fresh, blocks = unpack(result)
    if fresh != info or blocks != levels:
        fail("Crunch entropy packing changed native blocks or mip identity")
    return result
