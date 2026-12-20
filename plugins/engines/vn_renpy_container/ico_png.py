"""Single-entry 32-bit PNG ICO wrapper, using the SDK PNG implementation.

SPDX-License-Identifier: GPL-3.0-only
Directory and image-body facts:
https://devblogs.microsoft.com/oldnewthing/20101018-00/?p=12513
https://devblogs.microsoft.com/oldnewthing/20101022-00/?p=12473
"""
from collections.abc import Mapping
import struct

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec

VARIANT = 'ico-single-rgba-png-v1'
PNG = {'format': 'png'}
DIRECTORY = struct.Struct('<HHHBBBBHHII')
MAX_BYTES = 4 * 1024**2


class IcoPngCodec:
    api_version = 1
    codec_id = 'vn_renpy_container:ico-png'
    version = '1.0.0'
    can_write = True

    def __init__(self):
        self._png = RasterImageCodec(self.codec_id)

    def validate_config(self, config):
        variant = config.get('variant') if isinstance(config, Mapping) and len(config) == 1 else None
        if type(variant) is not str or variant != VARIANT:
            raise GameAssetError('config', 'Select the single RGBA PNG ICO layout')

    def _image(self, raw):
        if type(raw) is not bytes or not DIRECTORY.size + 33 <= len(raw) <= MAX_BYTES:
            raise GameAssetError('image', 'ICO requires a bounded image and directory')
        reserved, kind, count, w, h, colors, zero, planes, bits, size, offset = DIRECTORY.unpack_from(raw)
        if ((reserved, kind, count, colors, zero, planes, bits) != (0, 1, 1, 0, 0, 1, 32)
                or offset != DIRECTORY.size or size != len(raw) - offset):
            raise GameAssetError('image', 'Unsupported ICO directory layout')
        body = raw[offset:]
        if body[24:26] != b'\x08\x06':
            raise GameAssetError('image', 'ICO PNG requires 8-bit RGBA samples')
        image = self._png.decode(body, PNG)
        if len(image.frames) != 1 or (image.frames[0].width, image.frames[0].height) != (w or 256, h or 256):
            raise GameAssetError('image', 'ICO dimensions must match its PNG')
        return image

    def decode(self, raw, config):
        self.validate_config(config)
        return ImageDocument(self.codec_id, raw, self._image(raw).frames)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id:
            raise GameAssetError('snapshot', 'ICO requires its original image document')
        raw = document.raw
        source = self._image(raw)
        if document.frames != source.frames:
            raise GameAssetError('snapshot', 'ICO frame snapshot changed')
        if not isinstance(replacements, Mapping):
            raise GameAssetError('image', 'ICO replacements require one frame mapping')
        changes = {}
        for key, value in replacements.items():
            if changes or type(key) is not str or key != source.frames[0].frame_id or type(value) is not bytes:
                raise GameAssetError('image', 'ICO replacements require its original frame ID and PNG bytes')
            changes[key] = value
        if document.raw != raw or document.frames != source.frames:
            raise GameAssetError('snapshot', 'ICO snapshot changed while collecting replacements')
        png = self._png.encode(source, changes, PNG)
        if png == source.raw:
            return raw
        result = raw[:14] + struct.pack('<I', len(png)) + raw[18:DIRECTORY.size] + png
        self._image(result)
        return result
