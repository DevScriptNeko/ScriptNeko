"""Native DXT1, DXT5 and fixed-mask DDS surfaces.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from io import BytesIO
from struct import Struct

from PIL import Image
from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_bc1_rgba, encode_bc1_indices,
                            decode_bc3_rgba, encode_bc3_palette_indices,
                            decode_png_rgba, encode_rgba_png)

ID = 'vn_zero_escape_cfsi:dds'
VARIANT = 'ztd-dds-v1'
HEADER = Struct('<31I')
MAX_PIXELS = 16 * 1024 * 1024
SINGLE_FRAME_PIXELS = 8_300_000
TILE = 2048
COMPRESSED = {b'DXT1': 8, b'DXT5': 16}
MASKS = {
    (0x41, 32, 0xff0000, 0xff00, 0xff, 0xff000000),
    (0x20001, 16, 0xff, 0, 0, 0xff00),
    (0x41, 16, 0xf00, 0xf0, 0xf, 0xf000),
    (0x40, 24, 0xff0000, 0xff00, 0xff, 0),
    (0x40, 16, 0xf800, 0x7e0, 0x1f, 0),
    (0x40, 32, 0xff0000, 0xff00, 0xff, 0),
    (0x41, 16, 0x7c00, 0x3e0, 0x1f, 0x8000),
    (0x20000, 8, 0xff, 0, 0, 0),
}


def fail(code, text):
    raise GameAssetError(code, text)


def layout(raw):
    if type(raw) is not bytes or len(raw) < 128 or raw[:4] != b'DDS ':
        fail('variant', 'Expected a native DDS texture')
    head = HEADER.unpack_from(raw, 4)
    length, _, height, width, _, depth, mip = head[:7]
    fields = head[19], *head[21:26]
    fourcc = raw[84:88]
    if (length != 124 or head[18] != 32 or depth or head[27]
            or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or width * height > MAX_PIXELS or mip not in (1, 4)):
        fail('variant', 'Unsupported DDS dimensions, flags or mip count')
    if fourcc in COMPRESSED:
        if fields != (4, 0, 0, 0, 0, 0):
            fail('variant', 'Unsupported compressed DDS masks')
        sizes = tuple(max(1, ((width >> i) + 3) // 4) * max(1, ((height >> i) + 3) // 4)
                      * COMPRESSED[fourcc] for i in range(mip))
    elif not any(fourcc) and mip == 1 and fields in MASKS:
        sizes = (width * height * (fields[1] // 8),)
    else:
        fail('variant', 'Unsupported DDS pixel encoding')
    if len(raw) != 128 + sum(sizes):
        fail('bounds', 'DDS payload does not match its layout')
    return width, height, fourcc, fields, sizes


def masks_info(masks):
    return tuple(((mask & -mask).bit_length() - 1, mask >> ((mask & -mask).bit_length() - 1))
                 if mask else (0, 0) for mask in masks)


def raw_pixels(data, fields):
    flags, bits, *masks = fields
    stride = bits // 8
    bands = masks_info(masks)
    result = bytearray()
    for start in range(0, len(data), stride):
        value = int.from_bytes(data[start:start + stride], 'little')
        channels = [(((value >> shift) & maximum) * 255 + maximum // 2) // maximum
                    if maximum else 0 for shift, maximum in bands]
        if flags & 0x20000:
            channels[1:3] = (channels[0], channels[0])
        if not masks[-1]:
            channels[3] = 255
        result.extend(channels)
    return bytes(result)


def raw_payload(original, pixels, fields):
    flags, bits, *masks = fields
    stride = bits // 8
    bands = masks_info(masks)
    result = bytearray()
    mask = sum(masks)
    for start in range(0, len(pixels), 4):
        r, g, b, a = pixels[start:start + 4]
        if (not masks[-1] and a != 255) or (flags & 0x20000 and (r != g or r != b)):
            fail('color', 'This DDS texture requires native grayscale or opaque pixels')
        value = sum(((channel * maximum + 127) // 255) << shift
                    for channel, (shift, maximum) in zip((r, g, b, a), bands))
        offset = start // 4 * stride
        original_bits = int.from_bytes(original[offset:offset + stride], 'little')
        result.extend((value | (original_bits & ~mask)).to_bytes(stride, 'little'))
    return bytes(result)


def compressed_pixels(payload, width, height, fourcc):
    if fourcc == b'DXT5':
        return decode_bc3_rgba(payload, width, height)
    return decode_bc1_rgba(payload, width, height)


def new_mips(image, fourcc, sizes):
    for level, size in enumerate(sizes[1:], 1):
        dimensions = max(1, image.width >> level), max(1, image.height >> level)
        with image.resize(dimensions, Image.Resampling.NEAREST) as mip, BytesIO() as output:
            mip.save(output, format='DDS', pixel_format=fourcc.decode('ascii'))
            payload = output.getvalue()[128:]
        if len(payload) != size:
            fail('image', 'DDS encoder returned an invalid mip level')
        yield payload


def frame_tiles(width, height):
    if width * height <= SINGLE_FRAME_PIXELS:
        return (('image', (0, 0, width, height)),)
    return tuple((f'tile-{x}-{y}', (x, y, min(x + TILE, width), min(y + TILE, height)))
                 for y in range(0, height, TILE) for x in range(0, width, TILE))


def png_frames(pixels, width, height):
    frames = []
    with Image.frombytes('RGBA', (width, height), pixels) as image:
        for key, box in frame_tiles(width, height):
            with image.crop(box) as view:
                png = encode_rgba_png(view.width, view.height, view.tobytes())
                frames.append(ImageFrame(key, png, view.width, view.height))
    return tuple(frames)


def replacement_pixels(frames, replacements, width, height):
    with Image.new('RGBA', (width, height)) as merged:
        for frame, (key, box) in zip(frames, frame_tiles(width, height), strict=True):
            w, h, pixels = decode_png_rgba(replacements.get(key, frame.png))
            if (w, h) != (frame.width, frame.height):
                fail('bounds', 'DDS replacement must retain its native frame dimensions')
            with Image.frombytes('RGBA', (w, h), pixels) as tile:
                merged.paste(tile, box[:2])
        return merged.tobytes()


class ZtdDds:
    codec_id = ID
    version = '1.0.0'
    api_version = 1
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit ZTD DDS variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, fourcc, fields, sizes = layout(raw)
        if fourcc in COMPRESSED:
            pixels = compressed_pixels(raw[128:128 + sizes[0]], width, height, fourcc)
        else:
            pixels = raw_pixels(raw[128:], fields)
        return ImageDocument(ID, raw, png_frames(pixels, width, height))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('contract', 'Expected a decoded DDS texture and replacement mapping')
        width, height, fourcc, fields, sizes = layout(document.raw)
        before = self.decode(document.raw, config)
        originals = {frame.frame_id: frame.png for frame in before.frames}
        if before != document or set(replacements) - set(originals):
            fail('snapshot', 'DDS texture differs from its inspected projection')
        if all(raw == originals[key] for key, raw in replacements.items()):
            return before.raw
        pixels = replacement_pixels(before.frames, replacements, width, height)
        if fourcc in COMPRESSED:
            current = before.raw[128:128 + sizes[0]]
            encode = encode_bc1_indices if fourcc == b'DXT1' else encode_bc3_palette_indices
            payload = encode(current, width, height, pixels)
            with Image.frombytes('RGBA', (width, height), pixels) as image:
                result = before.raw[:128] + payload + b''.join(new_mips(image, fourcc, sizes))
        else:
            result = before.raw[:128] + raw_payload(before.raw[128:], pixels, fields)
        if self.decode(result, config).frames != png_frames(pixels, width, height):
            fail('representability', 'DDS pixel masks cannot represent the exact requested pixels')
        return result
