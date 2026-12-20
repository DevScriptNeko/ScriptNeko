"""Independent bounded CZ0/1/3/4 image encoding, public SDK only.

Format facts: morkt ImageCZ.cs (MIT2019), GARbro b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0;
G2 lbee-utils common/compression/color/CZ4 metadata (GPL3+ facts only),
69a238702a83690a4da53fb8611206b496fdd150. No foreign implementation is used.
The decoder keeps phrase spans in already written output. The writer uses
literal16 tokens or independent bounded dictionary chunks for large images.
Unknown native header bytes remain byte exact.
"""
from array import array
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct
import sys

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

VARIANTS = ('cz0-v1', 'cz1-v1', 'cz3-v1', 'cz4-v1')
KINDS = (0, 1, 3, 4)
TAG248_VARIANTS = ('cz0-indexed8-tag248-v1', 'cz1-indexed8-tag248-v1')
FAMILY0 = 'cz0-summer-rb-v1'
LOOPERS_CZ0 = 'cz0-loopers-512-v1'
MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 64000000
MAX_CHUNKS = 4096
LITERAL_CHUNK = 65277
HEADER_LENGTHS = (15, 16, 28, 36, 64)


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class _Native:
    kind: int
    width: int
    height: int
    depth: int
    depth_tag: int
    header: bytes
    palette: bytes
    rgba: bytes


@dataclass(frozen=True)
class _Snapshot:
    variant: str
    raw_digest: bytes
    layout: tuple
    frame_digests: tuple


def _strict(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is tuple:
        return len(left) == len(right) and all(_strict(a, b) for a, b in zip(left, right))
    return type(left) in (str, int, bytes, type(None)) and left == right


class CzImageCodec:
    api_version = 1
    codec_id = 'vn_luca:cz'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation:
            self.cancellation.check()

    @staticmethod
    def variant(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str
                or config['variant'] not in VARIANTS + TAG248_VARIANTS + (FAMILY0, LOOPERS_CZ0)):
            fail('config', 'CZ requires an explicit supported native variant')
        return config['variant']

    def validate_config(self, config):
        self.variant(config)

    def _expand(self, packed, expected):
        self.check()
        if type(packed) is not bytes or not 4 <= len(packed) <= MAX_BYTES:
            fail('compression', 'CZ chunk directory is absent or over budget')
        count = struct.unpack_from('<I', packed)[0]
        if not 1 <= count <= MAX_CHUNKS or 4 + count * 8 > len(packed):
            fail('compression', 'CZ chunk count exceeds its directory or limit')
        if type(expected) is not int or not 1 <= expected <= MAX_PIXELS * 4:
            fail('limit', 'CZ expanded image exceeds its pixel byte budget')
        records = tuple(struct.iter_unpack('<II', packed[4:4 + count * 8]))
        if (sum(words * 2 for words, raw_size in records) != len(packed) - 4 - count * 8
                or sum(raw_size for words, raw_size in records) != expected
                or any(not words or not raw_size or words > raw_size for words, raw_size in records)):
            fail('compression', 'CZ declared chunk extents do not match their native bounds')
        output = bytearray(expected)
        stored_at, written = 4 + count * 8, 0
        for words, raw_size in records:
            self.check()
            chunk_end = written + raw_size
            chunk = packed[stored_at:stored_at + words * 2]
            stored_at += words * 2
            if not any(chunk[1::2]):
                if words != raw_size:
                    fail('compression', 'CZ literal chunk has an incorrect raw length')
                output[written:chunk_end] = chunk[::2]
                written = chunk_end
                continue
            tokens = array('H')
            tokens.frombytes(chunk)
            if sys.byteorder != 'little':
                tokens.byteswap()
            spans = [None] * min(65536, words + 256)
            next_code = 257
            previous_at = previous_size = 0
            for ordinal, token in enumerate(tokens):
                if not ordinal % 2048:
                    self.check()
                if token < 256:
                    length = 1
                    phrase_at = None
                elif token == 256 or not ordinal or token > next_code:
                    fail('compression', 'CZ token references an unsupported or forward phrase')
                elif token == next_code:
                    length = previous_size + 1
                    phrase_at = previous_at
                else:
                    phrase_at, length = spans[token]
                if length > chunk_end - written:
                    fail('compression', 'CZ phrase exceeds the declared chunk raw length')
                if token < 256:
                    output[written] = token
                elif token == next_code:
                    output[written:written + previous_size] = output[phrase_at:phrase_at + previous_size]
                    output[written + previous_size] = output[phrase_at]
                else:
                    if phrase_at + length > written:
                        fail('compression', 'CZ phrase is outside the produced output')
                    output[written:written + length] = output[phrase_at:phrase_at + length]
                if ordinal and next_code < 65536:
                    spans[next_code] = (previous_at, previous_size + 1)
                    next_code += 1
                previous_at, previous_size = written, length
                written += length
            if written != chunk_end:
                fail('compression', 'CZ actual chunk raw length differs from its declaration')
        self.check()
        return bytes(output)

    def _pack(self, pixels):
        self.check()
        count = (len(pixels) + LITERAL_CHUNK - 1) // LITERAL_CHUNK
        size = 4 + count * 8 + len(pixels) * 2
        if not 1 <= count <= MAX_CHUNKS or size > MAX_BYTES:
            fail('limit', 'CZ rebuilt compression exceeds its byte or chunk budget')
        output = bytearray(size)
        struct.pack_into('<I', output, 0, count)
        payload_at = 4 + count * 8
        for ordinal, start in enumerate(range(0, len(pixels), LITERAL_CHUNK)):
            self.check()
            body = pixels[start:start + LITERAL_CHUNK]
            struct.pack_into('<II', output, 4 + ordinal * 8, len(body), len(body))
            output[payload_at:payload_at + len(body) * 2:2] = body
            payload_at += len(body) * 2
        return bytes(output)

    def _pack_compact(self, pixels, budget):
        count = (len(pixels) + LITERAL_CHUNK - 1) // LITERAL_CHUNK
        if not 1 <= count <= MAX_CHUNKS:
            fail('limit', 'CZ rebuilt dictionary exceeds its chunk budget')
        table, payload = bytearray(4 + count * 8), bytearray()
        struct.pack_into('<I', table, 0, count)
        for i, start in enumerate(range(0, len(pixels), LITERAL_CHUNK)):
            self.check()
            raw = pixels[start:start + LITERAL_CHUNK]
            phrases, codes = {}, array('H')
            phrase, next_code = raw[0], 257
            for byte in raw[1:]:
                pair = (phrase << 8) | byte
                code = phrases.get(pair)
                if code is not None:
                    phrase = code
                else:
                    codes.append(phrase)
                    phrases[pair] = next_code
                    next_code += 1
                    phrase = byte
            codes.append(phrase)
            struct.pack_into('<II', table, 4 + 8 * i, len(codes), len(raw))
            if len(table) + len(payload) + 2 * len(codes) > budget:
                fail('limit', 'CZ rebuilt dictionary exceeds its byte budget')
            if sys.byteorder != 'little':
                codes.byteswap()
            payload.extend(codes.tobytes())
        return bytes(table + payload)

    def _predict(self, body, width, height, components, *, inverse=False):
        stride = width * components
        if len(body) != stride * height:
            fail('bounds', 'CZ predictor plane does not match its declared geometry')
        output = bytearray(len(body))
        mask = int.from_bytes(b'\xff\0' * ((stride + 1) // 2), 'little')
        bias = int.from_bytes(b'\0\1' * ((stride + 1) // 2), 'little')
        previous, band = 0, (height + 2) // 3
        for row in range(height):
            if not row % 32:
                self.check()
            at = row * stride
            value = int.from_bytes(body[at:at + stride], 'little')
            if row % band:
                if inverse:
                    low = ((value & mask) + bias - (previous & mask)) & mask
                    high = (((value >> 8) & mask) + bias - ((previous >> 8) & mask)) & mask
                else:
                    low = ((value & mask) + (previous & mask)) & mask
                    high = (((value >> 8) & mask) + ((previous >> 8) & mask)) & mask
                changed = low | (high << 8)
            else:
                changed = value
            output[at:at + stride] = changed.to_bytes(stride, 'little')
            previous = value if inverse else changed
        return bytes(output)

    def _parse(self, raw, variant):
        self.check()
        if type(raw) is not bytes or not 15 <= len(raw) <= MAX_BYTES:
            fail('limit', 'CZ native image is absent or over its byte budget')
        if variant == FAMILY0:
            if raw[:4] != b'CZ0\0':
                fail('variant', 'CZ0 family requires the exact native CZ0 magic')
            physical_depth = struct.unpack_from('<H', raw, 12)[0]
            if physical_depth not in (8, 32, 248):
                fail('variant', 'CZ0 family has no confirmed interpretation of this native depth')
            selected = TAG248_VARIANTS[0] if physical_depth == 248 else VARIANTS[0]
            return self._parse(raw, selected)
        extended = variant == LOOPERS_CZ0
        marker248 = variant in TAG248_VARIANTS or extended and raw[12:14] == b'\xf8\0'
        kind = 0 if extended else TAG248_VARIANTS.index(variant) if marker248 else KINDS[VARIANTS.index(variant)]
        if raw[:4] != b'CZ' + str(kind).encode('ascii') + b'\0':
            fail('variant', 'CZ magic does not match its explicit variant')
        header_length, width, height, depth_tag = struct.unpack_from('<IHHH', raw, 4)
        depth = 8 if marker248 else depth_tag
        if extended:
            if header_length != 512 or len(raw) < 512 or any(raw[32:512]) or depth_tag not in (8, 248):
                fail('variant', 'CZ0 LOOPERS requires its padded 512-byte indexed header')
        elif header_length not in HEADER_LENGTHS or header_length > len(raw):
            fail('variant', 'CZ header length has no supported preservation model')
        if not width or not height or width * height > MAX_PIXELS:
            fail('limit', 'CZ canvas exceeds its pixel budget')
        if (depth not in (8, 32) or (kind == 4 and depth != 32)
                or (marker248 and not extended and (depth_tag != 248 or header_length != (64 if kind == 0 else 28)))):
            fail('variant', 'CZ native depth has no confirmed pixel interpretation')
        palette_end = header_length + (1024 if depth == 8 else 0)
        if palette_end > len(raw):
            fail('truncated', 'CZ native palette is truncated')
        palette = raw[header_length:palette_end]
        if marker248 and (any(value != palette[0] for value in palette[0::4])
                          or any(value != palette[1] for value in palette[1::4])
                          or any(value != palette[2] for value in palette[2::4])):
            fail('variant', 'CZ tag248 requires the confirmed constant RGB palette shape')
        body = raw[palette_end:]
        expected = width * height * (depth // 8)
        if kind == 0:
            if len(body) != expected:
                fail('bounds', 'CZ0 pixel length differs from its declared geometry')
        else:
            body = self._expand(body, expected)
        if kind == 3:
            body = self._predict(body, width, height, depth // 8)
        elif kind == 4:
            split = width * height * 3
            rgb = self._predict(body[:split], width, height, 3)
            alpha = self._predict(body[split:], width, height, 1)
            rgba = bytearray(expected)
            rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = rgb[0::3], rgb[1::3], rgb[2::3], alpha
            body = bytes(rgba)
        if depth == 8:
            rgba = bytearray(width * height * 4)
            for component in range(4):
                self.check()
                rgba[component::4] = body.translate(palette[component::4])
            body = bytes(rgba)
        self.check()
        return _Native(kind, width, height, depth, depth_tag, raw[:header_length], palette, body)

    @staticmethod
    def _layout(width, height, *, force_tiles=False):
        if not force_tiles and width <= 8192 and height <= 8192 and width * height <= 16000000:
            return (('canvas', 0, 0, width, height),)
        return tuple((f'tile-{x:05d}-{y:05d}', x, y, min(2048, width - x), min(2048, height - y))
                     for y in range(0, height, 2048) for x in range(0, width, 2048))

    def _frames(self, native):
        layout = self._layout(native.width, native.height)
        if layout[0][0] == 'canvas':
            try:
                png = encode_rgba_png(native.width, native.height, native.rgba)
                return (ImageFrame('canvas', png, native.width, native.height),)
            except GameAssetError as error:
                if error.code != 'limit':
                    raise
                layout = self._layout(native.width, native.height, force_tiles=True)
        frames = []
        png_bytes = 0
        for key, x, y, width, height in layout:
            self.check()
            if len(layout) == 1:
                rgba = native.rgba
            else:
                rgba = b''.join(native.rgba[((y + row) * native.width + x) * 4:
                                           ((y + row) * native.width + x + width) * 4] for row in range(height))
            png = encode_rgba_png(width, height, rgba)
            png_bytes += len(png)
            if png_bytes > MAX_BYTES:
                fail('limit', 'CZ editable PNG views exceed their aggregate byte budget')
            frames.append(ImageFrame(key, png, width, height))
        return tuple(frames)

    def _snapshot(self, raw, variant, native, frames):
        return _Snapshot(variant, sha256(raw).digest(),
                         self._layout(native.width, native.height, force_tiles=frames[0].frame_id != 'canvas'),
                         tuple(sha256(frame.png).digest() for frame in frames))

    def decode(self, raw, config):
        variant = self.variant(config)
        native = self._parse(raw, variant)
        frames = self._frames(native)
        self.check()
        return ImageDocument(self.codec_id, raw, frames, self._snapshot(raw, variant, native, frames))

    def _indexed(self, rgba, palette, *, preserve_palette=False):
        if preserve_palette:
            # The explicit tag248 dialect has constant RGB; only palette alpha
            # indexes may change. Keep all 1024 palette bytes, including aliases.
            for component in range(3):
                self.check()
                if rgba[component::4] != bytes([palette[component]]) * (len(rgba) // 4):
                    fail('nonrepresentable', 'CZ tag248 replacement changes its preserved constant RGB')
            alpha_indices = {}
            for index, alpha in enumerate(palette[3::4]):
                alpha_indices.setdefault(alpha, index)
            alphas = rgba[3::4]
            if len(alpha_indices) != 256 and not set(alphas) <= set(alpha_indices):
                fail('nonrepresentable', 'CZ tag248 replacement needs alpha outside its preserved palette')
            translation = bytearray(256)
            for alpha, index in alpha_indices.items():
                translation[alpha] = index
            self.check()
            return palette, alphas.translate(bytes(translation))
        known = {}
        for index in range(256):
            known.setdefault(palette[index * 4:index * 4 + 4], index)
        colors = {}
        for at in range(0, len(rgba), 4):
            if not at % 32768:
                self.check()
            colors.setdefault(rgba[at:at + 4], None)
            if len(colors) > 256:
                fail('nonrepresentable', 'CZ indexed replacement needs more than 256 exact RGBA colors')
        used = set()
        for color in colors:
            if color in known:
                colors[color] = known[color]
                used.add(known[color])
        free = iter(index for index in range(256) if index not in used)
        changed = bytearray(palette)
        for color, index in colors.items():
            if index is None:
                index = next(free)
                colors[color] = index
                changed[index * 4:index * 4 + 4] = color
        output = bytearray(len(rgba) // 4)
        for pixel in range(len(output)):
            if not pixel % 8192:
                self.check()
            output[pixel] = colors[rgba[pixel * 4:pixel * 4 + 4]]
        return bytes(changed), bytes(output)

    def encode(self, document, replacements, config):
        variant = self.variant(config)
        self.check()
        if (type(document) is not ImageDocument or type(document.api_version) is not int or document.api_version != 1
                or type(document.codec_id) is not str or document.codec_id != self.codec_id
                or type(document.state) is not _Snapshot or type(document.frames) is not tuple):
            fail('snapshot', 'CZ export requires its original image document and snapshot')
        native = self._parse(document.raw, variant)
        canonical_frames = self._frames(native)
        canonical = self._snapshot(document.raw, variant, native, canonical_frames)
        state = document.state
        if (not all(_strict(getattr(state, key), getattr(canonical, key))
                    for key in ('variant', 'raw_digest', 'layout', 'frame_digests'))
                or len(document.frames) != len(canonical_frames)):
            fail('snapshot', 'CZ image state differs from its canonical native snapshot')
        for actual, expected in zip(document.frames, canonical_frames):
            if (type(actual) is not ImageFrame or actual.state is not None
                    or not all(_strict(getattr(actual, key), getattr(expected, key))
                               for key in ('frame_id', 'width', 'height', 'png'))):
                fail('snapshot', 'CZ editable frame differs from its canonical native view')
        if not isinstance(replacements, Mapping) or any(type(key) is not str for key in replacements):
            fail('image', 'CZ replacements require a frame ID to PNG mapping')
        layout = canonical.layout
        if set(replacements) - {row[0] for row in layout}:
            fail('unknown_frame', 'CZ replacement refers to an absent native view')
        if not replacements:
            return document.raw
        rgba = bytearray(native.rgba)
        for key, x, y, width, height in layout:
            if key not in replacements:
                continue
            self.check()
            png = replacements[key]
            if type(png) is not bytes:
                fail('image', 'CZ replacement requires bounded immutable PNG bytes')
            new_width, new_height, pixels = decode_png_rgba(png)
            if (new_width, new_height) != (width, height):
                fail('dimensions', 'CZ replacement must retain its native view dimensions')
            for row in range(height):
                if not row % 64:
                    self.check()
                at = ((y + row) * native.width + x) * 4
                rgba[at:at + width * 4] = pixels[row * width * 4:(row + 1) * width * 4]
        if rgba == native.rgba:
            return document.raw
        palette, pixels = native.palette, bytes(rgba)
        if native.depth == 8:
            palette, pixels = self._indexed(pixels, palette, preserve_palette=native.depth_tag == 248)
        if native.kind == 3:
            pixels = self._predict(pixels, native.width, native.height, native.depth // 8, inverse=True)
        elif native.kind == 4:
            rgb = bytearray(native.width * native.height * 3)
            rgb[0::3], rgb[1::3], rgb[2::3] = pixels[0::4], pixels[1::4], pixels[2::4]
            pixels = (self._predict(bytes(rgb), native.width, native.height, 3, inverse=True)
                      + self._predict(pixels[3::4], native.width, native.height, 1, inverse=True))
        if native.kind:
            count = (len(pixels) + LITERAL_CHUNK - 1) // LITERAL_CHUNK
            budget = MAX_BYTES - len(native.header) - len(palette)
            pixels = (self._pack(pixels) if 4 + count * 8 + len(pixels) * 2 <= budget
                      else self._pack_compact(pixels, budget))
        output = native.header + palette + pixels
        if len(output) > MAX_BYTES:
            fail('limit', 'CZ changed native image exceeds its byte budget')
        self.check()
        return output
