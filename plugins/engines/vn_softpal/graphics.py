# SPDX-License-Identifier: GPL-3.0-only
"""Exact native Softpal GE and dependent PGD3 crop image transformations."""
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate
import struct

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

CODEC = 'vn_softpal:ge-pgd'
VARIANT = 'softpal-ge03-pgd3-crop-v1'
GE = b'GE \0'
PGD = b'PGD3'
BUNDLE = struct.Struct('<8sII')
BUNDLE_MARKER = b'SNPGD3\0\x01'
LIMIT = 64 * 1024**2
PIXELS = 4_000_000


def fail(code, message):
    raise GameAssetError(code, message)


def geometry(width, height):
    if not 0 < width <= 4096 or not 0 < height <= 4096 or width * height > PIXELS:
        fail('limit', 'Softpal image exceeds its native dimensions')


def inflate(raw, offset, expected):
    if not 0 < expected <= LIMIT or len(raw) < offset + 8:
        fail('limit', 'Softpal compressed plane exceeds its byte bounds')
    size, packed = struct.unpack_from('<II', raw, offset)
    cursor = offset + 8
    end = cursor + packed
    if size != expected or end != len(raw):
        fail('structure', 'Softpal compressed plane does not close at its declared bounds')
    out = bytearray()
    while len(out) < size:
        if cursor >= end:
            fail('truncated', 'Softpal plane is missing a token group')
        flags = raw[cursor]
        cursor += 1
        for bit in range(8):
            if len(out) == size:
                break
            if cursor >= end:
                fail('truncated', 'Softpal plane is missing a token')
            if flags & (1 << bit):
                if cursor + 2 > end:
                    fail('truncated', 'Softpal plane is missing a repeat offset')
                tag, = struct.unpack_from('<H', raw, cursor)
                cursor += 2
                distance, amount = tag >> 4, tag & 7
                if not tag & 8:
                    if cursor == end:
                        fail('truncated', 'Softpal plane is missing a long repeat length')
                    amount = (amount << 8) | raw[cursor]
                    cursor += 1
                amount += 4
                if not 1 <= distance <= len(out) or len(out) + amount > size:
                    fail('structure', 'Softpal plane repeat exceeds the available pixels')
                pattern = out[-distance:]
                out.extend((pattern * ((amount + distance - 1) // distance))[:amount])
            else:
                amount = raw[cursor]
                cursor += 1
                if not amount or cursor + amount > end or len(out) + amount > size:
                    fail('structure', 'Softpal plane literal exceeds its declared extent')
                out.extend(raw[cursor:cursor + amount])
                cursor += amount
    if cursor != end:
        fail('structure', 'Softpal compressed plane contains unexpected extra tokens')
    return bytes(out)


def deflate(raw):
    # The native token format explicitly allows literal groups. A bounded
    # writer can emit those without a dependency on a proprietary encoder.
    out = bytearray()
    for group in range(0, len(raw), 8 * 255):
        out.append(0)
        limit = min(group + 8 * 255, len(raw))
        for start in range(group, limit, 255):
            fragment = raw[start:min(start + 255, limit)]
            out.append(len(fragment))
            out.extend(fragment)
    return struct.pack('<II', len(raw), len(out)) + out


def difference(before, after):
    return (before - after) & 255


def filter_read(filtered, width, height, channels):
    span = width * channels
    if len(filtered) != height * (1 + span) or filtered[0] != 1:
        fail('structure', 'Softpal predictive rows do not match their geometry')
    out = bytearray(span * height)
    for y, flag in enumerate(filtered[:height]):
        start = y * span
        row = filtered[height + start:height + start + span]
        if flag == 1:
            for i in range(channels):
                out[start + i:start + span:channels] = bytes(accumulate(row[i::channels], difference))
        elif flag == 2:
            out[start:start + span] = bytes(map(difference, out[start - span:start], row))
        elif flag == 4:
            out[start:start + channels] = row[:channels]
            for i in range(channels, span):
                above = out[start - span + i]
                left = out[start + i - channels]
                out[start + i] = ((above + left) // 2 - row[i]) & 255
        else:
            fail('structure', 'Unsupported Softpal predictive row mode')
    return bytes(out)


def filter_write(pixels, width, height, channels):
    span = width * channels
    data = bytearray(b'\1' * height)
    for start in range(0, len(pixels), span):
        data.extend(pixels[start:start + channels])
        data.extend(map(difference, pixels[start:start + span - channels], pixels[start + channels:start + span]))
    return bytes(data)


@dataclass(frozen=True)
class Plane:
    width: int
    height: int
    channels: int
    pixels: bytes
    inner: bytes = b''


def ge_plane(raw):
    if type(raw) is not bytes or not 40 <= len(raw) <= LIMIT or raw[:4] != GE:
        fail('signature', 'Expected bounded native Softpal GE bytes')
    width, height = struct.unpack_from('<II', raw, 12)
    geometry(width, height)
    method, = struct.unpack_from('<H', raw, 28)
    first, second = struct.unpack_from('<II', raw, 32)
    if method == 0 and first == 32 and second == width * height * 4 and len(raw) == 40 + second:
        return Plane(width, height, 4, raw[40:])
    if method != 3 or first not in (8 + height * (1 + width * 3), 8 + height * (1 + width * 4)):
        fail('variant', 'Softpal GE requires its qualified raw BGRA or closed mode-3 plane')
    body = inflate(raw, 32, first)
    bits, inner_width, inner_height = struct.unpack_from('<HHH', body, 2)
    if bits not in (24, 32) or (inner_width, inner_height) != (width, height):
        fail('structure', 'Softpal GE inner and outer dimensions differ')
    channels = bits // 8
    return Plane(width, height, channels, filter_read(body[8:], width, height, channels), body[:8])


@lru_cache(maxsize=4)
def shared_ge_plane(raw):
    return ge_plane(raw)


def pack_pgd(overlay, base):
    if min(len(overlay), len(base)) < 40 or BUNDLE.size + len(overlay) + len(base) > LIMIT:
        fail('limit', 'Softpal dependent image exceeds its byte bound')
    return BUNDLE.pack(BUNDLE_MARKER, len(overlay), len(base)) + overlay + base


def unpack_pgd(raw):
    if type(raw) is not bytes or not BUNDLE.size <= len(raw) <= LIMIT:
        fail('limit', 'Softpal dependent image exceeds its byte bound')
    magic, overlay, base = BUNDLE.unpack_from(raw)
    cut = BUNDLE.size + overlay
    if magic != BUNDLE_MARKER or min(overlay, base) < 40 or cut + base != len(raw):
        fail('structure', 'Softpal PGD3 dependency envelope is invalid')
    return raw[BUNDLE.size:cut], raw[cut:]


def xor(first, second):
    return bytes(a ^ b for a, b in zip(first, second, strict=True))


def crop(overlay, base):
    if len(overlay) < 56 or overlay[:4] != PGD:
        fail('signature', 'Expected native Softpal PGD3 bytes')
    x, y, width, height, bits = struct.unpack_from('<5H', overlay, 4)
    geometry(width, height)
    if bits != 32 or base.channels != 4 or x + width > base.width or y + height > base.height:
        fail('dependency', 'Softpal PGD3 crop and native GE baseline do not agree')
    pitch = base.width * 4
    row = width * 4
    start = y * pitch + x * 4
    return width, height, b''.join(base.pixels[i:i + row] for i in range(start, start + height * pitch, pitch))


def pgd_plane(overlay, base):
    width, height, baseline = crop(overlay, base)
    delta = inflate(overlay, 48, height * (1 + width * 4))
    pixels = xor(baseline, filter_read(delta, width, height, 4))
    return Plane(width, height, 4, pixels)


def build_overlay(overlay, base, target):
    width, height, baseline = crop(overlay, base)
    if (width, height, 4) != (target.width, target.height, target.channels):
        fail('dependency', 'Softpal PGD3 target geometry differs from the native crop')
    return overlay[:48] + deflate(filter_write(xor(baseline, target.pixels), width, height, 4))


def image_plane(raw):
    if raw.startswith(BUNDLE_MARKER):
        overlay, base = unpack_pgd(raw)
        return pgd_plane(overlay, shared_ge_plane(base))
    return ge_plane(raw)


def native_order(rgba, width, height, channels):
    with Image.frombytes('RGBA', (width, height), rgba) as image:
        if channels == 4:
            return image.tobytes('raw', 'BGRA')
        if image.getchannel('A').getextrema() != (255, 255):
            fail('representation', 'This native Softpal image has no alpha channel')
        with image.convert('RGB') as rgb:
            return rgb.tobytes('raw', 'BGR')


class SoftpalGraphics:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit GE and PGD3 crop variant')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes:
            fail('contract', 'Softpal native image bytes must be immutable')
        plane = image_plane(raw)
        mode, order = ('RGBA', 'BGRA') if plane.channels == 4 else ('RGB', 'BGR')
        with Image.frombytes(mode, (plane.width, plane.height), plane.pixels, 'raw', order) as image:
            with image.convert('RGBA') as rgba:
                png = encode_rgba_png(plane.width, plane.height, rgba.tobytes())
        return ImageDocument(self.codec_id, raw, (ImageFrame('image', png, plane.width, plane.height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            fail('contract', 'Expected a native Softpal image and a frame mapping')
        if not replacements:
            return document.raw
        if set(replacements) != {'image'}:
            fail('unknown_frame', 'Softpal native image has exactly one editable frame')
        baseline = image_plane(document.raw)
        width, height, pixels = decode_png_rgba(replacements['image'])
        if (width, height) != (baseline.width, baseline.height):
            fail('dimensions', 'Softpal native image dimensions are fixed')
        new_pixels = native_order(pixels, width, height, baseline.channels)
        if new_pixels == baseline.pixels:
            return document.raw
        if document.raw.startswith(BUNDLE_MARKER):
            overlay, base = unpack_pgd(document.raw)
            return pack_pgd(build_overlay(overlay, shared_ge_plane(base), Plane(width, height, 4, new_pixels)), base)
        if not baseline.inner:
            return document.raw[:40] + new_pixels
        return document.raw[:32] + deflate(baseline.inner + filter_write(new_pixels, width, height, baseline.channels))
