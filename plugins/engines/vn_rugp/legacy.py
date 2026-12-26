# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Yi Shen and contributors
# Format and exact alignment method adapted from RepressedAlliance/AgeReVerse
# a632c8ede6a54991fa34ed200a1cf19d206a36bc, rUGP/formats/images/crip007_{decode,encode}.py.
# See REFERENCE-MIT.txt. Independent narrow, bounded grayscale implementation.
"""One plain, full-canvas CRip007 record. No archive access or placement.

Only the observed equal-channel profile without colour residuals is accepted.
No quantization tables are used. Native Bgr32 opacity means PNG alpha 255.
"""

from collections.abc import Mapping
from struct import pack_into, unpack_from

from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png, parse_png_chunks,
)


VARIANT = "crip007-gray-v1"


def _header(raw):
    if type(raw) is not bytes or not 40 < len(raw) <= 16 * 1024**2:
        raise GameAssetError("structure", "Invalid legacy image extent")
    width, height, x, y, w, h = unpack_from("<6H", raw, 6)
    if (raw[:6] != b"\0\4E\0\0\0" or raw[18:26] != bytes((2, 6, 129, 0, 3, 0, 0, 1))
            or raw[26:29] not in (b"\6\6\6", b"\x08\x08\x08")
            or raw[29:32] != b"\4\0\0" or raw[36:40] != bytes(4)
            or (x, y, w, h) != (0, 0, width, height)
            or unpack_from("<I", raw, 32)[0] + 40 != len(raw)):
        raise GameAssetError("structure", "Unsupported legacy image profile or payload length")
    if not (1 <= w <= 4096 and 1 <= h <= 4096 and w * h <= 2_000_000):
        raise GameAssetError("limit", "Legacy image canvas exceeds limits")
    return width, height, raw[26]


class _Bits:
    def __init__(self, data):
        self.data = data
        self.pos = 320

    def bit(self):
        if self.pos >= len(self.data) * 8:
            raise GameAssetError("structure", "Truncated legacy image bitstream")
        offset, bit = divmod(self.pos, 8)
        self.pos += 1
        return (self.data[offset] >> (7 - bit)) & 1

    def number(self, bound):
        value = 1
        while self.bit():
            value = 2 * value + self.bit()
            if value > bound:
                raise GameAssetError("structure", "Invalid legacy image run or delta")
        return value


def _decode(raw):
    width, height, depth = _header(raw)
    maximum = (1 << depth) - 1
    gray = bytearray(width * height)
    bits = _Bits(raw)
    for row in range(height):
        pos = row * width
        end = pos + width
        value = 0
        while pos < end:
            for _ in range(bits.number(end - pos)):
                if bits.bit():
                    value = gray[pos - width] if row else 0
                else:
                    if bits.bit():
                        sign = -1 if bits.bit() else 1
                        value += sign * bits.number(maximum)
                    if bits.bit() or bits.bit() or not 0 <= value <= maximum:
                        raise GameAssetError("profile", "Expected grayscale without color residuals")
                gray[pos] = value
                pos += 1
            if pos < end:
                count = bits.number(end - pos)
                gray[pos:pos + count] = bytes([value]) * count
                pos += count
    if bits.pos != len(raw) * 8:
        raise GameAssetError("structure", "Unexpected trailing legacy image bits")
    if depth == 6:
        gray = gray.translate(bytes([0] + [(n << 2) + 3 for n in range(1, 64)] + [0] * 192))
    rgba = bytearray(b"\xff" * (4 * len(gray)))
    rgba[0::4] = rgba[1::4] = rgba[2::4] = gray
    return width, height, bytes(rgba)


def _number(value):
    return "".join("1" + bit for bit in bin(value)[3:]) + "0"


def _encode(raw, width, height, rgba):
    gray = rgba[::4]
    if gray != rgba[1::4] or gray != rgba[2::4] or rgba[3::4] != b"\xff" * len(gray):
        raise GameAssetError("profile", "Legacy images require opaque grayscale pixels")
    # One literal run per row. Encode a byte-aligned stream by substituting
    # up to seven equivalent zero deltas for vertical copies (+3 bits each).
    bits = bytearray()
    options = []
    prefix = _number(width).encode("ascii")
    delta = {n: ("01" + str(int(n < 0)) + _number(abs(n)) + "00").encode("ascii")
             for n in range(-255, 256) if n}
    delta[0] = b"0000"
    for pos, value in enumerate(gray):
        if pos % width == 0:
            bits.extend(prefix)
            previous = 0
        if pos >= width and value == gray[pos - width]:
            if previous == value and len(options) < 7:
                options.append(len(bits))
            bits.append(49)
        else:
            bits.extend(delta[value - previous])
        previous = value
    required = (-3 * len(bits)) % 8
    if len(options) < required:
        raise GameAssetError("alignment", "Cannot align these legacy pixels without changing their values")
    for pos in reversed(options[:required]):
        bits[pos:pos + 1] = b"0000"
    body = int(bits, 2).to_bytes(len(bits) // 8, "big")
    header = bytearray(raw[:40])
    header[26:29] = b"\x08\x08\x08"
    pack_into("<I", header, 32, len(body))
    result = bytes(header) + body
    if _decode(result) != (width, height, rgba):
        raise GameAssetError("roundtrip", "Legacy image changed on fresh readback")
    return result


class LegacyImage:
    api_version = 1
    codec_id = "vn_rugp:legacy"
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            raise GameAssetError("config", "Select the legacy CRip007 grayscale variant")

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, rgba = _decode(raw)
        frame = ImageFrame("image", encode_rgba_png(width, height, rgba), width, height)
        return ImageDocument(self.codec_id, raw, (frame,))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError("contract", "Expected a legacy image and frame mapping")
        raw = document.raw
        fresh = self.decode(raw, config)
        if document != fresh or document.state is not None or document.frames[0].state is not None:
            raise GameAssetError("snapshot", "Legacy image snapshot changed")
        edits = dict(replacements)
        if edits.keys() - {"image"}:
            raise GameAssetError("unknown_frame", "Unknown legacy frame")
        if not edits:
            return raw
        png = edits["image"]
        width, height, _, chunks, tail = parse_png_chunks(png)
        frame = fresh.frames[0]
        if (width, height) != (frame.width, frame.height) or tail or chunks[0][1][8] == 16:
            raise GameAssetError("image", "Use a matching legacy PNG at most 8 bits per channel")
        _, _, rgba = decode_png_rgba(png)
        if rgba == decode_png_rgba(frame.png)[2]:
            return raw
        return _encode(raw, width, height, rgba)
