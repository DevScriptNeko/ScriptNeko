# SPDX-License-Identifier: GPL-3.0-only
"""Private lossless candidate for Sekimeiya's admitted JPEG slots."""

from collections.abc import Mapping
from io import BytesIO
from zlib import compress

from PIL import Image

from .everlasting_jpeg_slot import (
    EverlastingJpegSlotCodec, PNG_SIGNATURE, chunk, segments,
)
from scriptneko.sdk import GameAssetError, decode_png_rgba


CONFIG = {'variant': 'steam-windows-1432500-still-jpeg-content-loader-v1'}
GEOMETRIES = {(273, 273), (1280, 720)}


class SekimeiyaJpeg(EverlastingJpegSlotCodec):
    codec_id = 'vn_renpy_container:sekimeiya-still-jpeg'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Choose the exact Sekimeiya JPEG-slot variant')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not raw.startswith((b'\xff\xd8\xff', PNG_SIGNATURE)):
            raise GameAssetError('format', 'Expected a JPEG slot or its prepared PNG')
        with Image.open(BytesIO(raw)) as source:
            if source.size not in GEOMETRIES or source.getexif().get(274, 1) != 1:
                raise GameAssetError('geometry', 'Unexpected geometry or orientation for Sekimeiya JPEG')
        return super().decode(raw, config)

    def encode(self, document, replacements, config):
        rendered = super().encode(document, replacements, config)
        if rendered == document.raw:
            return rendered
        with Image.open(BytesIO(document.raw)) as original:
            icc = original.info.get('icc_profile')
        if icc:
            if not 128 <= len(icc) <= 256 * 1024:
                raise GameAssetError('metadata', 'Unexpected profile size in Sekimeiya JPEG')
            ancillary = chunk(b'iCCP', b'Original profile\0\0' + compress(icc, 9))
            result = rendered[:33] + ancillary + rendered[33:]
            with Image.open(BytesIO(result)) as rebuilt:
                if rebuilt.info.get('icc_profile') != icc:
                    raise GameAssetError('metadata', 'Replacement lost the source color profile')
        else:
            result = rendered
        if segments(result) != segments(document.raw) or decode_png_rgba(result) != decode_png_rgba(rendered):
            raise GameAssetError('verify', 'Replacement lost source image metadata or edited pixels')
        return result
