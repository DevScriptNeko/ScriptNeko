# SPDX-License-Identifier: GPL-3.0-only
"""Local candidate for the single JPEG slot of the pinned Fatal Twelve installation."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from zlib import compress

from PIL import Image

from .everlasting_jpeg_slot import (
    PNG_SIGNATURE, EverlastingJpegSlotCodec, chunk, segments,
)
from scriptneko.sdk import GameAssetError, decode_png_rgba


CONFIG = {'variant':'steam-620210-amusement-park-jpeg-v1'}
MEMBER = 'images/bg/bg amusementpark noon large.jpg'
STOCK = '68b7c5aa19684170c06c61db1e56589c6e7a2cc9d9012fee6f35de66b215a65f'
GEOMETRY = (1920,1080)
ICC = b'iCCP'


class FatalJpeg(EverlastingJpegSlotCodec):
    codec_id = 'vn_renpy_container:fatal-twelve-jpeg-slot'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Expected the specified Fatal Twelve JPEG slot')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or (not raw.startswith(PNG_SIGNATURE) and sha256(raw).hexdigest() != STOCK):
            raise GameAssetError('format', 'Expected the admitted JPEG or its rebuilt PNG')
        result = super().decode(raw,config)
        frame, = result.frames
        if (frame.width,frame.height) != GEOMETRY:
            raise GameAssetError('geometry', 'Fatal Twelve JPEG geometry changed')
        return result

    def encode(self, document, replacements, config):
        rendered = super().encode(document,replacements,config)
        if document.raw == rendered:
            return rendered
        with Image.open(BytesIO(document.raw)) as original:
            profile = original.info.get('icc_profile')
            if original.getexif().get(274,1) != 1 or not profile or not 128 <= len(profile) <= 64*1024:
                raise GameAssetError('metadata', 'Unexpected color profile or orientation')
        ancillary = chunk(ICC,b'Original profile\0\0'+compress(profile,9))
        result = rendered[:33]+ancillary+rendered[33:]
        with Image.open(BytesIO(result)) as rebuilt:
            if rebuilt.info.get('icc_profile') != profile:
                raise GameAssetError('metadata','Rebuilt PNG discarded the source ICC profile')
        if segments(result) != segments(document.raw) or decode_png_rgba(result) != decode_png_rgba(rendered):
            raise GameAssetError('verify','Rebuilt Fatal Twelve image differs from requested pixels or source metadata')
        return result
