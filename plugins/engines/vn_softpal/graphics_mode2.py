# SPDX-License-Identifier: GPL-3.0-only
"""Native GE mode 2 with fixed original chroma and exact luma editing."""
from collections.abc import Mapping
import struct

from PIL import Image
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .graphics import GE, LIMIT, deflate, fail, geometry, inflate

CODEC = 'vn_softpal:ge-mode2'
VARIANT = 'softpal-ge2-original-chroma-v1'


def numpy_backend():
    try:
        import numpy
    except ImportError:
        fail('dependency', 'Softpal GE mode 2 requires the game-assets NumPy dependency')
    return numpy


def planes(raw, np):
    if type(raw) is not bytes or not 40 <= len(raw) <= LIMIT or raw[:4] != GE or raw[28:30] != b'\2\0':
        fail('signature', 'Expected a native Softpal GE mode-2 image')
    width, height = struct.unpack_from('<II', raw, 12)
    geometry(width, height)
    if width % 2 or height % 2:
        fail('variant', 'Softpal GE mode 2 requires an even 4:2:0 image geometry')
    quarter = width * height // 4
    body = inflate(raw, 32, quarter * 6)
    chroma = np.frombuffer(body, dtype=np.int8, count=quarter * 2).reshape(2, height // 2, width // 2)
    luma = np.frombuffer(body, dtype=np.uint8, offset=quarter * 2).reshape(height, width)
    return width, height, chroma, luma


def offsets(chroma, np):
    cb, cr = chroma.astype(np.int16)
    # Integer shifts reflect the source 7-bit fixed-point RGB conversion.
    packed = np.stack(((226 * cb) >> 7, (-43 * cb - 89 * cr) >> 7, (179 * cr) >> 7), axis=-1)
    return packed.repeat(2, axis=0).repeat(2, axis=1)


def bgr(luma, shift, np):
    return np.clip(luma[..., None] + shift, 0, 255).astype(np.uint8).tobytes()


class SoftpalGeMode2:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit Softpal GE mode-2 original chroma variant')
        numpy_backend()

    def decode(self, raw, config):
        self.validate_config(config)
        np = numpy_backend()
        width, height, chroma, luma = planes(raw, np)
        pixels = bgr(luma, offsets(chroma, np), np)
        with Image.frombytes('RGB', (width, height), pixels, 'raw', 'BGR') as image:
            with image.convert('RGBA') as rgba:
                png = encode_rgba_png(width, height, rgba.tobytes())
        return ImageDocument(self.codec_id, raw, (ImageFrame('image', png, width, height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            fail('contract', 'Expected a native Softpal GE mode-2 image and a frame mapping')
        if not replacements:
            return document.raw
        if set(replacements) != {'image'}:
            fail('unknown_frame', 'Softpal GE mode 2 has exactly one editable frame')
        np = numpy_backend()
        width, height, chroma, luma = planes(document.raw, np)
        pw, ph, pixels = decode_png_rgba(replacements['image'])
        if (pw, ph) != (width, height):
            fail('dimensions', 'Softpal GE mode-2 dimensions are fixed')
        desired = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 4)
        if np.any(desired[:, :, 3] != 255):
            fail('representation', 'Softpal GE mode 2 requires opaque pixels')
        desired = desired[:, :, 2::-1].astype(np.int16)
        shift = offsets(chroma, np)
        inferred = desired - shift
        lower = np.maximum(np.where(desired == 0, 0, inferred).max(axis=-1), 0)
        upper = np.minimum(np.where(desired == 255, 255, inferred).min(axis=-1), 255)
        if np.any(lower > upper):
            fail('representation', 'This replacement changes Softpal GE mode-2 chroma and cannot be represented exactly')
        new_luma = np.clip(luma, lower, upper).astype(np.uint8)
        if np.array_equal(new_luma, luma):
            return document.raw
        body = chroma.tobytes() + new_luma.tobytes()
        return document.raw[:32] + deflate(body)
