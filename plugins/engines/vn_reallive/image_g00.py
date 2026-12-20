"""Independent, bounded G00 image subset. No scenario or key processing.

Format facts reviewed from RLVM's attributed xclannad file loader, pin
e38cda7783dc67539ce27901596ed93a2bb5c826 (GPL-2.0-or-later).
Type0's RGBA allocation-size field and type2 block headers were clarified by
Haeleth's rldev g00.ml, pin 074c8b1aa81f3fe7ce71a36be3408082f3d4fc20,
also GPL-2.0-or-later. The type0 stream itself is BGR24, not BGRA32.
Only facts were used; this implementation and synthetic fixtures are original.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from functools import lru_cache
from hashlib import sha256
import struct

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

TYPE0 = 'g00-type0-v1'
TYPE2 = 'g00-type2-single-region-v1'
MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 16000000
MAX_PARTS = 65536


def _expand_chunk(packed, output, source, written, unit):
    """Decode a bounded run of whole groups. Negative offsets identify invalid tokens."""
    for _ in range(4096):
        if written == len(output):
            break
        if source >= len(packed):
            return -1, written
        flags = packed[source]
        source += 1
        for bit in range(8):
            if written == len(output):
                break
            if flags & (1 << bit):
                if source + unit > len(packed) or written + unit > len(output):
                    return -2, written
                for j in range(unit):
                    output[written + j] = packed[source + j]
                source += unit
                written += unit
            else:
                if source + 2 > len(packed):
                    return -3, written
                token = int(packed[source]) | (int(packed[source + 1]) << 8)
                source += 2
                distance = (token >> 4) * unit
                length = ((token & 15) + (1 if unit == 3 else 2)) * unit
                if not 1 <= distance <= written or written + length > len(output):
                    return -4, written
                # References may overlap. Forward copying expands a repeated pattern.
                for j in range(length):
                    output[written + j] = output[written + j - distance]
                written += length
    return source, written


@lru_cache(maxsize=1)
def _accelerator():
    """Probe the optional compiler on a tiny trusted input, before reading game data."""
    try:
        from numba import njit
        expand = njit(nogil=True, boundscheck=True, cache=False)(_expand_chunk)
        out = bytearray(4)
        if expand(b'\x01A\x11\x00', out, 0, 0, 1) == (4, 4) and out == b'AAAA':
            return expand
    except Exception:
        # Source-only installations may lack a usable native JIT.
        return None
    return None


def fail(code, message):
    raise GameAssetError(code, message)


def _same(left, right):
    if type(left) is not type(right):
        return False
    if is_dataclass(left):
        return all(_same(getattr(left, item.name), getattr(right, item.name)) for item in fields(left))
    if isinstance(left, tuple):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return left == right


@dataclass(frozen=True)
class _Native:
    width: int
    height: int
    variant: str
    descriptor: int
    body: bytes
    parts: tuple
    coverage: bytes
    rgba: bytes


@dataclass(frozen=True)
class _Snapshot:
    variant: str
    raw_digest: bytes
    frame_digest: bytes
    width: int
    height: int


class G00ImageCodec:
    api_version = 1
    codec_id = 'vn_reallive:g00'
    version = '1.0.1'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation:
            self.cancellation.check()

    @staticmethod
    def variant(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or config['variant'] not in (TYPE0, TYPE2)):
            fail('config', 'G00 requires an explicit supported image variant')
        return config['variant']

    def _expand(self, packed, count, unit):
        if not 1 <= count <= MAX_BYTES or count % unit:
            fail('limit', 'G00 expanded length is outside its byte budget')
        if count > len(packed) * (24 if unit == 3 else 9):
            fail('compression', 'G00 expanded length exceeds the compression token capacity')
        output = bytearray(count)
        source = written = groups = 0
        if count >= 64 * 1024 and type(packed) is bytes:
            self.check()
            expand = _accelerator()
            if expand is not None:
                while written < count:
                    self.check()
                    source, written = expand(packed, output, source, written, unit)
                    if source < 0:
                        if source == -1:
                            fail('truncated', 'G00 compression flags are truncated')
                        if source == -2:
                            fail('truncated', 'G00 literal exceeds its declared extent')
                        if source == -3:
                            fail('truncated', 'G00 backreference is truncated')
                        fail('compression', 'G00 backreference is outside the expanded image')
        while written < count:
            if not groups % 256:
                self.check()
            groups += 1
            if source >= len(packed):
                fail('truncated', 'G00 compression flags are truncated')
            flags = packed[source]
            source += 1
            if flags == 255 and written + 8 * unit <= count and source + 8 * unit <= len(packed):
                output[written:written + 8 * unit] = packed[source:source + 8 * unit]
                source += 8 * unit
                written += 8 * unit
                continue
            for bit in range(8):
                if written == count:
                    break
                if flags & (1 << bit):
                    if source + unit > len(packed) or written + unit > count:
                        fail('truncated', 'G00 literal exceeds its declared extent')
                    output[written:written + unit] = packed[source:source + unit]
                    source += unit
                    written += unit
                else:
                    if source + 2 > len(packed):
                        fail('truncated', 'G00 backreference is truncated')
                    token = struct.unpack_from('<H', packed, source)[0]
                    source += 2
                    distance = (token >> 4) * unit
                    length = ((token & 15) + (1 if unit == 3 else 2)) * unit
                    if not 1 <= distance <= written or written + length > count:
                        fail('compression', 'G00 backreference is outside the expanded image')
                    pattern = output[written - distance:written - distance + min(distance, length)]
                    output[written:written + length] = (pattern * ((length + len(pattern) - 1) // len(pattern)))[:length]
                    written += length
        if source != len(packed):
            fail('compression', 'G00 compressed stream has an unsupported trailing extent')
        self.check()
        return bytes(output)

    def _literals(self, body, unit):
        output = bytearray()
        stride = 8 * unit
        for offset in range(0, len(body), stride):
            if not offset % (stride * 4096):
                self.check()
            group = body[offset:offset + stride]
            output.append((1 << (len(group) // unit)) - 1)
            output += group
        if len(output) + 41 > MAX_BYTES:
            fail('limit', 'G00 rebuilt image exceeds its byte budget')
        self.check()
        return bytes(output)

    def _parse(self, raw, variant):
        self.check()
        if type(raw) is not bytes or not 13 <= len(raw) <= MAX_BYTES:
            fail('limit', 'G00 native image is outside its byte budget')
        kind, width, height = struct.unpack_from('<BHH', raw)
        if not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > MAX_PIXELS:
            fail('limit', 'G00 canvas exceeds its dimension budget')
        if (kind, variant) not in ((0, TYPE0), (2, TYPE2)):
            fail('variant', 'G00 native type does not match the selected image variant')
        descriptor = 5 if kind == 0 else 33
        if kind == 2:
            if len(raw) < 41 or struct.unpack_from('<I', raw, 5)[0] != 1:
                fail('variant', 'G00 type2 requires exactly one native region')
            x1, y1, x2, y2, _, _ = struct.unpack_from('<6i', raw, 9)
            if not (0 <= x1 <= x2 < width and 0 <= y1 <= y2 < height):
                fail('bounds', 'G00 region requires unsupported coordinate clipping')
        stored, expanded = struct.unpack_from('<II', raw, descriptor)
        if stored < 8 or descriptor + stored != len(raw):
            fail('bounds', 'G00 stored length does not match its native extent')
        if kind == 0 and expanded != width * height * 4:
            fail('bounds', 'G00 type0 length does not match its canvas')
        # Type0 declares the 4-byte-per-pixel allocation size but stores BGR24.
        expanded_bytes = width * height * 3 if kind == 0 else expanded
        body = self._expand(raw[descriptor + 8:], expanded_bytes, 3 if kind == 0 else 1)
        rgba = bytearray(width * height * 4)
        if kind == 0:
            rgba[0::4], rgba[1::4], rgba[2::4] = body[2::3], body[1::3], body[0::3]
            rgba[3::4] = b'\xff' * (width * height)
            return _Native(width, height, variant, descriptor, body, (), b'', bytes(rgba))
        if len(body) < 12 or struct.unpack_from('<I', body)[0] != 1:
            fail('index', 'G00 expanded region directory does not match its header')
        offset, length = struct.unpack_from('<II', body, 4)
        end = offset + length
        if offset < 12 or length < 116 or end > len(body):
            fail('bounds', 'G00 expanded region lies outside its declared extent')
        block_type, part_count = struct.unpack_from('<HH', body, offset)
        if block_type != 1 or not 1 <= part_count <= MAX_PARTS:
            fail('variant', 'G00 region block type or part count is unsupported')
        cursor, parts = offset + 116, []
        coverage = bytearray(width * height)
        while cursor < end:
            self.check()
            if len(parts) >= MAX_PARTS or cursor + 92 > end:
                fail('limit', 'G00 rectangle headers exceed their bounds or count budget')
            local_x, local_y = struct.unpack_from('<hh', body, cursor)
            part_width, part_height = struct.unpack_from('<hh', body, cursor + 6)
            x, y = x1 + local_x, y1 + local_y
            pixels_at = cursor + 92
            following = pixels_at + part_width * part_height * 4
            if (part_width <= 0 or part_height <= 0 or x < 0 or y < 0
                    or x + part_width > width or y + part_height > height or following > end):
                fail('bounds', 'G00 rectangle pixels exceed their canvas or native extent')
            for row in range(part_height):
                if not row % 64:
                    self.check()
                canvas_at = (y + row) * width + x
                if any(coverage[canvas_at:canvas_at + part_width]):
                    fail('variant', 'G00 overlapping native rectangles are unsupported')
                coverage[canvas_at:canvas_at + part_width] = b'\1' * part_width
                native_at = pixels_at + row * part_width * 4
                bgra = body[native_at:native_at + part_width * 4]
                line = bytearray(len(bgra))
                line[0::4], line[1::4], line[2::4], line[3::4] = bgra[2::4], bgra[1::4], bgra[0::4], bgra[3::4]
                rgba[canvas_at * 4:(canvas_at + part_width) * 4] = line
            parts.append((pixels_at, x, y, part_width, part_height))
            cursor = following
        if len(parts) != part_count:
            fail('index', 'G00 native rectangle count does not match its block header')
        return _Native(width, height, variant, descriptor, body, tuple(parts), bytes(coverage), bytes(rgba))

    def decode(self, raw, config):
        variant = self.variant(config)
        native = self._parse(raw, variant)
        png = encode_rgba_png(native.width, native.height, native.rgba)
        self.check()
        snapshot = _Snapshot(variant, sha256(raw).digest(), sha256(png).digest(), native.width, native.height)
        return ImageDocument(self.codec_id, raw, (ImageFrame('canvas', png, native.width, native.height),), snapshot)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or type(document.raw) is not bytes:
            fail('snapshot', 'G00 requires its original immutable native document')
        raw = document.raw
        variant = self.variant(config)
        if not isinstance(replacements, Mapping):
            fail('unknown_frame', 'G00 replacement mapping is invalid')
        selected = dict(replacements)
        if any(type(key) is not str or key != 'canvas' for key in selected):
            fail('unknown_frame', 'G00 replacement refers to an absent canvas')
        canonical = self.decode(raw, {'variant': variant})
        if not _same(document, canonical):
            fail('snapshot', 'G00 image document no longer matches its decoded snapshot')
        if not selected:
            return raw
        if type(selected['canvas']) is not bytes:
            fail('image', 'G00 replacement requires bounded PNG bytes')
        native = self._parse(raw, variant)
        width, height, rgba = decode_png_rgba(selected['canvas'])
        self.check()
        if (width, height) != (native.width, native.height):
            fail('dimensions', 'G00 replacement must retain its native canvas dimensions')
        if rgba == native.rgba:
            return raw
        if variant == TYPE0:
            if rgba[3::4] != b'\xff' * (width * height):
                fail('alpha', 'G00 type0 cannot represent transparency')
            body = bytearray(width * height * 3)
            body[0::3], body[1::3], body[2::3] = rgba[2::4], rgba[1::4], rgba[0::4]
            unit = 3
        else:
            # The native format has no storage for pixels outside its rectangles.
            for start in range(0, width * height, 16384):
                self.check()
                for pixel in range(start, min(start + 16384, width * height)):
                    if not native.coverage[pixel] and rgba[pixel * 4:pixel * 4 + 4] != b'\0\0\0\0':
                        fail('geometry', 'G00 replacement paints outside its native rectangles')
            body = bytearray(native.body)
            for pixels_at, x, y, part_width, part_height in native.parts:
                for row in range(part_height):
                    if not row % 64:
                        self.check()
                    start = ((y + row) * width + x) * 4
                    line = rgba[start:start + part_width * 4]
                    bgra = bytearray(len(line))
                    bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = line[2::4], line[1::4], line[0::4], line[3::4]
                    at = pixels_at + row * part_width * 4
                    body[at:at + len(bgra)] = bgra
            unit = 1
        packed = self._literals(body, unit)
        expanded = width * height * 4 if variant == TYPE0 else len(body)
        output = raw[:native.descriptor] + struct.pack('<II', len(packed) + 8, expanded) + packed
        if len(output) > MAX_BYTES:
            fail('limit', 'G00 rebuilt image exceeds its native byte budget')
        self.check()
        return output
