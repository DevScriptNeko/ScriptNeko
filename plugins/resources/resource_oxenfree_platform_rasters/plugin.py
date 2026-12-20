# SPDX-License-Identifier: GPL-3.0-only
"""Private native writer for the three exact OXENFREE loose platform rasters."""

from collections.abc import Mapping
from io import BytesIO
from struct import unpack_from

from PIL import Image, ImageChops
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, RasterImageCodec, decode_png_rgba


PROVIDER = 'resource_oxenfree_platform_rasters'
_PNG = b'\x89PNG\r\n\x1a\n'
_JPEG = b'\xff\xd8'
_MAX_BYTES = 2 * 1024 * 1024
_LAYOUTS = {'SaveIcon.png': ('png', (228, 128)), 'SaveIconVita.png': ('png', (160, 90)),
            'PSP2SessionImage.jpg': ('jpeg', (457, 257))}
_RASTER = RasterImageCodec('resource_loose_raster:raster')


def _require(condition, explanation):
    if not condition:
        raise GameAssetError('nonrepresentable', explanation)


def _png_parts(raw):
    _require(raw.startswith(_PNG), 'Expected a native PNG')
    cursor = len(_PNG)
    parts = []
    while cursor < len(raw):
        _require(cursor + 12 <= len(raw), 'Truncated PNG chunk')
        size, kind = unpack_from('>I4s', raw, cursor)
        end = cursor + size + 12
        _require(end <= len(raw), 'PNG chunk extends beyond the source')
        parts.append((kind, raw[cursor:end]))
        cursor = end
    return parts


def _jpeg_prefix(raw):
    _require(raw.startswith(_JPEG), 'Expected a native JPEG')
    cursor = len(_JPEG)
    while raw[cursor:cursor + 1] == b'\xff' and cursor + 4 <= len(raw):
        marker = raw[cursor + 1]
        if not (0xe0 <= marker <= 0xef or marker == 0xfe):
            break
        size, = unpack_from('>H', raw, cursor + 2)
        _require(2 <= size <= len(raw) - cursor - 2, 'Invalid JPEG metadata extent')
        cursor += size + 2
    _require(cursor < len(raw), 'JPEG image body is missing')
    return cursor


def metadata(raw, kind):
    if kind == 'png':
        return tuple(part for tag, part in _png_parts(raw) if tag != b'IDAT')
    return raw[len(_JPEG):_jpeg_prefix(raw)]


def _rebuild_png(stock, generated):
    original = _png_parts(stock)
    revised = _png_parts(generated)
    stock_header = original[0][1]
    _require(original[0][0] == b'IHDR' and original[-1][0] == b'IEND'
             and stock_header == revised[0][1], 'Native fixed RGB PNG header was not preserved')
    data = b''.join(part for tag, part in revised if tag == b'IDAT')
    first = next((index for index, (tag, _) in enumerate(original) if tag == b'IDAT'), None)
    _require(bool(data) and first is not None, 'Expected native PNG image data')
    prefix = b''.join(part for _, part in original[:first])
    suffix = b''.join(part for tag, part in original[first:] if tag != b'IDAT')
    return _PNG + prefix + data + suffix


def rebuild(name, raw, target_png):
    """Keep the file format and original metadata. JPEG can quantize pixels."""
    _require(type(raw) is bytes and 0 < len(raw) <= _MAX_BYTES and type(name) is str and name in _LAYOUTS,
             'Only the three known OXENFREE loose platform images are supported')
    kind, size = _LAYOUTS[name]
    document = _RASTER.decode(raw, {'format': kind})
    frame, = document.frames
    width, height, target = decode_png_rgba(target_png)
    _require((frame.width, frame.height) == (width, height) == size
             and target[3::4] == b'\xff' * (width * height), 'The native image needs its original opaque canvas')
    if decode_png_rgba(frame.png)[2] == target:
        return raw

    with Image.frombytes('RGBA', size, target) as frame_rgba, frame_rgba.convert('RGB') as pixels, BytesIO() as output:
        if kind == 'png':
            pixels.save(output, format='PNG', compress_level=6)
            result = _rebuild_png(raw, output.getvalue())
        else:
            pixels.save(output, format='JPEG', quality=100, subsampling=0)
            encoded = output.getvalue()
            result = raw[:_jpeg_prefix(raw)] + encoded[_jpeg_prefix(encoded):]
        _require(len(result) <= _MAX_BYTES and metadata(result, kind) == metadata(raw, kind),
                 'Native image metadata changed during encoding')
        with Image.open(BytesIO(result)) as native:
            _require(native.mode == 'RGB' and native.size == size, 'Native color mode or geometry changed')
            with ImageChops.difference(pixels, native) as difference:
                maximum = max(channel[1] for channel in difference.getextrema())
            _require(maximum <= (5 if kind == 'jpeg' else 0), 'Native encoding changed RGB pixels beyond its bound')
    return result


class OxenfreePlatformRaster:
    codec_id = f'{PROVIDER}:exact-rgb-raster'
    version = '1.0.0'
    api_version = 1
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'name'}
                or type(config['name']) is not str or config['name'] not in _LAYOUTS):
            raise GameAssetError('config', 'Select a known loose OXENFREE platform image')

    def decode(self, raw, config):
        self.validate_config(config)
        _require(type(raw) is bytes and 0 < len(raw) <= _MAX_BYTES, 'Loose platform image exceeds its size bound')
        kind, size = _LAYOUTS[config['name']]
        source, = _RASTER.decode(raw, {'format': kind}).frames
        with Image.open(BytesIO(raw)) as file:
            _require(file.mode == 'RGB' and file.size == size, 'Unexpected native RGB canvas')
        frame = ImageFrame(source.frame_id, source.png, source.width, source.height)
        return ImageDocument(self.codec_id, raw, (frame,))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document != self.decode(document.raw, config):
            raise GameAssetError('contract', 'The original platform image snapshot is required')
        frame, = document.frames
        if not isinstance(replacements, Mapping) or set(replacements) - {frame.frame_id}:
            raise GameAssetError('contract', 'The replacement must target the original image frame')
        if frame.frame_id not in replacements:
            return document.raw
        return rebuild(config['name'], document.raw, replacements[frame.frame_id])


def setup(context):
    context.register_image_codec(OxenfreePlatformRaster())
