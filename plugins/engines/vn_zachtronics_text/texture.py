# SPDX-License-Identifier: GPL-3.0-only
"""TEX 1002 fixed-geometry LZ4 texture projection, without game code."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .freeze import mapping
from .snapshot import same

FORMAT = 'vn_zachtronics_text:tex1002'
CONFIG = {'variant': 'tex1002-lz4-gray-rgba-v1'}
HEADER = Struct('<15I')
MAX_PIXELS = 16_000_000
MAX_BYTES = 128 * 1024**2
ROWS_PER_VIEW = 1024


@dataclass(frozen=True)
class Texture:
    width: int
    height: int
    color: int
    rgba: bytes

    def views(self):
        rows = min(ROWS_PER_VIEW, 4_194_304 // self.width)
        stride = self.width * 4
        for y in range(0, self.height, rows):
            height = min(rows, self.height - y)
            yield f'rows-{y:05d}', height, y * stride, (y + height) * stride


def backend():
    try:
        from lz4 import block
    except ImportError as error:
        raise GameAssetError('dependency', 'TEX 1002 needs the optional LZ4 runtime') from error
    return block


def decode(raw):
    if type(raw) is not bytes or not HEADER.size < len(raw) <= MAX_BYTES:
        raise GameAssetError('limit', 'TEX 1002 requires bounded immutable native bytes')
    version, width, height, color, *metadata, packed_length = HEADER.unpack_from(raw)
    if (version != 1002 or color not in (1, 2) or packed_length != len(raw) - HEADER.size):
        raise GameAssetError('variant', 'Expected exact TEX 1002 LZ4 grayscale or RGBA framing')
    if not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > MAX_PIXELS:
        raise GameAssetError('limit', 'TEX 1002 canvas exceeds the native pixel budget')
    size = width * height * (4 if color == 2 else 1)
    block = backend()
    try:
        pixels = block.decompress(raw[HEADER.size:], uncompressed_size=size)
    except (block.LZ4BlockError, ValueError) as error:
        raise GameAssetError('compression', 'Invalid TEX 1002 LZ4 payload') from error
    if len(pixels) != size:
        raise GameAssetError('compression', 'TEX 1002 payload does not match its geometry')
    if color == 1:
        rgba = bytearray(width * height * 4)
        rgba[0::4] = rgba[1::4] = rgba[2::4] = pixels
        rgba[3::4] = b'\xff' * len(pixels)
        pixels = bytes(rgba)
    return Texture(width, height, color, pixels)


class Tex1002:
    api_version = 1
    codec_id = FORMAT
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the explicit TEX 1002 image variant')
        backend()

    def decode(self, raw, config):
        self.validate_config(config)
        image = decode(raw)
        frames = tuple(ImageFrame(name, encode_rgba_png(image.width, height, image.rgba[start:end]),
                                  image.width, height)
                       for name, height, start, end in image.views())
        return ImageDocument(self.codec_id, raw, frames, state=image)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        try:
            changes = mapping(replacements, maximum=128)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid TEX 1002 frame mapping') from error
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.api_version) is not int or document.api_version != self.api_version
                or type(document.frames) is not tuple):
            raise GameAssetError('snapshot', 'Expected the original TEX 1002 image snapshot')
        raw = document.raw
        image = decode(raw)
        views = tuple(image.views())
        if not same(document.state, image) or len(document.frames) != len(views):
            raise GameAssetError('snapshot', 'TEX 1002 image or view metadata was changed')
        if changes.keys() - {name for name, *_ in views}:
            raise GameAssetError('unknown_frame', 'TEX 1002 replacement references an unknown view')
        output = None
        for frame, (name, height, start, end) in zip(document.frames, views, strict=True):
            baseline = image.rgba[start:end]
            if (type(frame) is not ImageFrame or frame.frame_id != name or frame.state is not None
                    or type(frame.width) is not int or frame.width != image.width
                    or type(frame.height) is not int or frame.height != height
                    or decode_png_rgba(frame.png) != (image.width, height, baseline)):
                raise GameAssetError('snapshot', 'TEX 1002 original view was changed')
            if name not in changes:
                continue
            width, rows, replacement = decode_png_rgba(changes[name])
            if (width, rows) != (image.width, height):
                raise GameAssetError('dimensions', 'TEX 1002 views cannot be resized')
            if replacement == baseline:
                continue
            if output is None:
                output = bytearray(image.rgba)
            output[start:end] = replacement
        if output is None:
            return raw
        if image.color == 1:
            if (output[0::4] != output[1::4] or output[0::4] != output[2::4]
                    or output[3::4].count(255) != image.width * image.height):
                raise GameAssetError('representation', 'TEX 1002 grayscale cannot store color or alpha')
            pixels = bytes(output[0::4])
        else:
            pixels = bytes(output)
        packed = backend().compress(pixels, store_size=False)
        result = raw[:HEADER.size - 4] + len(packed).to_bytes(4, 'little') + packed
        fresh = decode(result)
        if fresh.rgba != output:
            raise GameAssetError('integrity', 'TEX 1002 rebuilt pixels differ from the edited views')
        return result
