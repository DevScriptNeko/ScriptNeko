# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-geometry font coverage in the two loose Root Double 1035581 XTX files."""

from collections.abc import Mapping

from plugins.vn_cri_iwaihime import type1
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


IMAGE = 'vn_cri_root_double:loose-font-gray4'
SHAPES = {
    'root-double-1035581-font48-gray4': type1.FONT,
    'root-double-1035581-font48-eng-gray4': type1.Shape(768, 192, 768, 192),
}
VIEW_EDGE = type1.GLYPH * 32


def shape_for(config):
    if isinstance(config, Mapping) and set(config) == {'variant'} and isinstance(config['variant'], str):
        shape = SHAPES.get(config['variant'])
        if shape is not None:
            return shape
    type1.fail('config', 'Select a qualified Root Double loose coverage texture.')


def views(shape):
    height, width = shape.height, shape.width * type1.FONT_PANELS
    for row in range(0, height, VIEW_EDGE):
        for column in range(0, width, VIEW_EDGE):
            yield (f'atlas-{row // VIEW_EDGE + 1}-{column // VIEW_EDGE + 1}',
                   slice(row, min(row + VIEW_EDGE, height)), slice(column, min(column + VIEW_EDGE, width)))


class RootDoubleLooseFont:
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
        shape = shape_for(config)
        type1.validate(raw, shape)
        self.check()
        np = type1.numpy()
        canvas = type1.gray_canvas(type1.untile(raw, shape))
        frames = []
        for key, rows, columns in views(shape):
            self.check()
            coverage = canvas[rows, columns]
            pixels = np.repeat(coverage[:, :, None], 4, axis=2)
            pixels[:, :, 3] = 255
            height, width = coverage.shape
            frames.append(ImageFrame(key, encode_rgba_png(width, height, pixels.tobytes()), width, height))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        shape = shape_for(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            type1.fail('contract', 'Expected a Root Double loose coverage texture snapshot.')
        raw = document.raw
        type1.validate(raw, shape)
        slots = {key: (rows, columns) for key, rows, columns in views(shape)}
        if set(replacements) - slots.keys():
            type1.fail('frame', 'Select an original Root Double font atlas view.')
        if not replacements:
            return raw
        np = type1.numpy()
        canvas = type1.gray_canvas(type1.untile(raw, shape))
        for key, payload in replacements.items():
            self.check()
            rows, columns = slots[key]
            width, height, pixels = decode_png_rgba(payload)
            if (height, width) != canvas[rows, columns].shape:
                type1.fail('geometry', 'Keep the original Root Double atlas dimensions.')
            rgba = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 4)
            coverage = rgba[:, :, 0]
            if (np.any(rgba[:, :, 1] != coverage) or np.any(rgba[:, :, 2] != coverage)
                    or np.any(rgba[:, :, 3] != 255) or np.any(coverage % 17)):
                type1.fail('nonrepresentable', 'Keep font coverage opaque and within the original 16 gray levels.')
            canvas[rows, columns] = coverage
        order = type1.order_for(shape.canvas_width, shape.canvas_height)
        packed = type1.gray_words(canvas).reshape(-1)[order].astype('>u2').tobytes()
        return raw[:type1.XTX_HEADER.size] + packed
