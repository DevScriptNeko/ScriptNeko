"""Amaterasu GRP members after container unpacking. No archive or game access.

Wire facts from morkt/Muv-Luv-Ru a729df637ed0d69493634c093fd1d6a620cfda22,
xami/{ami-extract.tcc,xami-util.hpp,xami-util.cc,png-convert.cc} (MIT).
"""

from collections.abc import Mapping
import struct
from zlib import crc32

from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png, parse_png_chunks,
)


VARIANT = "amaterasu-grp-bgra32-v1"
_HEADER = struct.Struct("<4shhhh")
_FRAME = "image"


def _layout(raw):
    if type(raw) is not bytes or len(raw) < _HEADER.size:
        raise GameAssetError("structure", "Expected an unpacked GRP image")
    signature, x, y, width, height = _HEADER.unpack_from(raw)
    if signature != b"GRP\0":
        raise GameAssetError("signature", "Expected an unpacked GRP image")
    # Keep one full RGBA view inside the host's 32 MiB PNG budget.
    if not (1 <= width <= 8192 and 1 <= height <= 8192 and width * height <= 8_300_000):
        raise GameAssetError("limit", "GRP dimensions exceed the single-frame limit")
    if len(raw) != _HEADER.size + width * height * 4:
        raise GameAssetError("structure", "GRP needs exactly one tightly packed BGRA32 plane")
    return x, y, width, height


def _convert(pixels, width):
    """Bottom-up BGRA to top-down RGBA. The inverse is the same operation."""
    stride = width * 4
    result = bytearray(len(pixels))
    for start in range(0, len(pixels), stride):
        end = len(pixels) - start
        result[end - stride:end] = pixels[start:start + stride]
    result[0::4], result[2::4] = result[2::4], result[0::4]
    return bytes(result)


def _frame(raw, x, y, width, height):
    png = encode_rgba_png(width, height, _convert(memoryview(raw)[_HEADER.size:], width))
    if x or y:
        # PNG stores signed, big-endian offsets. The final zero denotes pixels.
        chunk = b"oFFs" + struct.pack(">iiB", x, y, 0)
        png = png[:33] + struct.pack(">I", 9) + chunk + struct.pack(">I", crc32(chunk)) + png[33:]
    return ImageFrame(_FRAME, png, width, height)


class GrpImage:
    api_version = 1
    codec_id = "vn_rugp:grp"
    version = "1.0.0"
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            raise GameAssetError("config", "Select the unpacked Amaterasu GRP BGRA32 variant")

    def decode(self, raw, config):
        self.validate_config(config)
        return ImageDocument(self.codec_id, raw, (_frame(raw, *_layout(raw)),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError("contract", "Expected an immutable GRP snapshot and frame mapping")
        raw = document.raw
        edits = dict(replacements)
        if edits.keys() - {_FRAME}:
            raise GameAssetError("unknown_frame", "Unknown GRP frame")
        if (document != self.decode(raw, {"variant": VARIANT})
                or document.state is not None or document.frames[0].state is not None):
            raise GameAssetError("snapshot", "GRP snapshot changed")
        if not edits:
            return raw
        png = edits[_FRAME]
        x, y, width, height = _layout(raw)
        w, h, _, chunks, tail = parse_png_chunks(png)
        if (width, height) != (w, h) or tail or chunks[0][1][8] == 16:
            raise GameAssetError("image", "Use a matching GRP replacement PNG with at most 8 bits per channel")
        offsets = [data for kind, data, _ in chunks if kind == b"oFFs"]
        if offsets and offsets != [struct.pack(">iiB", x, y, 0)]:
            raise GameAssetError("offset", "GRP replacement must retain the original pixel position")
        # Editors may omit the ancillary oFFs chunk. The original, immutable
        # GRP header remains authoritative in either case.
        _, _, rgba = decode_png_rgba(png)
        return raw[:_HEADER.size] + _convert(rgba, width)
