# SPDX-License-Identifier: GPL-3.0-only
"""Bounded lossless transport for an already admitted SDK mip projection."""
from struct import Struct

from lz4.block import LZ4BlockError, compress, decompress

from scriptneko.sdk import MAX_IMAGE_BYTES
from scriptneko.sdk import GameAssetError, ImageDocument

from .texture_image import TightMipImage


HEADER = Struct('<4sIB')
MAGIC = b'D3Z1'


def pack_projection(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_IMAGE_BYTES:
        raise GameAssetError('bounds', 'Texture projection exceeds the lossless transport bound')
    packed = compress(raw, store_size=False)
    mode, payload = (1, packed) if len(packed) < len(raw) else (0, raw)
    if HEADER.size + len(payload) > MAX_IMAGE_BYTES:
        raise GameAssetError('bounds', 'Packed texture exceeds the SDK image byte limit')
    return HEADER.pack(MAGIC, len(raw), mode) + payload


def unpack_projection(raw):
    if type(raw) is not bytes or not HEADER.size < len(raw) <= MAX_IMAGE_BYTES:
        raise GameAssetError('bounds', 'Expected a bounded lossless texture projection')
    magic, expected, mode = HEADER.unpack_from(raw)
    if magic != MAGIC or not 0 < expected <= MAX_IMAGE_BYTES:
        raise GameAssetError('variant', 'Invalid lossless texture projection header')
    payload = raw[HEADER.size:]
    if mode == 0 and len(payload) == expected:
        return payload
    if mode == 1 and len(payload) < expected:
        try:
            result = decompress(payload, uncompressed_size=expected)
        except LZ4BlockError as error:
            raise GameAssetError('variant', 'Invalid compressed texture projection') from error
        if len(result) == expected:
            return result
    raise GameAssetError('variant', 'Lossless texture projection length differs from its declaration')


class PackedMipImage(TightMipImage):
    """Decode and edit the same native sectors through a smaller logical member."""
    codec_id = 'vn_drv3:srd-packed-mips'

    def decode(self, raw, config):
        document = super().decode(unpack_projection(raw), config)
        return ImageDocument(self.codec_id, raw, document.frames)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id:
            raise GameAssetError('contract', 'Expected the original packed Danganronpa V3 texture projection')
        native = unpack_projection(document.raw)
        edited = super().encode(ImageDocument(self.codec_id, native, document.frames), replacements, config)
        return document.raw if edited == native else pack_projection(edited)
