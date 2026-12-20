# SPDX-License-Identifier: GPL-3.0-only
"""Bounded PNG projection of the exact Ward animated title logo coordinate asset."""

from itertools import pairwise
from pathlib import PurePosixPath
from struct import iter_unpack, pack

from scriptneko.sdk import (ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

from .coffee2_stream_package import TextRecord
from .freeze import configuration, mapping
from .ward_resource_package import WardResourcePackage


IMAGE_CODEC = 'vn_unity_container:ward-title-logo-dots'
PACKAGE_CODEC = 'vn_unity_container:ward-resources-title-logo'
VARIANT = 'ward-unity56-fixed-title-logo-dots-v1'
NAME = b'GhMLogoDotData'
PATH_ID = 1096
WIDTH, HEIGHT = 87, 97
POINTS = 2652
OPAQUE, EMPTY = b'\xff\xff\xff\xff', bytes(4)
PNG_CAP = 256 * 1024
PAYLOAD_HEADER = b'ghmd' + pack('<H', POINTS) + bytes(10)
PAYLOAD_SIZE = len(PAYLOAD_HEADER) + POINTS * 4
OBJECT_HEADER = pack('<I', len(NAME)) + NAME + bytes((-len(NAME)) % 4) + pack('<I', PAYLOAD_SIZE)
OBJECT_END = bytes((-PAYLOAD_SIZE) % 4 + 4)
OBJECT_SIZE = len(OBJECT_HEADER) + PAYLOAD_SIZE + len(OBJECT_END)
DOT_START = len(OBJECT_HEADER) + len(PAYLOAD_HEADER)


def invalid(message):
    raise GameAssetError('ward_logo_dots', message)


def ord_coord(point):
    x, y = point
    return y * WIDTH + x


def coordinates(raw):
    if (type(raw) is not bytes or len(raw) != OBJECT_SIZE
            or raw[:DOT_START] != OBJECT_HEADER + PAYLOAD_HEADER or raw[-len(OBJECT_END):] != OBJECT_END):
        invalid('Expected the fixed Ward title logo object envelope and native point count')
    points = tuple(iter_unpack('<HH', raw[DOT_START:-len(OBJECT_END)]))
    if (any(x >= WIDTH or y >= HEIGHT for x,y in points)
            or any(ord_coord(a) >= ord_coord(b) for a,b in pairwise(points))):
        invalid('Ward title logo coordinates must be unique and stay in the native viewport')
    return points


def rendered(points):
    rgba = bytearray(WIDTH * HEIGHT * 4)
    for point in points:
        offset = ord_coord(point) * 4
        rgba[offset:offset+4] = OPAQUE
    return bytes(rgba)


class WardTitleLogoDots:
    api_version = 1
    version = '1.0.0'
    codec_id = IMAGE_CODEC
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if dict(configuration(config)) != {'variant': VARIANT}:
            invalid('Select the fixed Ward title logo dots variant')

    def decode(self, raw, config):
        self.validate_config(config)
        self.check()
        points = coordinates(raw)
        png = encode_rgba_png(WIDTH, HEIGHT, rendered(points))
        return ImageDocument(self.codec_id, raw, (ImageFrame('logo',png,WIDTH,HEIGHT),), points)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != IMAGE_CODEC:
            invalid('Expected a native Ward title logo image document')
        canonical = self.decode(document.raw, config)
        if canonical != document or canonical.state != document.state:
            invalid('Ward title logo snapshot differs from the canonical native view')
        try:
            replacements = mapping(replacements, 1)
        except ValueError as error:
            raise GameAssetError('mapping', 'Cannot capture maximum one logo frame') from error
        if not replacements:
            return canonical.raw
        png = replacements.get('logo')
        if type(png) is not bytes or len(png) > PNG_CAP:
            invalid('Expected one bounded replacement PNG for the logo frame')
        width, height, rgba = decode_png_rgba(png)
        if (width,height) != (WIDTH,HEIGHT):
            invalid('Ward title logo dimensions must stay 87 by 97')
        points = []
        for pos in range(WIDTH * HEIGHT):
            pixel = rgba[pos*4:pos*4+4]
            if pixel == OPAQUE:
                points.append((pos % WIDTH, pos // WIDTH))
            elif pixel != EMPTY:
                invalid('Ward title logo PNG accepts opaque white or transparent black pixels')
        if len(points) != POINTS:
            invalid('Ward title logo must contain exactly 2,652 occupied dots')
        self.check()
        output = canonical.raw[:DOT_START] + b''.join(pack('<HH',*point) for point in points) + OBJECT_END
        if coordinates(output) != tuple(points):
            invalid('Fresh Ward logo decoding did not recover the edited points')
        return output


class WardResourcesWithTitleLogo(WardResourcePackage):
    codec_id = PACKAGE_CODEC

    def inspect(self, sources, config, *, context):
        config = configuration(config)
        base = super().inspect(sources, config, context=context)
        asset = config['asset_file']
        index = base.state.asset_index
        source = next((member for member in index.members if member.state.path_id == PATH_ID), None)
        if source is None or source.state.class_id != 49 or source.size != OBJECT_SIZE:
            invalid('Ward title logo does not match the pinned class and size')
        offset = index.state.data_offset + source.state.relative_offset
        coordinates(self.serialized.read(sources[asset], offset, source.size))
        name = f'class-49/{PurePosixPath(source.name).stem}.ward-logo-dots'
        member = ArchiveMember(source.key,name,source.size,TextRecord(asset,offset,NAME,b''))
        return ArchiveIndex(self.codec_id,(*base.members,member),base.state)

    def max_text_replacement_size(self, entry):
        if not entry.envelope and entry.prefix == NAME:
            return OBJECT_SIZE
        return super().max_text_replacement_size(entry)

    def validate_text_replacement(self, entry, original, raw):
        if not entry.envelope and entry.prefix == NAME:
            coordinates(original)
            coordinates(raw)
        else:
            super().validate_text_replacement(entry, original, raw)
