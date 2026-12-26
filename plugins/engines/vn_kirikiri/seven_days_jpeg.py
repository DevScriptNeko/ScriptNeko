# SPDX-License-Identifier: GPL-3.0-only
"""Metadata-preserving JPEG edits for qualified native XP3 members."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
from struct import pack, unpack_from

from PIL import Image, ImageChops, ImageStat

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec, decode_png_rgba

from . import marco_ui, nora_atlas


CODEC_ID = 'vn_kirikiri:seven-days-jpeg-metadata'
IMAGE_CONFIG = {'format': 'jpeg'}
MARCO_CONFIG = {'format': 'jpeg', 'variant': 'marco-metadata-v1'}
KAG_CONFIG = {'format': 'jpeg', 'variant': 'kag-native-jpeg-v1'}
META_LIMIT = 1024**2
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
    mode: str = 'RGB'


def layout(raw, *, marco=False, kag=False):
    markers, _ = header(raw)
    with Image.open(BytesIO(raw)) as image:
        require(image.format == 'JPEG' and (image.mode == 'RGB' or kag and image.mode == 'L')
                and image.getexif().get(274) in (None, 1), 'Expected a supported JPEG with ordinary orientation')
        width, height = image.size
        # The pinned 12000-pixel Nora scroll has a separate block-preserving writer.
        bounded = (1 <= width <= 3840 and 1 <= height <= 8192 and width * height <= 8_300_000
                   if marco else 1 <= width <= 2048 and 1 <= height <= 2048)
        if kag:
            bounded = bounded or (image.mode == 'RGB' and (width, height) in ((4480, 178), (640, 2477)))
        require(bounded, 'JPEG dimensions exceed the qualified edit envelope')
        require(image.info.get('adobe_transform') in (None, 0, 1), 'Unsupported native JPEG color transform')
        expected = tuple((0xfe if name == 'COM' else 0xe0 + int(name[3:]), raw)
                         for name, raw in image.applist)
        require(expected == markers, 'Unexpected JPEG application metadata after the first scan')
        image.load()
        final = tuple((0xfe if name == 'COM' else 0xe0 + int(name[3:]), raw)
                      for name, raw in image.applist)
        require(final == markers, 'Unexpected JPEG application metadata after decoding')
        return Geometry(width, height, bool(image.info.get('progressive')),
                        image.info.get('adobe_transform'), image.mode), markers


def layout_pin(raw):
    geometry, metadata = layout(raw)
    transform = 255 if geometry.adobe_transform is None else geometry.adobe_transform
    fingerprint = sha256(pack('>HHBB', geometry.width, geometry.height, geometry.progressive, transform))
    for marker, payload in metadata:
        fingerprint.update(pack('>BH', marker, len(payload)) + payload)
    return fingerprint.hexdigest()


def build(original, pixels, *, marco=False, kag=False):
    geometry, markers = layout(original, marco=marco, kag=kag)
    size = geometry.width, geometry.height
    with Image.frombytes('RGBA', size, pixels) as image, image.convert(geometry.mode) as native:
        require(image.getextrema()[3] == (255, 255), 'JPEG replacement must remain fully opaque')
        if geometry.mode == 'L':
            with native.convert('RGBA') as opaque:
                require(opaque.tobytes() == pixels, 'Grayscale JPEG replacements must retain equal RGB channels')
        output = BytesIO()
        native.save(output, format='JPEG', quality=100, subsampling=0, progressive=geometry.progressive,
                    keep_rgb=geometry.mode == 'RGB' and geometry.adobe_transform == 0)
        _, coding = header(output.getvalue())
        preamble = b''.join(pack('>BBH', 0xff, marker, len(data) + 2) + data for marker, data in markers)
        result = coding[:2] + preamble + coding[2:]
        require(layout(result, marco=marco, kag=kag) == (geometry, markers),
                'JPEG rewrite changed the stock canvas, mode or metadata')
        with Image.open(BytesIO(result)) as fresh, ImageChops.difference(native, fresh) as difference:
            mean = max(ImageStat.Stat(difference).mean)
            require(mean <= 2.0, 'JPEG rewrite exceeds the qualified mean color error')
    return result


class SevenDaysJpeg(RasterImageCodec):
    """Explicitly lossy JPEG edits pinned by the profile to exact source slots."""

    def __init__(self):
        super().__init__(CODEC_ID)

    @staticmethod
    def stock_config(raw):
        """Create a single native slot pin only after strict header and pixel validation."""
        try:
            return dict(format='jpeg', stock_sha256=sha256(raw).hexdigest(), layout_sha256=layout_pin(raw))
        except (OSError, ValueError, IndexError, Image.DecompressionBombError) as error:
            raise GameAssetError('variant', 'Invalid native JPEG header or pixels') from error

    @staticmethod
    def nora_atlas_config(raw):
        require(nora_atlas.is_stock(raw), 'Expected the reviewed Nora scroll')
        return dict(nora_atlas.CONFIG)

    @staticmethod
    def marco_ui_config(raw):
        if nora_atlas.is_stock(raw):
            return dict(nora_atlas.CONFIG)
        if marco_ui.stock_thumb(raw):
            return dict(marco_ui.THUMB)
        return dict(MARCO_CONFIG)

    def validate_config(self, config):
        if isinstance(config, Mapping) and config.get('variant') in (nora_atlas.VARIANT, nora_atlas.LOCAL):
            return nora_atlas.validate_config(config)
        if isinstance(config, Mapping) and dict(config) in (MARCO_CONFIG, KAG_CONFIG, marco_ui.THUMB):
            return
        require(isinstance(config, Mapping) and set(config) == {'format', 'stock_sha256', 'layout_sha256'}
                and config['format'] == 'jpeg' and type(config['stock_sha256']) is str
                and SHA256_PATTERN.fullmatch(config['stock_sha256']) and type(config['layout_sha256']) is str
                and SHA256_PATTERN.fullmatch(config['layout_sha256']),
                'Select an exact title-specific JPEG variant')

    def decode(self, raw, config):
        self.validate_config(config)
        if config.get('variant') in (nora_atlas.VARIANT, nora_atlas.LOCAL):
            return nora_atlas.decode(self, raw, config)
        if dict(config) == marco_ui.THUMB:
            return marco_ui.thumb_document(self.codec_id, raw)
        if dict(config) in (MARCO_CONFIG, KAG_CONFIG):
            # The XP3 source is pinned by the archive reader. The rebuilt
            # member must keep the original marker list and geometry.
            try:
                layout(raw, marco=dict(config) == MARCO_CONFIG, kag=dict(config) == KAG_CONFIG)
            except (OSError, ValueError, IndexError, Image.DecompressionBombError) as error:
                raise GameAssetError('variant', 'Invalid native JPEG header or pixels') from error
            result = super().decode(raw, IMAGE_CONFIG)
            require(len(result.frames) == 1, 'Expected one native JPEG frame')
            return result
        require(type(raw) is bytes and 4 <= len(raw) <= IMAGE_LIMIT
                and layout_pin(raw) == config['layout_sha256'],
                'JPEG slot does not match the approved native layout')
        return super().decode(raw, IMAGE_CONFIG)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if config.get('variant') in (nora_atlas.VARIANT, nora_atlas.LOCAL):
            return nora_atlas.encode(self, document, replacements, config)
        if dict(config) == marco_ui.THUMB:
            return marco_ui.write_thumb(self.codec_id, document, replacements)
        marco = dict(config) == MARCO_CONFIG
        kag = dict(config) == KAG_CONFIG
        require(type(document) is ImageDocument and (marco or kag or sha256(document.raw).hexdigest() == config['stock_sha256'])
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
        return build(document.raw, pixels, marco=marco, kag=kag)
