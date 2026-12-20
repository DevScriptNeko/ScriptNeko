# SPDX-License-Identifier: GPL-3.0-only
"""Propeller MGR frames using ordinary LZF and native indexed/BGR/BGRA BMP."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from struct import Struct

from PIL import Image

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

ID = 'vn_propeller_plain:mgr'
CONFIG = {'variant': 'propeller-mgr-lzf-bmp-v1'}
U16 = Struct('<H')
U32 = Struct('<I')
PAIR = Struct('<II')
BMP = Struct('<I4xIIiiHHI')
MAX_NATIVE = 128 * 1024**2
MAX_PIXELS = 16_000_000
MAX_FRAME_PIXELS = 128_000_000


def fail(code, text):
    raise GameAssetError(code, text)


def expand(data, expected):
    if not 54 <= expected <= MAX_NATIVE:
        fail('limit', 'MGR frame exceeds its unpacked bounds')
    out = bytearray()
    p = 0
    while p < len(data):
        ctl = data[p]
        p += 1
        if ctl < 32:
            count = ctl + 1
            if p + count > len(data) or len(out) + count > expected:
                fail('layout', 'MGR literal exceeds its compressed extent')
            out.extend(data[p:p + count])
            p += count
            continue
        count = ctl >> 5
        if count == 7:
            if p >= len(data):
                fail('truncated', 'MGR extended run is missing its length')
            count += data[p]
            p += 1
        if p >= len(data):
            fail('truncated', 'MGR back-reference is missing its distance')
        distance = ((ctl & 31) << 8) + data[p] + 1
        p += 1
        count += 2
        if distance > len(out) or len(out) + count > expected:
            fail('layout', 'MGR back-reference exceeds its unpacked extent')
        if count <= distance:
            start = len(out) - distance
            out.extend(out[start:start + count])
        else:
            run = out[-distance:]
            out.extend((run * ((count + distance - 1) // distance))[:count])
    if len(out) != expected:
        fail('layout', 'MGR frame did not fill its declared unpacked size')
    return bytes(out)


def pack_literals(raw):
    out = BytesIO()
    for at in range(0, len(raw), 32):
        block = raw[at:at + 32]
        out.write(bytes((len(block) - 1,)))
        out.write(block)
    return out.getvalue()


def records(raw):
    if type(raw) is not bytes or not 11 <= len(raw) <= MAX_NATIVE:
        fail('limit', 'MGR requires a bounded native input')
    count, = U16.unpack_from(raw)
    if not 1 <= count <= 256 or (count > 1 and 2 + count * 4 > len(raw)):
        fail('layout', 'MGR frame directory exceeds its bounds')
    starts = (2,) if count == 1 else tuple(U32.unpack_from(raw, 2 + i * 4)[0] for i in range(count))
    if starts[0] != (2 if count == 1 else 2 + count * 4):
        fail('layout', 'MGR first frame does not begin after its directory')
    result = []
    for start, end in zip(starts, starts[1:] + (len(raw),), strict=True):
        if start + PAIR.size >= end or end > len(raw):
            fail('layout', 'MGR frame overlaps or exceeds the container')
        plain, packed = PAIR.unpack_from(raw, start)
        if packed != end - start - PAIR.size:
            fail('layout', 'MGR compressed extent disagrees with the frame directory')
        result.append((start, end, plain))
    return tuple(result)


@dataclass(frozen=True)
class Shape:
    width: int
    height: int
    bits: int
    pixels: int
    stride: int


def geometry(raw):
    if len(raw) < 54 or raw[:2] != b'BM':
        fail('layout', 'MGR requires a plain native BMP frame')
    size, pixel_start, dib, w, h, planes, bits, compression = BMP.unpack_from(raw, 2)
    stride = (w * bits + 31) // 32 * 4
    if (size != len(raw) or dib != 40 or not 1 <= w <= MAX_PIXELS or not 1 <= h <= MAX_PIXELS
            or w * h > MAX_PIXELS or planes != 1 or bits not in (8, 24, 32) or compression
            or pixel_start != (1078 if bits == 8 else 54) or size - (pixel_start + stride * h) not in (0, 2)):
        fail('layout', 'MGR BMP variant or geometry is outside the qualified scope')
    return Shape(w, h, bits, pixel_start, stride)


def pixel_data(raw, shape):
    w, h, bits, start, stride = (shape.width, shape.height, shape.bits, shape.pixels, shape.stride)
    if bits == 8:
        frame = Image.frombytes('P', (w, h), raw[start:], 'raw', 'P', stride, -1)
        frame.putpalette(raw[54:1078], 'BGRX')
    else:
        mode, order = ('RGB', 'BGR') if bits == 24 else ('RGBA', 'BGRA')
        frame = Image.frombytes(mode, (w, h), raw[start:], 'raw', order, stride, -1)
    return frame.convert('RGBA').tobytes()


def raster(raw, shape, pixels):
    w, h, bits, start, stride = (shape.width, shape.height, shape.bits, shape.pixels, shape.stride)
    result = bytearray(raw)
    image = Image.frombytes('RGBA', (w, h), pixels)
    if bits != 32 and image.getchannel('A').getextrema() != (255, 255):
        fail('alpha', 'MGR target must keep the original BMP alpha capability')
    if bits == 8:
        colors = image.convert('RGB')
        unique = colors.getcolors(maxcolors=256)
        if unique is None:
            fail('palette', 'MGR indexed BMP replacements may contain at most 256 colors')
        wanted = {color for _, color in unique}
        palette = [(raw[p + 2], raw[p + 1], raw[p]) for p in range(54, 1078, 4)]
        lookup = {}
        for slot, color in enumerate(palette):
            if color in wanted:
                lookup.setdefault(color, slot)
        occupied = set(lookup.values())
        free = (slot for slot in range(256) if slot not in occupied)
        for color in sorted(wanted - lookup.keys()):
            slot = next(free)
            lookup[color] = slot
            result[54 + slot * 4:57 + slot * 4] = bytes(reversed(color))
        indices = bytes(lookup[color] for color in colors.get_flattened_data())
        rows = indices
    else:
        order = 'BGRA' if bits == 32 else 'BGR'
        base = image if bits == 32 else image.convert('RGB')
        rows = base.tobytes('raw', order)
    row = w * (bits // 8)
    for src in range(h):
        target = start + (h - src - 1) * stride
        result[target:target + row] = rows[src * row:(src + 1) * row]
    rebuilt = bytes(result)
    if geometry(rebuilt) != shape or pixel_data(rebuilt, shape) != pixels:
        fail('verify', 'MGR replacement did not round-trip to the requested pixels')
    return rebuilt


class PropellerMgr:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact Propeller LZF/BMP MGR representation')

    def decode(self, raw, config):
        self.validate_config(config)
        index = records(raw)
        frames, total = [], 0
        for i, (start, end, count) in enumerate(index):
            bmp = expand(raw[start + 8:end], count)
            shape = geometry(bmp)
            total += shape.width * shape.height
            if total > MAX_FRAME_PIXELS:
                fail('limit', 'MGR frames exceed the decoded image budget')
            png = encode_rgba_png(shape.width, shape.height, pixel_data(bmp, shape))
            frames.append(ImageFrame(f'frame-{i:03d}', png, shape.width, shape.height))
        return ImageDocument(self.codec_id, raw, tuple(frames), index)

    @staticmethod
    def pack_frame(_stock, bitmap):
        return pack_literals(bitmap)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('contract', 'MGR rebuild requires a snapshot and replacement mapping')
        original = self.decode(document.raw, config)
        if document != original or document.state != original.state:
            fail('snapshot', 'MGR source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {frame.frame_id for frame in original.frames}:
            fail('key', 'MGR replacement references an unknown frame')
        if not changes:
            return original.raw
        chunks = []
        for frame, (start, end, expected) in zip(original.frames, original.state, strict=True):
            old = original.raw[start:end]
            replacement = changes.get(frame.frame_id)
            if replacement is not None:
                w, h, pixels = decode_png_rgba(replacement)
                if (w, h) != (frame.width, frame.height):
                    fail('geometry', 'MGR replacements must preserve frame dimensions')
                bmp = expand(old[8:], expected)
                shape = geometry(bmp)
                if pixel_data(bmp, shape) != pixels:
                    new = raster(bmp, shape, pixels)
                    compressed = self.pack_frame(old[8:], new)
                    old = PAIR.pack(len(new), len(compressed)) + compressed
            chunks.append(old)
        count = len(chunks)
        position = 2 if count == 1 else 2 + count * 4
        output = bytearray(U16.pack(count))
        for chunk in chunks if count > 1 else ():
            output.extend(U32.pack(position))
            position += len(chunk)
        if len(output) + sum(map(len, chunks)) > MAX_NATIVE:
            fail('limit', 'MGR replacement exceeds the native container bound')
        result = b''.join((output, *chunks))
        records(result)
        return result
