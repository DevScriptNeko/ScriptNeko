# SPDX-License-Identifier: GPL-3.0-only
"""Constrain exact opaque BC1 writing to the stock Ch.8 black Texture2D."""

from hashlib import sha256

from .opaque import ExactBlackBC1, GEOMETRY
from plugins.vn_higurashi78_unity.native import StockImage, VERSIONS, describe, fail


CODEC_ID = 'vn_higurashi5_exact_opaque:ch8-black-bc1'
HEADER_SHA256 = '4b4fa962dee015c4a5114f9aa67329ac33f04cfd7fa744c34b177a9203b836b5'


class ExactChapter8BlackBC1(StockImage):
    def __init__(self, cancellation=None):
        super().__init__('bc1', cancellation)
        self.codec_id = CODEC_ID

    @staticmethod
    def describe_texture(prefix, version, size):
        layout = describe(prefix, version, size)
        geometry = (layout.width, layout.height, layout.native_format, layout.mip_count, layout.byte_count)
        if (version, layout.name, geometry, sha256(layout.prefix).hexdigest()) != (
                VERSIONS[8], 'black', GEOMETRY, HEADER_SHA256):
            fail('geometry', 'The reserved Ch.8 black BC1 texture header differs')
        return layout

    encode_pixels = ExactBlackBC1.encode_pixels
