# SPDX-License-Identifier: GPL-3.0-only
"""Exact XP3 member whose verified IDAT lacks a PNG end marker."""
from collections.abc import Mapping
from hashlib import sha256
from struct import pack, unpack_from
from zlib import crc32

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec


ID = 'vn_kirikiri:wee3-exact-iend-png'
VARIANT = 'wee3-exact-iend-trailer-v1'
ORIGINAL = 'df2e388b32129d38fb41dfd3c323c29be7ec7eeecb82691f64935696994e0b46'
TRAILER = '028e2439d2673dbc1431feca0a88a7c79c83a18e24da5644e446453878ef2c7b'
END = pack('>I4sI', 0, b'IEND', crc32(b'IEND'))
SIZE = (1280, 720)
MAX_BYTES = 8 * 1024**2
PNG = {'format':'png'}


class LegacyWee3IendImage:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self):
        self.raster = RasterImageCodec(ID)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant':VARIANT}:
            raise GameAssetError('config', 'Select the exact WEE3 PNG compatibility variant')

    def _native(self, raw):
        if type(raw) is not bytes or not 33 <= len(raw) <= MAX_BYTES or sha256(raw[-12:]).hexdigest() != TRAILER:
            raise GameAssetError('variant', 'The WEE3 PNG is outside its exact trailer and size scope')
        if len(raw) == 774129 and sha256(raw).hexdigest() == ORIGINAL:
            normalized = raw[:-12]+END+raw[-12:]
        elif raw[-24:-12] == END:
            normalized = raw
        else:
            raise GameAssetError('variant', 'Unknown malformed PNG cannot be normalized')
        offset = 8
        while offset + 12 <= len(normalized):
            length, chunk = unpack_from('>I4s', normalized, offset)
            if chunk == b'IEND':
                break
            offset += 12 + length
        if offset!=len(normalized)-24 or normalized[offset:offset+12]!=END:
            raise GameAssetError('variant', 'Expected the first PNG end marker immediately before the trailer')
        decoded = self.raster.decode(normalized, PNG)
        if len(decoded.frames)!=1 or (decoded.frames[0].width,decoded.frames[0].height)!=SIZE:
            raise GameAssetError('variant', 'The WEE3 PNG canvas must retain its exact dimensions')
        return decoded

    def decode(self, raw, config):
        self.validate_config(config)
        decoded = self._native(raw)
        return ImageDocument(ID, raw, decoded.frames)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id!=ID:
            raise GameAssetError('contract', 'WEE3 PNG edits require the original snapshot')
        decoded = self._native(document.raw)
        if (document.frames != decoded.frames or any(a.state != b.state for a,b in zip(document.frames,decoded.frames))):
            raise GameAssetError('contract', 'WEE3 PNG frame snapshot differs from the original')
        edited = self.raster.encode(decoded,replacements,PNG)
        if edited == decoded.raw:
            return document.raw
        if edited[-24:-12]!=END or edited[-12:]!=document.raw[-12:]:
            raise GameAssetError('verification', 'WEE3 PNG rebuild changed its bounded trailer or end marker')
        self._native(edited)
        return edited
