# SPDX-License-Identifier: GPL-3.0-only
"""Native opaque JPEG edits for pinned Ley-Line reward sheets.

Metadata handling adapted from ScriptNeko analogue_native_jpeg.py (GPL-3.0-only).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
from struct import pack, unpack_from

from PIL import Image, ImageChops, ImageStat

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec, decode_png_rgba


CODEC_ID = 'vn_ley_rank:jpeg'
IMAGE_CONFIG = {'format': 'jpeg'}
META_LIMIT = 1024**2
SIZE_LIMIT = (5016, 3541, 5016*3541)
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


def layout(raw, *, size_limit=SIZE_LIMIT):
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


def layout_pin(raw, *, size_limit=SIZE_LIMIT):
    geometry, metadata = layout(raw, size_limit=size_limit)
    transform = 255 if geometry.adobe_transform is None else geometry.adobe_transform
    fingerprint = sha256(pack('>HHBB', geometry.width, geometry.height, geometry.progressive, transform))
    for marker, data in metadata:
        fingerprint.update(pack('>BH', marker, len(data)) + data)
    return fingerprint.hexdigest()


def build(original, pixels, *, size_limit=SIZE_LIMIT):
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



class RewardJpeg(RasterImageCodec):
    """JPEG tile edits on pinned canvases, preserving original metadata."""

    def __init__(self):
        super().__init__(CODEC_ID)

    def validate_config(self, config):
        require(isinstance(config, Mapping) and set(config) == {'stock_sha256', 'layout_sha256'}
                and all(type(value) is str and SHA256_PATTERN.fullmatch(value) for value in config.values()),
                'Select the original JPEG slot and layout')

    def decode(self, raw, config):
        self.validate_config(config)
        require(layout_pin(raw) == config['layout_sha256'], 'Unexpected JPEG layout')
        return super().decode(raw, IMAGE_CONFIG)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and type(document.raw) is bytes
                and sha256(document.raw).hexdigest() == config['stock_sha256']
                and isinstance(replacements, Mapping), 'Expected original JPEG and tile mapping')
        original = document.raw
        checked = self.decode(original, config)
        require(document == checked, 'JPEG view changed outside the editor')
        frames = {f.frame_id: f for f in checked.frames}
        require(set(replacements) <= frames.keys(), 'Unknown JPEG tile')
        if not replacements:
            return original
        changed = False
        with Image.open(BytesIO(original)) as stored, stored.convert('RGBA') as canvas:
            for key, replacement in replacements.items():
                require(key in frames and type(replacement) is bytes, 'Invalid JPEG tile replacement')
                frame = frames[key]
                width, height, pixels = decode_png_rgba(replacement)
                require((width, height) == (frame.width, frame.height), 'Keep the original tile geometry')
                if pixels == decode_png_rgba(frame.png)[2]:
                    continue
                with Image.frombytes('RGBA', (width, height), pixels) as tile:
                    canvas.paste(tile, (frame.state['x'], frame.state['y']))
                changed = True
            return build(original, canvas.tobytes()) if changed else original


def setup(context):
    from .stored_ui import StoredUi
    context.register_image_codec(RewardJpeg())
    context.register_image_codec(StoredUi())
