# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yi Shen and contributors
# Adapted from RepressedAlliance/AgeReVerse a632c8ede6a54991fa34ed200a1cf19d206a36bc,
# rUGP/formats/images/{crip008_decode,crip008_kind2_encode}.py. See REFERENCE-MIT.txt.
"""One bounded, full-canvas CRip008 profile. No file or container access."""

from collections.abc import Mapping
import struct

from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png, parse_png_chunks,
)

VARIANT = "crip008-kind2-v81-flags7-v1"


class _Bits:
    def __init__(self, data):
        self.data = data
        self.index = 0

    def bit(self):
        index = self.index
        if index >= len(self.data) * 8:
            raise GameAssetError("bounds", "Truncated CRip008 payload")
        self.index += 1
        return (self.data[index >> 3] >> (7 - (index & 7))) & 1

    def number(self):
        value = 1
        while self.bit():
            if value >= 4096:
                raise GameAssetError("bounds", "Oversized CRip008 integer")
            value = (value << 1) | self.bit()
        return value

    def signed(self):
        if not self.bit():
            return 0
        return -self.number() if self.bit() else self.number()


def _relative(value, current, maximum):
    return max(-current, min(value, maximum - current))


def _pixels(raw):
    if type(raw) is not bytes or not 41 < len(raw) <= 16 * 1024**2 or not raw.startswith(b"\0\4E"):
        raise GameAssetError("structure", "Expected one complete CRip008 image")
    w, h, x, y, dw, dh, kind, depth, version, flags, b, g, r = struct.unpack_from("<HHhhHHBBHBBBB", raw, 6)
    if not (1 <= w <= 4096 and 1 <= h <= 4096 and w * h <= 2_100_000):
        raise GameAssetError("limit", "CRip008 canvas exceeds this variant's budget")
    if ((x, y, dw, dh) != (0, 0, w, h) or (kind, depth, version, flags) != (2, 6, 0x81, 7)
            or not (b == g == r and b in (6, 7, 8)) or struct.unpack_from("<I", raw, 29)[0] != len(raw) - 41):
        raise GameAssetError("variant", "Unsupported CRip008 geometry, precision or framing")
    bits = _Bits(memoryview(raw)[41:])
    base = (255 >> b) * 0x10101
    maximum = (1 << b) - 1
    drop = 8 - b
    pixels = bytearray(w * h * 4)
    for row in range(h):
        pos = row * w * 4
        end = pos + w * 4
        delta = 0
        while pos < end:
            count = bits.number()
            if pos + count * 4 > end:
                raise GameAssetError("bounds", "CRip008 literal run exceeds row")
            green = 0
            for _ in range(count):
                if bits.bit():
                    above = pos - w * 4
                    prior = int.from_bytes(pixels[above:above + 3], "big") if row else 0
                    delta = prior - base if prior else 0
                    green = 0
                else:
                    green = _relative(green, ((delta >> 8) & 255) >> drop, maximum) + bits.signed()
                    blue = _relative(green, (delta & 255) >> drop, maximum) + bits.signed()
                    red = _relative(green, ((delta >> 16) & 255) >> drop, maximum) + bits.signed()
                    delta = (delta + ((blue + (green << 8) + (red << 16)) << drop)) & 0xFFFFFFFF
                rgb = (delta + base) & 0xFFFFFF if delta else 0
                pixel = rgb.to_bytes(3, "big") + b"\xff"
                pixels[pos:pos + 4] = pixel
                pos += 4
            if pos < end:
                repeat = bits.number()
                if pos + repeat * 4 > end:
                    raise GameAssetError("bounds", "CRip008 repeat exceeds row")
                pixels[pos:pos + repeat * 4] = pixel * repeat
                pos += repeat * 4
    tail = len(bits.data) * 8 - bits.index
    if tail > 7 or any(bits.bit() for _ in range(tail)):
        raise GameAssetError("structure", "Unexpected CRip008 trailing data or padding")
    return w, h, bytes(pixels)


def _unsigned(value):
    return "".join("1" + digit for digit in bin(value)[3:]) + "0"


_CODES = {v: ("0" if not v else ("11" if v < 0 else "10") + _unsigned(abs(v)))
          for v in range(-255, 256)}


def _literal_payload(width, rgba):
    # One literal run per row. Full RGB8 avoids quantizing a replacement.
    prefix = _unsigned(width)
    data = bytearray()
    carry = ""
    for start in range(0, len(rgba), width * 4):
        row = [carry, prefix]
        red = green = blue = previous = 0
        for offset in range(start, start + width * 4, 4):
            r, g, b, a = rgba[offset:offset + 4]
            if a != 255:
                raise GameAssetError("alpha", "Kind 2 requires opaque pixels")
            step = g - green
            row.extend(("0", _CODES[step - _relative(previous, green, 255)],
                        _CODES[b - blue - _relative(step, blue, 255)],
                        _CODES[r - red - _relative(step, red, 255)]))
            red, green, blue, previous = r, g, b, step
        bits = "".join(row)
        stop = len(bits) // 8 * 8
        if stop:
            data.extend(int(bits[:stop], 2).to_bytes(stop // 8, "big"))
        carry = bits[stop:]
    if carry:
        data.append(int(carry.ljust(8, "0"), 2))
    return bytes(data)


class Crip008Image:
    api_version = 1
    codec_id = "vn_rugp:crip008"
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            raise GameAssetError("config", "Select the CRip008 kind 2 v81 flags 7 variant")

    def decode(self, raw, config):
        self.validate_config(config)
        w, h, pixels = _pixels(raw)
        frame = ImageFrame("image", encode_rgba_png(w, h, pixels), w, h)
        return ImageDocument(self.codec_id, raw, (frame,))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError("contract", "Expected a CRip008 snapshot and frame mapping")
        raw = document.raw
        edits = dict(replacements)
        if edits.keys() - {"image"}:
            raise GameAssetError("unknown_frame", "Unknown CRip008 frame")
        if (document != self.decode(raw, {"variant": VARIANT}) or document.state is not None
                or document.frames[0].state is not None):
            raise GameAssetError("snapshot", "CRip008 snapshot changed")
        if not edits or edits["image"] == document.frames[0].png:
            return raw
        frame = document.frames[0]
        w, h, _, chunks, tail = parse_png_chunks(edits["image"])
        if (w, h) != (frame.width, frame.height) or tail or chunks[0][1][8] == 16:
            raise GameAssetError("image", "Expected a matching 8-bit replacement PNG")
        _, _, pixels = decode_png_rgba(edits["image"])
        if pixels == decode_png_rgba(frame.png)[2]:
            return raw
        payload = _literal_payload(w, pixels)
        header = bytearray(raw[:41])
        header[23:26] = bytes((8, 8, 8))
        struct.pack_into("<I", header, 29, len(payload))
        result = bytes(header) + payload
        if _pixels(result) != (w, h, pixels):
            raise GameAssetError("verify", "CRip008 edited pixel readback failed")
        return result
