"""Native linear and indexed HGTC textures for the qualified Windows HuneX layouts.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from struct import Struct

from PIL import Image
from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                             decode_png_rgba, encode_rgba_png)

ID = 'vn_hunex_pc:hgtc-bgra'
VARIANT = 'hgtc-pc-bgra-v1'
ROW = Struct('<8I')
U32 = Struct('<I')
MAX_PIXELS = 8_300_000
MAX_FRAMES = 256
MAX_NATIVE = 64 * 1024 * 1024
PIXEL_BYTES = {0x04: 4, 0x05: 4, 0x84: 4, 0x85: 4, 0x08: 3, 0x20: 1, 0x21: 1}


def fail(code, message):
    raise GameAssetError(code, message)


def layout(header, actual_size):
    if (type(header) is not bytes or len(header) < 32 or actual_size > MAX_NATIVE
            or header[:8] != b'HGTC\0\0\x01\0'):
        fail('variant', 'Expected a bounded PC HGTC texture')
    count, = U32.unpack_from(header, 8)
    data_start = 32 + count * ROW.size
    if not 1 <= count <= MAX_FRAMES or len(header) < data_start:
        fail('bounds', 'Invalid HGTC texture frame table')
    frames, palettes = [], set()
    for index in range(count):
        _, dimensions, display, flags, auxiliary, offset, _, _ = ROW.unpack_from(header, 32 + index * ROW.size)
        width, height = dimensions & 65535, dimensions >> 16
        dw, dh = display & 65535, display >> 16
        stride = PIXEL_BYTES.get(flags >> 24, 0)
        end = offset + width * height * stride
        if (flags & 0xFFFFFF or not stride or not 1 <= dw <= width <= 8192
                or not 1 <= dh <= height <= 8192 or width * height > MAX_PIXELS
                or not data_start <= offset < end <= actual_size):
            fail('variant', 'HGTC frame is outside the qualified PC texture layouts')
        if stride == 1:
            if not data_start <= auxiliary <= actual_size - 1024:
                fail('bounds', 'HGTC native palette extends outside its texture')
            palettes.add((auxiliary, auxiliary + 1024))
        elif auxiliary:
            fail('variant', 'HGTC direct color frame has an unexpected auxiliary payload')
        frames.append((offset, end, width, height, stride, auxiliary))
    ordered = sorted([*(row[:2] for row in frames), *palettes])
    if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
        fail('bounds', 'HGTC frame payload ranges overlap')
    return tuple(frames)


def indexed_edit(pixels, colors, original_palette, original_indexes):
    original = tuple(original_palette[i:i + 4] for i in range(0, 1024, 4))
    positions = {}
    for index, color in enumerate(original):
        positions.setdefault(color, index)
    retained = {i for i, color in enumerate(original) if color in colors}
    pending = colors - positions.keys()
    if len(pending) > 256 - len(retained):
        # Consolidate duplicate entries only when a new color needs their space.
        retained = {positions[color] for color in colors if color in positions}
    free = iter(i for i in range(256) if i not in retained)
    palette = bytearray(original_palette)
    for color in sorted(pending):
        index = next(free)
        positions[color] = index
        palette[index * 4:index * 4 + 4] = color
    indexes = bytearray(len(original_indexes))
    for i, old in enumerate(original_indexes):
        color = pixels[4 * i:4 * i + 4]
        indexes[i] = old if old in retained and original[old] == color else positions[color]
    return bytes(palette), bytes(indexes)


class HgtcBgra:
    api_version = 1
    version = '1.0.0'
    codec_id = ID
    can_write = True
    parallel_decode = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit PC BGRA HGTC variant')

    def decode(self, raw, config):
        self.validate_config(config)
        frames = []
        for index, (offset, end, width, height, stride, auxiliary) in enumerate(layout(raw, len(raw))):
            payload = raw[offset:end]
            if stride == 1:
                with Image.frombytes('P', (width, height), payload) as image:
                    image.putpalette(raw[auxiliary:auxiliary + 1024], 'BGRA')
                    pixels = image.convert('RGBA').tobytes()
            else:
                mode = 'RGBA' if stride == 4 else 'RGB'
                with Image.frombytes(mode, (width, height), payload, 'raw', 'BGRA' if stride == 4 else 'RGB') as image:
                    pixels = image.convert('RGBA').tobytes()
            png = encode_rgba_png(width, height, pixels)
            frames.append(ImageFrame(f'texture-{index:02d}', png, width, height))
        return ImageDocument(ID, raw, tuple(frames))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('contract', 'Expected an inspected HGTC texture and replacement mapping')
        before = self.decode(document.raw, config)
        original = {frame.frame_id: frame.png for frame in before.frames}
        if document != before or set(replacements) - set(original):
            fail('snapshot', 'HGTC document differs from its inspected projection')
        edits = {key: value for key, value in replacements.items() if original[key] != value}
        if not edits:
            return before.raw
        result = bytearray(before.raw)
        layouts = layout(before.raw, len(before.raw))
        for frame, (offset, end, width, height, stride, auxiliary) in zip(before.frames, layouts, strict=True):
            if frame.frame_id not in edits:
                continue
            w, h, pixels = decode_png_rgba(edits[frame.frame_id])
            if (w, h) != (width, height):
                fail('bounds', 'HGTC replacement must preserve native dimensions')
            with Image.frombytes('RGBA', (width, height), pixels) as image:
                if stride == 4:
                    result[offset:end] = image.tobytes('raw', 'BGRA')
                elif stride == 3:
                    if image.getchannel('A').getextrema() != (255, 255):
                        fail('palette', 'Opaque HGTC texture cannot represent transparency')
                    result[offset:end] = image.convert('RGB').tobytes()
                else:
                    if sum(row[-1] == auxiliary for row in layouts) != 1:
                        fail('palette', 'Shared HGTC palettes cannot be edited independently')
                    bgra = image.tobytes('raw', 'BGRA')
                    palette = image.getcolors(256)
                    if palette is None:
                        fail('palette', 'Indexed HGTC texture supports up to 256 distinct RGBA colors')
                    colors = {bytes((b, g, r, a)) for _, (r, g, b, a) in palette}
                    entries, indexes = indexed_edit(bgra, colors, before.raw[auxiliary:auxiliary + 1024],
                                                    before.raw[offset:end])
                    result[auxiliary:auxiliary + 1024] = entries
                    result[offset:end] = indexes
        return bytes(result)
