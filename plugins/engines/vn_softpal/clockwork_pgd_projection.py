# SPDX-License-Identifier: GPL-3.0-only
"""Stable decoded view of a Softpal PGD3 crop, independent of its shared GE bytes."""

from collections.abc import Mapping
from struct import Struct

from PIL import Image

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .graphics import LIMIT, Plane, geometry, native_order


HEADER = Struct('<8sII')
MARKER = b'SNGE41\0\0'
VARIANT = 'clockwork-ge-shared-independent-pgd-crop-v1'


def projected_size(width, height):
    geometry(width, height)
    length = HEADER.size + width * height * 4
    if length > LIMIT:
        raise GameAssetError('limit', 'The detached Softpal crop exceeds the image limit')
    return length


def pack_projection(plane):
    if plane.channels != 4 or len(plane.pixels) + HEADER.size != projected_size(plane.width, plane.height):
        raise GameAssetError('geometry', 'The detached Softpal crop must be an exact BGRA plane')
    return HEADER.pack(MARKER, plane.width, plane.height) + plane.pixels


def unpack_projection(raw):
    if type(raw) is not bytes or not HEADER.size <= len(raw) <= LIMIT:
        raise GameAssetError('geometry', 'The detached Softpal crop is outside its byte limits')
    marker, width, height = HEADER.unpack_from(raw)
    if marker != MARKER or len(raw) != projected_size(width, height):
        raise GameAssetError('geometry', 'The detached Softpal crop marker or dimensions differ')
    return Plane(width, height, 4, raw[HEADER.size:])


class ClockworkCropImage:
    codec_id = 'vn_softpal:clockwork-detached-pgd-crop'
    version = '1.0.0'
    api_version = 1
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the detached Clockwork PGD3 crop layout')

    def decode(self, raw, config):
        self.validate_config(config)
        plane = unpack_projection(raw)
        with Image.frombytes('RGBA', (plane.width, plane.height), plane.pixels, 'raw', 'BGRA') as picture:
            png = encode_rgba_png(plane.width, plane.height, picture.tobytes())
        return ImageDocument(self.codec_id, raw, (ImageFrame('image', png, plane.width, plane.height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or not isinstance(replacements, Mapping) or replacements.keys() - {'image'}):
            raise GameAssetError('contract', 'Expected an original Clockwork crop and its replacement frame')
        original = unpack_projection(document.raw)
        if not replacements:
            return document.raw
        width, height, pixels = decode_png_rgba(replacements['image'])
        if (width, height) != (original.width, original.height):
            raise GameAssetError('geometry', 'The Softpal crop dimensions must remain fixed')
        return pack_projection(Plane(width, height, 4, native_order(pixels, width, height, 4)))
