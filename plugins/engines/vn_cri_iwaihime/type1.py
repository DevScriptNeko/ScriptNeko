# SPDX-License-Identifier: GPL-3.0-only
"""Two exact Steam Iwaihime type-one XTX surfaces, using native coverage or BGR565."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .texture import XTX_HEADER, fail, numpy


IMAGE = 'vn_cri_iwaihime:xtx-type-one'
FONT_CONFIG = {'variant': 'iwaihime-font48-gray4-v1'}
BGR_CONFIG = {'variant': 'iwaihime-system-bgr565-v1'}


@dataclass(frozen=True)
class Shape:
    canvas_width: int
    canvas_height: int
    width: int
    height: int


FONT = Shape(1536, 3072, 1536, 3072)
BGR = Shape(1216, 224, 1195, 213)
GLYPH = 48
FONT_PANELS = 4


def shape_for(config):
    if not isinstance(config, Mapping):
        fail('config', 'Choose a qualified Iwaihime type-one XTX variant')
    if dict(config) == FONT_CONFIG:
        return FONT
    if dict(config) == BGR_CONFIG:
        return BGR
    fail('config', 'Choose a qualified Iwaihime type-one XTX variant')


def validate(raw, shape):
    expected = (b'xtx\0', 1, shape.canvas_width, shape.canvas_height, shape.width, shape.height, 0, 0)
    if (len(raw) != XTX_HEADER.size + shape.canvas_width * shape.canvas_height * 2
            or XTX_HEADER.unpack_from(raw) != expected or raw[5:8] != b'\0\0\0'):
        fail('variant', 'Iwaihime type-one geometry or original texture headers differ')


@lru_cache(maxsize=2)
def order_for(width, height):
    """Apply the provider's Xenos addressing to two-byte elements."""
    np = numpy()
    physical = np.arange(width * height, dtype=np.int32) * 2
    bank = (physical & 63) | ((physical >> 2) & 448) | ((physical >> 3) & ~511)
    block_y, block_x = np.divmod(bank >> 8, width // 32)
    lane_x = ((physical >> 6) + ((bank >> 6) & 6)) & 3
    within = ((bank >> 1) & ~15) | (bank & 15)
    x = 32 * block_x + 8 * lane_x + ((within & 15) >> 1)
    lane_y = ((physical >> 10) & 2) | ((bank >> 7) & 1)
    within_y = (((bank & 96) + ((physical & 63) + ((physical >> 2) & 192) & 15) * 2) >> 4) & ~1
    y = 32 * block_y + 8 * lane_y + ((bank >> 4) & 1) + within_y
    order = y * width + x
    if x.max() >= width or y.max() >= height or np.bincount(order, minlength=width * height).max() != 1:
        fail('geometry', 'Iwaihime type-one tile indexing is non-bijective')
    order.setflags(write=False)
    return order


def untile(raw, shape):
    np = numpy()
    data = np.frombuffer(raw, dtype='>u2', offset=XTX_HEADER.size)
    order = order_for(shape.canvas_width, shape.canvas_height)
    linear = np.empty(len(order), dtype=np.uint16)
    linear[order] = data
    return linear.reshape(shape.canvas_height, shape.canvas_width)


def gray_canvas(words):
    np = numpy()
    height, width = words.shape
    blocks = words.reshape(height, width // GLYPH, GLYPH)
    planes = [(blocks >> shift) & 15 for shift in (12, 8, 4, 0)]
    return np.stack(planes, axis=2).reshape(height, width * FONT_PANELS).astype(np.uint8) * 17


def gray_words(gray):
    np = numpy()
    height, width = gray.shape
    panels = (gray.astype(np.uint16) // 17).reshape(height, width // (GLYPH * 4), 4, GLYPH)
    return ((panels[:, :, 0] << 12) | (panels[:, :, 1] << 8)
            | (panels[:, :, 2] << 4) | panels[:, :, 3]).reshape(height, width // 4)


def bgr_canvas(words):
    np = numpy()
    output = np.full((*words.shape, 4), 255, dtype=np.uint8)
    for channel, bits, shift in ((0, 5, 11), (1, 6, 5), (2, 5, 0)):
        maximum = (1 << bits) - 1
        output[:, :, channel] = (((words >> shift) & maximum) * 255 + maximum // 2) // maximum
    return output


def bgr_words(pixels):
    np = numpy()
    words = np.zeros(pixels.shape[:2], dtype=np.uint16)
    for channel, bits, shift in ((0, 5, 11), (1, 6, 5), (2, 5, 0)):
        maximum = (1 << bits) - 1
        words |= ((pixels[:, :, channel].astype(np.uint16) * maximum + 127) // 255) << shift
    if not np.array_equal(bgr_canvas(words), pixels):
        fail('nonrepresentable', 'Keep Iwaihime system textures in native opaque 5/6/5 color')
    return words


def tiles(shape):
    if shape == FONT:
        for row in range(2):
            for column in range(4):
                edge = GLYPH * 32
                yield f'atlas-{row + 1}-{column + 1}', slice(row * edge, (row + 1) * edge), slice(column * edge, (column + 1) * edge)
    else:
        yield 'texture', slice(0, shape.height), slice(0, shape.width)


class IwaihimeTypeOne:
    api_version, version, can_write, parallel_decode = 1, '1.0.0', True, False
    codec_id = IMAGE

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        shape_for(config)

    def decode(self, raw, config):
        np = numpy()
        shape = shape_for(config)
        validate(raw, shape)
        self.check()
        words = untile(raw, shape)
        if shape == FONT:
            canvas = gray_canvas(words)
        else:
            canvas = bgr_canvas(words)
        frames = []
        for key, rows, cols in tiles(shape):
            self.check()
            image = canvas[rows, cols]
            if shape == FONT:
                image = np.repeat(image[:, :, None], 4, axis=2)
                image[:, :, 3] = 255
            height, width, _ = image.shape
            frames.append(ImageFrame(key, encode_rgba_png(width, height, image.tobytes()), width, height))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        shape = shape_for(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            fail('contract', 'Expected an Iwaihime type-one texture snapshot and replacement map')
        raw = document.raw
        validate(raw, shape)
        positions = {key: (rows, cols) for key, rows, cols in tiles(shape)}
        if set(replacements) - positions.keys():
            fail('frame', 'Select an original Iwaihime atlas view')
        if not replacements:
            return raw
        np = numpy()
        words = untile(raw, shape)
        canvas = gray_canvas(words) if shape == FONT else bgr_canvas(words)
        for key, payload in replacements.items():
            self.check()
            rows, cols = positions[key]
            width, height, pixels = decode_png_rgba(payload)
            if (height, width) != canvas[rows, cols].shape[:2]:
                fail('geometry', 'Keep each native Iwaihime type-one view at its original dimensions')
            edit = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 4)
            if shape == FONT:
                gray = edit[:, :, 0]
                if (np.any(edit[:, :, 3] != 255) or np.any(edit[:, :, 1] != gray)
                        or np.any(edit[:, :, 2] != gray) or np.any(gray % 17)):
                    fail('nonrepresentable', 'Keep font PNG pixels opaque and in the native 16 gray levels')
                canvas[rows, cols] = gray
            else:
                words[rows, cols] = bgr_words(edit)
        if shape == FONT:
            words = gray_words(canvas)
        order = order_for(shape.canvas_width, shape.canvas_height)
        return raw[:XTX_HEADER.size] + words.reshape(-1)[order].astype('>u2').tobytes()
