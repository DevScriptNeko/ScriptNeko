# SPDX-License-Identifier: GPL-3.0-only
"""Deterministic native XTX ARGB8888 and BC3 Xenos surfaces."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
import struct

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame, decode_bc3_rgba,
                            decode_png_rgba, encode_bc3_palette_indices, encode_rgba_png)

from . import crilayla


VARIANT = 'iwaihime-xenos-argb-bc3-v1'
IMAGE = 'vn_cri_iwaihime:xtx-image'
SIGNATURE = b'xtx\x00'
XTX_HEADER = struct.Struct('>4sB3x6I')


@dataclass(frozen=True)
class Layout:
    offset: int
    mode: int
    canvas_w: int
    canvas_h: int
    width: int
    height: int

    @property
    def end(self):
        return self.offset + XTX_HEADER.size + self.canvas_w * self.canvas_h * (4 if self.mode == 0 else 1)


def fail(code, message):
    raise GameAssetError(code, message)


def layout(prefix, size):
    offset = 0 if prefix.startswith(SIGNATURE) else 16
    if len(prefix) < offset + XTX_HEADER.size:
        fail('variant', 'Truncated native XTX header')
    if offset and prefix[:offset] != b'\x10' + bytes(15):
        fail('variant', 'Unqualified XTX wrapper')
    signature, mode, aw, ah, w, h, x, y = XTX_HEADER.unpack_from(prefix, offset)
    if (signature != SIGNATURE or mode not in (0, 2) or any(prefix[offset + 5:offset + 8])
            or not 1 <= w <= aw <= 4096 or not 1 <= h <= ah <= 4096 or w * h > 16_000_000
            or aw % (32 if mode == 0 else 128) or ah % (32 if mode == 0 else 128) or x or y):
        fail('variant', 'Unqualified Iwaihime XTX geometry or pixel layout')
    result = Layout(offset, mode, aw, ah, w, h)
    if result.end != size:
        fail('bounds', 'Iwaihime XTX texture extent does not match its geometry')
    return result


def numpy():
    try:
        import numpy as np
    except ImportError as error:
        raise GameAssetError('dependency', 'Iwaihime XTX requires the ScriptNeko game-assets dependencies') from error
    return np


@lru_cache(maxsize=4)
def permutation(width, height, pitch):
    """Map each native tiled element to its linear canvas position."""
    np = numpy()
    native = np.arange(width * height, dtype=np.int32) * pitch
    # Xenos addresses mix a 512-byte macro region, bank bits and
    # local channel positions. Separate them before deriving x/y.
    banked = (native & 63) | ((native >> 2) & 448) | ((native >> 3) & ~511)
    linear_pitch = 2 if pitch == 4 else 4
    macro = banked >> (7 + linear_pitch)
    block_y, block_x = np.divmod(macro, width // 32)
    lane_x = ((native >> 6) + ((banked >> (5 + linear_pitch)) & 6)) & 3
    x = block_x * 32 + lane_x * 8
    local_x = ((banked >> 1) & ~15) | (banked & 15)
    x += (local_x & (pitch * 8 - 1)) >> linear_pitch
    y = block_y * 32 + (((native >> 10) & 2) | ((banked >> (6 + linear_pitch)) & 1)) * 8
    y += ((banked >> 4) & 1) | ((((banked & ((pitch << 6) - 1) & ~31)
                                    + ((native & 63) + ((native >> 2) & 192) & 15) * 2)
                                   >> (linear_pitch + 3)) & ~1)
    if x.max() >= width or y.max() >= height:
        fail('geometry', 'Iwaihime XTX tiling exceeds the padded canvas')
    order = (y * width + x).reshape(-1)
    if np.bincount(order, minlength=width * height).max() != 1:
        fail('geometry', 'Iwaihime XTX tile order is not reversible')
    order.setflags(write=False)
    return order


def matrix(raw, data):
    np = numpy()
    start = data.offset + XTX_HEADER.size
    pitch, divisor = (4, 1) if data.mode == 0 else (16, 4)
    width, height = data.canvas_w // divisor, data.canvas_h // divisor
    order = permutation(width, height, pitch)
    tiled = np.frombuffer(raw[start:], dtype=np.uint8).reshape(-1, pitch)
    linear = np.empty_like(tiled)
    linear[order] = tiled
    return linear, order


def rgba(raw, data, cancellation=None):
    linear, _ = matrix(raw, data)
    if data.mode == 2:
        bcn = linear.reshape(-1, 2)[:, ::-1].tobytes()
        image = decode_bc3_rgba(bcn, data.canvas_w, data.canvas_h, cancellation=cancellation)
        np = numpy()
        pixels = np.frombuffer(image, dtype=np.uint8).reshape(-1, 4)
    else:
        pixels = linear[:, [1, 2, 3, 0]]
    return pixels.reshape(data.canvas_h, data.canvas_w, 4)[:data.height, :data.width].tobytes()


def replacement(raw, data, pixels, cancellation=None):
    np = numpy()
    linear, order = matrix(raw, data)
    change = np.frombuffer(pixels, dtype=np.uint8).reshape(data.height, data.width, 4)
    if data.mode == 2:
        bcn = linear.reshape(-1, 2)[:, ::-1].tobytes()
        original = decode_bc3_rgba(bcn, data.canvas_w, data.canvas_h, cancellation=cancellation)
        canvas = np.frombuffer(original, dtype=np.uint8).copy().reshape(data.canvas_h, data.canvas_w, 4)
        canvas[:data.height, :data.width] = change
        encoded = encode_bc3_palette_indices(bcn, data.canvas_w, data.canvas_h, canvas.tobytes(), cancellation=cancellation)
        linear = np.frombuffer(encoded, dtype=np.uint8).reshape(-1, 2)[:, ::-1].reshape(-1, 16)
    else:
        canvas = linear.reshape(data.canvas_h, data.canvas_w, 4)
        canvas[:data.height, :data.width] = change[:, :, [3, 0, 1, 2]]
    return raw[:data.offset + XTX_HEADER.size] + linear[order].tobytes()


class IwaihimeImage:
    api_version, version, can_write, parallel_decode = 1, '1.0.0', True, True
    codec_id = IMAGE

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the verified Iwaihime XTX variant')

    def decode(self, raw, config):
        self.validate_config(config)
        self.check()
        native = crilayla.unpack(raw, self.check) if raw.startswith(crilayla.MAGIC) else raw
        data = layout(native, len(native))
        png = encode_rgba_png(data.width, data.height, rgba(native, data, self.cancellation))
        return ImageDocument(self.codec_id, raw, (ImageFrame('texture', png, data.width, data.height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        self.check()
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            fail('contract', 'Expected the original Iwaihime XTX image')
        if not replacements:
            return document.raw
        if set(replacements) != {'texture'}:
            fail('frame', 'Iwaihime XTX requires its single texture frame')
        raw = document.raw
        compressed = raw.startswith(crilayla.MAGIC)
        native = crilayla.unpack(raw, self.check) if compressed else raw
        data = layout(native, len(native))
        width, height, pixels = decode_png_rgba(replacements['texture'])
        if (width, height) != (data.width, data.height):
            fail('geometry', 'Keep the native Iwaihime XTX dimensions')
        if pixels == rgba(native, data, self.cancellation):
            return raw
        changed = replacement(native, data, pixels, self.cancellation)
        return crilayla.pack(changed, self.check) if compressed else changed
