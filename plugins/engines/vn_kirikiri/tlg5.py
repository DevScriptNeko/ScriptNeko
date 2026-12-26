"""Bounded four-channel TLG5 and TLG0 straight-alpha images.

Layout reference: https://github.com/krkrz/krkrz/blob/master/visual/LoadTLG.cpp
Compositing reference: https://wamsoft.github.io/krkrz_dev/en/guide/TPC/
SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

ID = 'vn_kirikiri:tlg5-rgba'
VARIANT = 'tlg5-four-channel-straight-alpha-v1'
ADDITIVE_ID = 'vn_kirikiri:tlg5-opaque-additive'
ADDITIVE_VARIANT = 'tlg5-sds-rgb-addalpha-opaque-v1'
OPAQUE_VARIANT = 'tlg5-sds-rgb-opaque-v1'
OPAQUE = b'tags' + struct.pack('<I', 16) + b'4:mode=6:opaque,'
NORA_VARIANT = 'nora-tlg6-local-rgba-v1'
RAW = b'TLG5.0\x00raw\x1a'
WRAPPED = b'TLG0.0\x00sds\x1a'
ALPHA = b'tags' + struct.pack('<I', 15) + b'4:mode=5:alpha,'
ADDALPHA = b'tags' + struct.pack('<I', 18) + b'4:mode=8:addalpha,'
MAX_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 4 * 1024 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True, slots=True)
class Native:
    width: int
    height: int
    rows_per_block: int
    wrapped: bool
    pixels: bytes
    channels: int = 4


class Reader:
    def __init__(self, raw):
        self.raw = raw
        self.offset = 0

    def take(self, size):
        start = self.offset
        if not 0 <= size <= len(self.raw) - start:
            fail('bounds', 'Truncated TLG image or block')
        self.offset += size
        return self.raw[start:self.offset]

    def integer(self):
        return int.from_bytes(self.take(4), 'little')

    def byte(self):
        return self.take(1)[0]

    @property
    def done(self):
        return self.offset == len(self.raw)


class Slide:
    def __init__(self):
        # A linear history avoids per-byte ring updates. Trim whole rings
        # between channels so every buffer position keeps its native index.
        self.history = bytearray(4096)

    def expand(self, raw, expected):
        buf = self.history
        start = len(buf)
        limit = start + expected
        size = len(raw)
        pos = 0
        while pos < size:
            control = raw[pos]
            pos += 1
            if pos == size:
                fail('slide', 'TLG channel ends before its first token')
            if control == 0:
                literals = min(8, size - pos)
                if len(buf) + literals > limit:
                    fail('slide', 'TLG channel expands beyond its declared geometry')
                buf.extend(raw[pos:pos + literals])
                pos += literals
                continue
            for mask in (1, 2, 4, 8, 16, 32, 64, 128):
                if pos == size:
                    break
                if control & mask:
                    if pos + 2 > size:
                        fail('bounds', 'Truncated TLG image or block')
                    lo, hi = raw[pos], raw[pos + 1]
                    pos += 2
                    index = lo | ((hi & 15) << 8)
                    count = (hi >> 4) + 3
                    if count == 18:
                        if pos == size:
                            fail('bounds', 'Truncated TLG image or block')
                        count += raw[pos]
                        pos += 1
                    if len(buf) + count > limit:
                        fail('slide', 'TLG channel expands beyond its declared geometry')
                    distance = ((len(buf) - index) & 4095) or 4096
                    if count <= distance:
                        src = len(buf) - distance
                        buf.extend(buf[src:src + count])
                    else:
                        # Overlap repeats the already available prefix.
                        buf.extend((buf[-distance:] * ((count + distance - 1) // distance))[:count])
                else:
                    if len(buf) >= limit:
                        fail('slide', 'TLG channel expands beyond its declared geometry')
                    buf.append(raw[pos])
                    pos += 1
        if len(buf) != limit:
            fail('slide', 'TLG channel did not fill its declared geometry')
        result = buf[start:]
        if len(buf) > 65536:
            del buf[:(len(buf) // 4096 - 1) * 4096]
        return result


def _array_backend():
    try:
        import numpy as np
    except ImportError:
        return None
    return np


def _restore_deltas(np, rgba, width, height, additive):
    # Modulo-256 additions commute. Undo colour decorrelation in place,
    # then integrate horizontal deltas and finally the row deltas.
    values = np.frombuffer(rgba, dtype=np.uint8).reshape(height, width, 4)
    values[:, :, 0] += values[:, :, 1]
    values[:, :, 2] += values[:, :, 1]
    np.add.accumulate(values, axis=1, dtype=np.uint8, out=values)
    np.add.accumulate(values, axis=0, dtype=np.uint8, out=values)
    if additive:
        values[:, :, 3] = 255


def pimg_shape(width, height):
    # One reviewed Nora layer exceeds the generic limit. The enclosing PIMG
    # reader still checks its aggregate 16 MP ceiling before decoding any slot.
    return width * height <= MAX_PIXELS or (width, height) == (2090, 2127)


def decode(raw, *, additive=False, pimg=False, opaque=False, marco=False):
    if marco:
        from . import marco_tlg
        if additive or pimg or opaque or not marco_tlg.candidate(raw):
            fail('variant', 'Expected the reviewed large Marco TLG5 layout')
    if opaque and (additive or pimg):
        fail('variant', 'Expected one TLG layout')
    # Both RGB modes have three planes and an implicit opaque alpha channel.
    # They must retain their own SDS mode markers on disk.
    additive = additive or opaque
    if type(raw) is not bytes or not 28 <= len(raw) <= MAX_BYTES:
        fail('limit', 'TLG image exceeds its native byte budget')
    wrapped = raw.startswith(WRAPPED)
    if additive and not wrapped:
        fail('variant', 'Expected the exact wrapped three-channel additive image')
    source = Reader(raw)
    if wrapped:
        source.take(len(WRAPPED))
        inner = source.take(source.integer())
        metadata = OPAQUE if opaque else ADDALPHA if additive else ALPHA
        if source.take(len(metadata)) != metadata or not source.done:
            fail('variant', 'Unexpected TLG0 compositing metadata')
        source = Reader(inner)
    channels_count = 3 if additive else 4
    if source.take(len(RAW)) != RAW or source.byte() != channels_count:
        fail('variant', 'Unexpected TLG5 channel count')
    width, height, rows_per_block = (source.integer() for _ in range(3))
    bounded = (pimg_shape(width, height) if pimg and not wrapped and not additive and rows_per_block == 4
               else marco or width * height <= MAX_PIXELS)
    if not (1 <= width <= 8192 and 1 <= height <= 8192 and bounded
            and 1 <= rows_per_block <= 8192):
        fail('limit', 'TLG image exceeds its geometry budget')
    blocks = [source.integer() for _ in range(0, height, rows_per_block)]
    rgba = bytearray(width * height * 4)
    slide = Slide()
    stride = width * 4
    np = _array_backend() if width * height >= 1024 else None
    for y0, block_size in zip(range(0, height, rows_per_block), blocks, strict=True):
        rows = min(rows_per_block, height - y0)
        block = Reader(source.take(block_size))
        channels = []
        for _ in range(channels_count):
            mode = block.byte()
            channel = block.take(block.integer())
            if mode == 0:
                channel = slide.expand(channel, rows * width)
            elif mode != 1 or len(channel) != rows * width:
                fail('variant', 'Unknown TLG5 channel packing')
            channels.append(channel)
        if not block.done:
            fail('bounds', 'TLG block framing did not close')
        blue, green, red = channels[:3]
        if np is not None:
            start = y0 * stride
            end = start + rows * stride
            rgba[start:end:4] = red
            rgba[start + 1:end:4] = green
            rgba[start + 2:end:4] = blue
            if not additive:
                rgba[start + 3:end:4] = channels[3]
            continue
        alpha = channels[3] if channels_count == 4 else bytes(rows * width)
        for row in range(rows):
            y = y0 + row
            b = g = r = a = 0
            for x in range(width):
                position = row * width + x
                base = y * stride + x * 4
                green_delta = green[position]
                b = (b + blue[position] + green_delta) & 255
                g = (g + green_delta) & 255
                r = (r + red[position] + green_delta) & 255
                a = (a + alpha[position]) & 255
                if y:
                    up = base - stride
                    rgba[base] = (r + rgba[up]) & 255
                    rgba[base + 1] = (g + rgba[up + 1]) & 255
                    rgba[base + 2] = (b + rgba[up + 2]) & 255
                    rgba[base + 3] = (a + rgba[up + 3]) & 255 if not additive else 255
                else:
                    rgba[base:base + 4] = bytes((r, g, b, a if not additive else 255))
    if not source.done:
        fail('bounds', 'Unexpected bytes after TLG5 blocks')
    if np is not None:
        _restore_deltas(np, rgba, width, height, additive)
    return Native(width, height, rows_per_block, wrapped, bytes(rgba), channels_count)


def encode(native, pixels, *, pimg=False, opaque=False):
    width, height, rows_per_block = native.width, native.height, native.rows_per_block
    if type(pixels) is not bytes or len(pixels) != width * height * 4:
        fail('image', 'Edited TLG5 pixels do not fit the original geometry')
    additive = native.channels == 3
    if additive and (not native.wrapped or any(value != 255 for value in pixels[3::4])):
        fail('image', 'Opaque three-channel TLG cannot represent transparency')
    block_lengths, encoded = [], []
    stride = width * 4
    for y0 in range(0, height, rows_per_block):
        channels = [bytearray() for _ in range(4)]
        blue, green, red, alpha = channels
        for y in range(y0, min(height, y0 + rows_per_block)):
            lb = lg = lr = la = 0
            for x in range(width):
                base = y * stride + x * 4
                r, g, b, a = pixels[base:base + 4]
                if y:
                    up = base - stride
                    r -= pixels[up]
                    g -= pixels[up + 1]
                    b -= pixels[up + 2]
                    a -= pixels[up + 3]
                gd = g - lg
                blue.append((b - lb - gd) & 255)
                green.append(gd & 255)
                red.append((r - lr - gd) & 255)
                alpha.append((a - la) & 255)
                lb, lg, lr, la = b, g, r, a
        block = b''.join(b'\x01' + struct.pack('<I', len(channel)) + channel for channel in channels[:native.channels])
        block_lengths.append(struct.pack('<I', len(block)))
        encoded.append(block)
    raw = RAW + bytes([native.channels]) + struct.pack('<III', width, height, rows_per_block) + b''.join(block_lengths + encoded)
    metadata = OPAQUE if opaque else ADDALPHA if additive else ALPHA
    result = WRAPPED + struct.pack('<I', len(raw)) + raw + metadata if native.wrapped else raw
    expected = Native(width, height, rows_per_block, native.wrapped, pixels, native.channels)
    if decode(result, additive=additive and not opaque, pimg=pimg, opaque=opaque) != expected:
        fail('integrity', 'TLG5 edit failed its native reparse')
    return result


class Tlg5Rgba:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    variant = VARIANT
    additive = False

    def validate_config(self, config):
        if not self.additive and isinstance(config, Mapping) and dict(config) in (
                {'variant': NORA_VARIANT}, {'variant': OPAQUE_VARIANT}, {'variant': 'marco-foreground-tlg5-v1'},
                {'variant': 'natsusemi-tlg6-v1'}):
            return
        if not isinstance(config, Mapping) or dict(config) != {'variant': self.variant}:
            fail('config', 'Select the explicit TLG5 straight-alpha variant')

    def _native(self, raw, config):
        self.validate_config(config)
        if not self.additive and dict(config) == {'variant': NORA_VARIANT}:
            from . import nora_tlg
            return nora_tlg.decode(raw), lambda pixels: nora_tlg.encode(raw, pixels)
        if not self.additive and dict(config) == {'variant': OPAQUE_VARIANT}:
            native = decode(raw, opaque=True)
            return native, lambda pixels: encode(native, pixels, opaque=True)
        if not self.additive and dict(config) == {'variant': 'natsusemi-tlg6-v1'}:
            from . import natsu_tlg
            return natsu_tlg.decode(raw), lambda pixels: natsu_tlg.encode(raw, pixels)
        native = decode(raw, additive=self.additive)
        return native, lambda pixels: encode(native, pixels)

    def decode(self, raw, config):
        self.validate_config(config)
        if not self.additive and dict(config) == {'variant': 'marco-foreground-tlg5-v1'}:
            from . import marco_tlg
            return marco_tlg.decode(raw)
        native, _ = self._native(raw, config)
        png = encode_rgba_png(native.width, native.height, native.pixels)
        return ImageDocument(self.codec_id, raw, (ImageFrame('image', png, native.width, native.height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('image', 'Expected an inspected TLG5 image and replacement mapping')
        if not self.additive and dict(config) == {'variant': 'marco-foreground-tlg5-v1'}:
            from . import marco_tlg
            return marco_tlg.encode(document, replacements)
        raw = document.raw
        native, write = self._native(raw, config)
        frame = ImageFrame('image', encode_rgba_png(native.width, native.height, native.pixels), native.width, native.height)
        current = ImageDocument(self.codec_id, raw, (frame,))
        if document != current or document.state is not None or any(frame.state is not None for frame in document.frames):
            fail('snapshot', 'TLG5 image differs from its original projection')
        values = dict(replacements)
        if set(values) - {'image'} or len(values) != len(replacements):
            fail('mapping', 'Only the single TLG5 image can be edited')
        if document != current:
            fail('snapshot', 'TLG5 image changed while reading replacements')
        if not values:
            return raw
        width, height, pixels = decode_png_rgba(values['image'])
        if (width, height) != (native.width, native.height):
            fail('image', 'TLG5 replacement dimensions must stay unchanged')
        return raw if pixels == native.pixels else write(pixels)


class Tlg5OpaqueAdditive(Tlg5Rgba):
    codec_id = ADDITIVE_ID
    variant = ADDITIVE_VARIANT
    additive = True
