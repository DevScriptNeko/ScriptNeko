# SPDX-License-Identifier: GPL-3.0-only
"""Native opaque JPEG edits for exact Analogue archive members."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
from struct import pack, unpack_from

from PIL import Image, ImageChops, ImageStat

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec, decode_png_rgba


CODEC_ID = 'vn_renpy_container:analogue-native-jpeg'
IMAGE_CONFIG = {'format': 'jpeg'}
META_LIMIT = 1024**2
ANALOGUE_SIZE_LIMIT = (2048, 2048, 2048**2)
IMAGE_LIMIT = 24 * 1024**2
SHA256_PATTERN = re.compile(r'[0-9a-f]{64}')


def require(condition, message):
    if not condition:
        raise GameAssetError('variant', message)


def header(raw):
    require(type(raw) is bytes and 4 <= len(raw) <= IMAGE_LIMIT and raw[:2] == b'\xff\xd8', 'Expected bounded JPEG pixels')
    cursor, metadata, coding = 2, [], []
    while cursor < len(raw) and cursor <= META_LIMIT:
        require(raw[cursor] == 0xff and cursor + 4 <= len(raw), 'Invalid JPEG header marker')
        start = cursor
        while cursor + 1 < len(raw) and raw[cursor + 1] == 0xff:
            cursor += 1
        marker = raw[cursor + 1]
        require(marker not in (0, 1, *range(0xd0, 0xda)) and cursor + 4 <= len(raw), 'Unexpected JPEG header marker')
        count, = unpack_from('>H', raw, cursor + 2)
        end = cursor + 2 + count
        require(2 <= count and end <= len(raw), 'Truncated JPEG header field')
        if marker == 0xda:
            return tuple(metadata), b'\xff\xd8' + b''.join(coding) + raw[start:]
        if 0xe0 <= marker <= 0xef or marker == 0xfe:
            metadata.append((marker, raw[cursor + 4:end]))
        else:
            coding.append(raw[start:end])
        cursor = end
    raise GameAssetError('variant', 'JPEG header exceeds its bounded metadata range')


@dataclass(frozen=True)
class Geometry:
    width: int
    height: int
    progressive: bool
    adobe_transform: int | None


def layout(raw, *, size_limit=ANALOGUE_SIZE_LIMIT):
    markers, _ = header(raw)
    with Image.open(BytesIO(raw)) as image:
        require(image.format == 'JPEG' and image.mode == 'RGB' and image.getexif().get(274) in (None, 1),
                'Expected a native RGB JPEG with ordinary orientation')
        width, height = image.size
        max_width, max_height, max_area = size_limit
        require(1 <= width <= max_width and 1 <= height <= max_height and width * height <= max_area, 'JPEG dimensions exceed the qualified edit envelope')
        require(image.info.get('adobe_transform') in (None, 0, 1), 'Unsupported native JPEG color transform')
        expected = tuple((0xfe if name == 'COM' else 0xe0 + int(name[3:]), raw)
                         for name, raw in image.applist)
        image.load()
        loaded = tuple((0xfe if name == 'COM' else 0xe0 + int(name[3:]), data)
                       for name, data in image.applist)
        require(expected == loaded == markers, 'Unexpected JPEG application metadata after the first scan')
        return Geometry(width, height, bool(image.info.get('progressive')), image.info.get('adobe_transform')), markers


def layout_pin(raw, *, size_limit=ANALOGUE_SIZE_LIMIT):
    geometry, metadata = layout(raw, size_limit=size_limit)
    transform = 255 if geometry.adobe_transform is None else geometry.adobe_transform
    fingerprint = sha256(pack('>HHBB', geometry.width, geometry.height, geometry.progressive, transform))
    for marker, data in metadata:
        fingerprint.update(pack('>BH', marker, len(data)) + data)
    return fingerprint.hexdigest()


def build(original, pixels, *, size_limit=ANALOGUE_SIZE_LIMIT):
    geometry, markers = layout(original, size_limit=size_limit)
    size = geometry.width, geometry.height
    with Image.frombytes('RGBA', size, pixels) as image, image.convert('RGB') as rgb:
        require(image.getextrema()[3] == (255, 255), 'JPEG replacement must remain fully opaque')
        output = BytesIO()
        rgb.save(output, format='JPEG', quality=100, subsampling=0, progressive=geometry.progressive,
                 keep_rgb=geometry.adobe_transform == 0)
        _, coding = header(output.getvalue())
        preamble = b''.join(pack('>BBH', 0xff, marker, len(data) + 2) + data for marker, data in markers)
        result = coding[:2] + preamble + coding[2:]
        require(layout(result, size_limit=size_limit) == (geometry, markers), 'JPEG rewrite changed the stock canvas, mode or metadata')
        with Image.open(BytesIO(result)) as fresh, ImageChops.difference(rgb, fresh) as difference:
            mean = max(ImageStat.Stat(difference).mean)
            require(mean <= 2.0, 'JPEG rewrite exceeds the qualified mean color error')
    return result


class AnalogueNativeJpeg(RasterImageCodec):
    """Explicitly lossy JPEG edits pinned by the profile to exact source slots."""

    def __init__(self):
        super().__init__(CODEC_ID)

    def validate_config(self, config):
        require(isinstance(config, Mapping) and set(config) == {'format', 'stock_sha256', 'layout_sha256'}
                and config['format'] == 'jpeg' and type(config['stock_sha256']) is str
                and SHA256_PATTERN.fullmatch(config['stock_sha256']) and type(config['layout_sha256']) is str
                and SHA256_PATTERN.fullmatch(config['layout_sha256']),
                'Select an exact title-specific JPEG variant')

    def decode(self, raw, config):
        self.validate_config(config)
        require(type(raw) is bytes and 4 <= len(raw) <= IMAGE_LIMIT
                and layout_pin(raw) == config['layout_sha256'],
                'JPEG slot does not match the approved native layout')
        return super().decode(raw, IMAGE_CONFIG)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and sha256(document.raw).hexdigest() == config['stock_sha256']
                and document == self.decode(document.raw, config),
                'JPEG export must retain its inspected snapshot')
        frame, = document.frames
        require(set(replacements) <= {frame.frame_id}, 'JPEG replacement must select its one native frame')
        if not replacements:
            return document.raw
        width, height, pixels = decode_png_rgba(replacements[frame.frame_id])
        require((width, height) == (frame.width, frame.height), 'JPEG replacement must retain its native dimensions')
        if pixels == decode_png_rgba(frame.png)[2]:
            return document.raw
        return build(document.raw, pixels)

