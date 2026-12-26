# SPDX-License-Identifier: MIT
# LsbBitWriter, signed_code, unsigned_code adapted from AgeReVerse
# a632c8ede6a54991fa34ed200a1cf19d206a36bc, rUGP/formats/images/cr6ti_encode.py
# Copyright (c) 2026 Yi Shen and contributors. See REFERENCE-MIT.txt.
"""Exact RGBA edits to standalone Cr6Ti records with verified readback."""

from collections.abc import Mapping
from functools import lru_cache

from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png,
)
from ._cr6ti import decode_standard_cr6ti_record

CONFIG = {"variant": "photon-cr6ti-v1"}


def _require(condition, message):
    if not condition:
        raise GameAssetError("representation", message)


class LsbBitWriter:
    """LSB-first writer for the R6Ti signed and unsigned universal codes."""

    __slots__ = ("_bytes", "_cache", "_used", "bit_count")

    def __init__(self) -> None:
        self._bytes = bytearray()
        self._cache = 0
        self._used = 0
        self.bit_count = 0

    def write_bits(self, value: int, count: int) -> None:
        _require(count >= 0, "negative bit count")
        _require(value >= 0 and value >> count == 0, "bit field does not fit")
        self._cache |= value << self._used
        self._used += count
        self.bit_count += count
        while self._used >= 8:
            self._bytes.append(self._cache & 0xFF)
            self._cache >>= 8
            self._used -= 8

    def bit(self, value: bool | int) -> None:
        self.write_bits(int(bool(value)), 1)

    def signed(self, value: int) -> None:
        code, count = signed_code(value)
        self.write_bits(code, count)

    def unsigned(self, value: int) -> None:
        code, count = unsigned_code(value)
        self.write_bits(code, count)

    def finish(self) -> bytes:
        if self._used:
            self._bytes.append(self._cache & 0xFF)
            self._cache = 0
            self._used = 0
        # Official standard Cr6Ti payloads are word aligned.  The extra byte is
        # zero and therefore also valid bitstream padding.
        if len(self._bytes) & 1:
            self._bytes.append(0)
        return bytes(self._bytes)


@lru_cache(maxsize=255)
def signed_code(value: int) -> tuple[int, int]:
    _require(-127 <= value <= 127, f"signed R6Ti value out of range: {value}")
    if value == 0:
        return 0, 1
    magnitude = abs(value)
    bits: list[int] = [1, int(value < 0)]
    for digit in bin(magnitude)[3:]:
        bits.extend((1, int(digit == "1")))
    if magnitude.bit_length() < 7:
        bits.append(0)
    return sum(bit << index for index, bit in enumerate(bits)), len(bits)


def unsigned_code(value: int) -> tuple[int, int]:
    _require(value >= 0, "unsigned R6Ti value is negative")
    if value == 0:
        return 0, 1
    bits: list[int] = [1]
    tail = bin(value + 1)[3:]
    for index, digit in enumerate(tail):
        bits.extend((int(digit == "1"), int(index != len(tail) - 1)))
    return sum(bit << index for index, bit in enumerate(bits)), len(bits)


def _copy_bits(out, data, start, end):
    # Every unchanged scanline retains its exact native code stream.
    while start < end:
        size = min(32, end - start)
        byte, shift = divmod(start, 8)
        out.write_bits((int.from_bytes(data[byte:byte + 5], 'little') >> shift) & ((1 << size) - 1), size)
        start += size


def _channel(current, delta, kind):
    result = min(255, max(0, current + 2 * delta))
    return result if kind == 2 else result & 254


def _step(current, target, bias, kind):
    # Exact inverse of a doubled signed delta, including saturation.
    guess = (target - current) // 2 - bias
    for raw in (guess, guess + 1, -127, 127):
        if -127 <= raw <= 127 and _channel(current, raw + bias, kind) == target:
            return raw
    raise GameAssetError("representation", "Color is not representable in this Cr6Ti row")


def _literal(out, kind, color, above, previous, dg):
    if color == above:
        out.bit(1)
        return 0
    out.bit(0)
    red, green, blue = previous
    predict = min(255, max(0, green + 2 * dg)) - green
    if kind == 3:
        predict = ((predict + 128) & 255) - 128
    half = int(predict / 2) if kind == 3 else predict // 2
    raw_g = _step(green, color[1], half, kind)
    dg = min(127, max(-128, raw_g + half))
    _require(_channel(green, dg, kind) == color[1], "Green channel cannot be reproduced")
    out.signed(raw_g)
    for current, target in ((blue, color[2]), (red, color[0])):
        if kind == 2:
            out.signed(_step(_channel(current, dg, kind), target, 0, kind))
        else:
            out.signed(_step(current + dg * 2, target, 0, kind))
    return dg


def _row(out, kind, row, above):
    # One literal color frame per row. Transparent runs have no color codes.
    n = len(row) // 4
    first = True
    previous = bytes(3)
    dg = alpha = x = 0
    visible = n - row[3::4].count(0)
    while x < n:
        value = row[x * 4 + 3]
        end = x + 1
        if value in (0, 255):
            while end < n and row[end * 4 + 3] == value:
                end += 1
        if kind == 3:
            _require(value == 255 or value % 8 == 0, "Cr6Ti requires alpha in steps of eight or 255")
            code = 32 if value == 255 else value // 8
            out.signed(code - alpha)
            alpha = code
            if value in (0, 255):
                out.unsigned(end - x - 1)
        else:
            _require(value == 255, "Opaque Cr6Ti has no alpha channel")
        if value:
            if first:
                out.unsigned(visible - 1)
                first = False
            for i in range(4 * x, 4 * end, 4):
                color = row[i:i + 3]
                dg = _literal(out, kind, color, above[i:i + 3], previous, dg)
                previous = color
        x = end


def _rebuild(raw, decoded, pixels, update_next):
    h = decoded.header
    bits = LsbBitWriter()
    prev = bytes(h.draw_width * 4)
    changed_above = False
    data = memoryview(raw)[44:-2]
    for y in range(h.draw_height):
        left = ((y + h.y_offset) * h.width + h.x_offset) * 4
        right = left + h.draw_width * 4
        row = pixels[left:right]
        changed = row != decoded.rgba[left:right]
        if changed or (update_next and changed_above):
            _row(bits, h.kind, row, prev)
        else:
            _copy_bits(bits, data, decoded.row_bits[y], decoded.row_bits[y + 1])
        changed_above = changed
        prev = row
    payload = bits.finish()
    return raw[:32] + len(payload).to_bytes(4, 'little') + raw[36:44] + payload + bytes(2)


def _read(raw):
    if type(raw) is not bytes:
        raise GameAssetError("structure", "Expected one complete Cr6Ti record")
    try:
        return decode_standard_cr6ti_record(raw)
    except ValueError as exc:
        raise GameAssetError("structure", "Invalid or unsupported Cr6Ti record") from exc


class Cr6TiImage:
    codec_id = 'vn_rugp:cr6ti'
    api_version = 1
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the Photon Cr6Ti variant')

    def decode(self, raw, config):
        self.validate_config(config)
        d = _read(raw)
        width, height = d.header.width, d.header.height
        frame = ImageFrame('image', encode_rgba_png(width, height, d.rgba), width, height)
        return ImageDocument(self.codec_id, raw, (frame,))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or document.state is not None or len(document.frames) != 1
                or document.frames[0].frame_id != 'image' or document.frames[0].state is not None
                or not isinstance(replacements, Mapping) or set(replacements) - {'image'}):
            raise GameAssetError('snapshot', 'Expected the original Cr6Ti snapshot and image frame')
        raw = document.raw
        d = _read(raw)
        h = d.header
        if decode_png_rgba(document.frames[0].png) != (h.width, h.height, d.rgba):
            raise GameAssetError('snapshot', 'The Cr6Ti frame differs from its source')
        if not replacements:
            return raw
        width, height, pixels = decode_png_rgba(replacements['image'])
        if (width, height) != (h.width, h.height):
            raise GameAssetError('dimensions', 'Keep the original canvas dimensions')
        if pixels == d.rgba:
            return raw
        # A copied pixel on the following scanline may depend on the edit.
        # Retry with that row rebuilt, never silently quantize an image.
        for update_next in (False, True):
            changed = _rebuild(raw, d, pixels, update_next)
            if _read(changed).rgba == pixels:
                return changed
        raise GameAssetError('representation', 'The requested pixels cannot be stored exactly')
