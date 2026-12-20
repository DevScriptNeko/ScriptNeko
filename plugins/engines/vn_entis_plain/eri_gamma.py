# SPDX-License-Identifier: GPL-3.0-only
"""Standalone lossless Entis ERI, bounded RLE-gamma raster variant."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .eri_huffman import Coefficients as Huffman

CONFIG = {'variant': 'entis-eri-lossless-gamma-still-v1'}
ID = 'vn_entis_plain:eri-gamma'
STILL = 'vn_entis_plain:eri-lossless'
STILL_CONFIG = {'variant': 'entis-eri-lossless-gamma-huffman-still-v1'}
LIMIT = 128 * 1024**2
PIXEL_LIMIT = 16000000
SECTION = Struct('<8sQ')
IMAGE = Struct('<IiiIiiIiiQQiiii')
U64 = Struct('<Q')
COLOR_BASE = {5: (0, (1,)), 6: (0, (2,)), 7: (0, (1, 2)), 9: (1, (0,)),
              10: (1, (2,)), 11: (1, (0, 2)), 13: (2, (0,)), 14: (2, (1,)),
              15: (2, (0, 1))}


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    top_down: bool
    channels: int
    block: int
    stream: int
    frame: int
    info_pos: int
    coding: int


def envelope(raw, *, huffman=False, pixel_limit=PIXEL_LIMIT, allow_reference=False):
    if (type(raw) is not bytes or not 144 <= len(raw) <= LIMIT
            or raw[:8] != b'Entis\x1a\0\0' or U64.unpack_from(raw, 56)[0] != len(raw) - 64):
        fail('layout', 'ERI requires the qualified Entis image envelope')
    label, header_size = SECTION.unpack_from(raw, 64)
    stream = 80 + header_size
    if label != b'Header  ' or stream + 36 > len(raw):
        fail('layout', 'ERI header exceeds its native bounds')
    pos, meta, info_pos, frame_count = 80, None, None, None
    while pos < stream:
        if pos + 16 > stream:
            fail('layout', 'ERI header field is truncated')
        label, size = SECTION.unpack_from(raw, pos)
        begin = pos + 16
        pos = begin + size
        if pos > stream:
            fail('layout', 'ERI header field exceeds the header')
        if label == b'ImageInf':
            if meta is not None or size != IMAGE.size:
                fail('layout', 'ERI requires the explicit ImageInf field')
            meta = IMAGE.unpack_from(raw, begin)
            info_pos = begin
        elif label == b'FileHdr ':
            if size != 20 or frame_count is not None:
                fail('layout', 'ERI requires the explicit FileHdr field')
            frame_count = int.from_bytes(raw[begin + 12:begin + 16], 'little')
        elif label == b'descript':
            description = raw[begin:pos]
            if not allow_reference and (b'reference-file' in description
                    or 'reference-file'.encode('utf-16le') in description):
                fail('variant', 'ERI linked images are outside this codec')
        elif label != b'Sequence':
            fail('variant', 'ERI header contains an unqualified section')
    if meta is None or frame_count != 1:
        fail('variant', 'ERI codec requires one standalone image frame')
    version, transform, coding, mode, w, h, bpp, _, _, _, _, degree, lap, frame_transform, frame_degree = meta
    channels = {(2, 8): 1, (1, 24): 3, (1, 32): 3, (0x04000001, 32): 4}.get((mode, bpp))
    allowed = ((0x00020100, -1), (0x00020200, -4)) if huffman else ((0x00020100, -1),)
    if ((version, coding) not in allowed or transform != 0x03020000 or channels is None
            or not 1 <= w <= 8192 or not 1 <= abs(h) <= 8192 or w * abs(h) > pixel_limit
            or not 1 <= degree <= 5 or lap or frame_transform or frame_degree):
        fail('variant', 'ERI requires a qualified lossless geometry and channel layout')
    stream_label, stream_size = SECTION.unpack_from(raw, stream)
    frame = stream + 16
    frame_label, frame_size = SECTION.unpack_from(raw, frame)
    encoding = b'\1\0\0\0' if coding == -1 else b'\x08\0\0\x08'
    if (stream_label != b'Stream  ' or stream_size != len(raw) - frame or frame_label != b'ImageFrm'
            or frame_size != len(raw) - frame - 16 or raw[frame + 16:frame + 20] != encoding):
        fail('variant', 'ERI stream is not a single witnessed lossless frame')
    return Layout(w, abs(h), h < 0, channels, 1 << degree, stream, frame, info_pos, coding)


class Bits:
    def __init__(self, data):
        self.data = data
        self.position = 0

    def take(self, n=1):
        position = self.position
        if position + n > len(self.data) * 8:
            fail('truncated', 'ERI gamma stream ended before its declared block')
        self.position += n
        if n == 1:
            return (self.data[position >> 3] >> (7 - (position & 7))) & 1
        byte, bit = divmod(position, 8)
        word = (self.data[byte] << 8) | (self.data[byte + 1] if byte + 1 < len(self.data) else 0)
        return (word >> (16 - bit - n)) & ((1 << n) - 1)

    def gamma(self, maximum):
        value = 1
        while self.take():
            value = value * 2 + self.take()
            if value > maximum:
                fail('layout', 'ERI gamma symbol exceeds its native bound')
        return value


class Wire:
    def __init__(self):
        self.output = bytearray()
        self.pending = 0
        self.width = 0

    def put(self, value, width=1):
        self.pending = (self.pending << width) | value
        self.width += width
        while self.width >= 8:
            self.width -= 8
            self.output.append(self.pending >> self.width)
            self.pending &= (1 << self.width) - 1

    def gamma(self, value):
        for shift in range(value.bit_length() - 2, -1, -1):
            self.put(2 | ((value >> shift) & 1), 2)
        self.put(0)

    def finish(self):
        if self.width:
            self.output.append(self.pending << (8 - self.width))
        return bytes(self.output)


def coefficients(bits, count):
    positive = bits.take()
    result = bytearray()
    while len(result) < count:
        run = bits.gamma(count - len(result))
        if positive:
            for _ in range(run):
                sign = bits.take()
                value = bits.gamma(128)
                result.append((-value if sign else value) & 255)
        else:
            result.extend(bytes(run))
        positive ^= 1
    return result


def write_coefficients(wire, raw):
    previous = bool(raw[0])
    wire.put(previous)
    start = 0
    while start < len(raw):
        stop = start + 1
        while stop < len(raw) and bool(raw[stop]) == previous:
            stop += 1
        wire.gamma(stop - start)
        if previous:
            for value in raw[start:stop]:
                negative = value >= 128
                wire.put(negative)
                wire.gamma(256 - value if negative else value)
        start, previous = stop, not previous


def arrange(values, block, channels, mode):
    if not mode:
        return values
    area = block * block
    output = bytearray(len(values))
    if mode == 1:
        for c in range(channels):
            for x in range(block):
                for y in range(block):
                    output[c * area + y * block + x] = values[c * area + x * block + y]
    else:
        for y in range(block):
            for x in range(block):
                pixel = y * block + x
                destination = pixel if mode == 2 else x * block + y
                for c in range(channels):
                    output[c * area + destination] = values[pixel * channels + c]
    return output


def decoded_pixels(raw, info):
    w, h, channels, block = info.width, info.height, info.channels, info.block
    extent = ((w + block - 1) // block) * block
    area = block * block
    previous = [bytearray(extent) for _ in range(channels)]
    planes = [bytearray(w * h) for _ in range(channels)]
    bits = Bits(memoryview(raw)[info.frame + 20:])
    if bits.take():
        fail('layout', 'ERI lossless frame start marker is invalid')
    entropy = Huffman(bits, extent * ((h + block - 1) // block * block) * channels) if info.coding == -4 else None
    for y in range(0, h, block):
        left = [bytearray(block) for _ in range(channels)]
        visible_rows = min(block, h - y)
        for x in range(0, w, block):
            if entropy is None:
                color = bits.take(4) if channels >= 3 else 0
                operation = 0xc0 | color
                values = coefficients(bits, area * channels)
            else:
                operation = entropy.operation() if channels >= 3 else 0xc0
                color = operation & 15
                values = arrange(entropy.read(area * channels), block, channels, (operation >> 4) & 3)
            if color in COLOR_BASE:
                base, targets = COLOR_BASE[color]
                for c in targets:
                    for i in range(area):
                        dest = c * area + i
                        values[dest] = (values[dest] + values[base * area + i]) & 255
            visible_columns = min(block, w - x)
            horizontal_predictor = operation & 0x40
            for c in range(channels):
                last_row, last_column, output = previous[c], left[c], planes[c]
                for dy in range(block):
                    row = y + dy
                    out = (row if info.top_down else h - row - 1) * w + x
                    src = c * area + dy * block
                    if operation:
                        if horizontal_predictor:
                            horizontal = last_column[dy]
                            for dx in range(block):
                                horizontal = (horizontal + values[src + dx]) & 255
                                col = x + dx
                                last_row[col] = (horizontal + last_row[col]) & 255
                        else:
                            for dx in range(block):
                                col = x + dx
                                last_row[col] = (values[src + dx] + last_row[col]) & 255
                            horizontal = values[src + block - 1]
                        last_column[dy] = horizontal
                        if dy < visible_rows:
                            output[out:out + visible_columns] = last_row[x:x + visible_columns]
                    elif dy < visible_rows:
                        output[out:out + visible_columns] = values[src:src + visible_columns]
    if (entropy is not None and entropy.run) or len(bits.data) * 8 - bits.position > 31:
        fail('layout', 'ERI lossless frame has unsupported trailing payload')
    rgba = bytearray(w * h * 4)
    if channels == 1:
        rgba[::4] = rgba[1::4] = rgba[2::4] = planes[0]
    else:
        rgba[::4], rgba[1::4], rgba[2::4] = planes[2], planes[1], planes[0]
    rgba[3::4] = planes[3] if channels == 4 else b'\xff' * (w * h)
    return bytes(rgba)


def encoded_pixels(raw, info, rgba, *, pixel_limit=PIXEL_LIMIT, allow_reference=False):
    w, h, channels, block = info.width, info.height, info.channels, info.block
    source = [rgba[2::4], rgba[1::4], rgba[::4], rgba[3::4]]
    if channels == 1 and (source[0] != source[1] or source[1] != source[2]):
        fail('nonrepresentable', 'ERI grayscale replacements require equal RGB channels')
    if channels < 4 and source[3] != b'\xff' * (w * h):
        fail('nonrepresentable', 'ERI replacement cannot introduce transparency')
    extent = ((w + block - 1) // block) * block
    area = block * block
    previous = [bytearray(extent) for _ in range(channels)]
    wire = Wire()
    wire.put(0)
    for y in range(0, h, block):
        left = [bytearray(block) for _ in range(channels)]
        for x in range(0, w, block):
            if channels >= 3:
                wire.put(0, 4)
            values = bytearray(area * channels)
            for c in range(channels):
                last_row, last_column, pixels = previous[c], left[c], source[c]
                for dy in range(block):
                    horizontal = last_column[dy]
                    row = y + dy
                    pos = (row if info.top_down else h - row - 1) * w + x
                    dst = c * area + dy * block
                    for dx in range(block):
                        col = x + dx
                        pixel = pixels[pos + dx] if row < h and col < w else 0
                        difference = (pixel - last_row[col]) & 255
                        last_row[col] = pixel
                        values[dst + dx] = (difference - horizontal) & 255
                        horizontal = difference
                    last_column[dy] = horizontal
            write_coefficients(wire, values)
    frame_data = b'\1\0\0\0' + wire.finish()
    prefix = bytearray(raw[:info.frame + 16])
    U64.pack_into(prefix, info.frame + 8, len(frame_data))
    U64.pack_into(prefix, info.stream + 8, 16 + len(frame_data))
    U64.pack_into(prefix, 56, len(prefix) + len(frame_data) - 64)
    if info.coding != -1:
        prefix[info.info_pos:info.info_pos + 4] = b'\x00\x01\x02\x00'
        prefix[info.info_pos + 8:info.info_pos + 12] = b'\xff' * 4
    result = bytes(prefix) + frame_data
    fresh = replace(info, coding=-1)
    if (envelope(result, pixel_limit=pixel_limit, allow_reference=allow_reference) != fresh
            or decoded_pixels(result, fresh) != rgba):
        fail('verify', 'ERI reconstructed pixels or geometry differ')
    return result


class EriGamma:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True
    config = CONFIG
    huffman = False

    def validate_config(self, value):
        if not isinstance(value, Mapping) or dict(value) != self.config:
            fail('config', 'Select the qualified lossless ERI still image')

    def decode(self, raw, config):
        self.validate_config(config)
        info = envelope(raw, huffman=self.huffman)
        rgba = decoded_pixels(raw, info)
        frame = ImageFrame('image', encode_rgba_png(info.width, info.height, rgba), info.width, info.height)
        return ImageDocument(self.codec_id, raw, (frame,), info)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('snapshot', 'ERI rebuild requires an image snapshot and replacement mapping')
        baseline = self.decode(document.raw, config)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'ERI image snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {'image'}:
            fail('key', 'ERI replacement references an unknown image')
        if not changes:
            return baseline.raw
        w, h, rgba = decode_png_rgba(changes['image'])
        info = baseline.state
        if (w, h) != (info.width, info.height):
            fail('geometry', 'ERI replacement must keep the native dimensions')
        if rgba == decode_png_rgba(baseline.frames[0].png)[2]:
            return baseline.raw
        return encoded_pixels(baseline.raw, info, rgba)


class EriLossless(EriGamma):
    codec_id = STILL
    config = STILL_CONFIG
    huffman = True
