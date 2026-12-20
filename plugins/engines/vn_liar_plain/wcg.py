# SPDX-License-Identifier: GPL-3.0-only
"""Lossless palette-pair WCG decode and encode for qualified plain images."""
from array import array
from collections import Counter
from collections.abc import Mapping
from struct import Struct
from sys import byteorder

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

CONFIG = {'variant': 'wcg-0271-two-plane-v1'}
ID = 'vn_liar_plain:wcg'
HEADER = Struct('<8sII')
PLANE = Struct('<IIHH')
LIMIT = 64 * 1024**2
MAX_PIXELS = 4 * 1024**2
MAGIC = b'WG\x71\x02\x20\x00\x00\x40'
ALTERNATE_MAGIC = b'WG\x71\xf2\x20\x00\x02\x03'


def fail(code, message):
    raise GameAssetError(code, message)


def from_le(data):
    result = array('H')
    result.frombytes(data)
    if byteorder != 'little':
        result.byteswap()
    return result


def to_le(values):
    result = array('H', values)
    if byteorder != 'little':
        result.byteswap()
    return result.tobytes()


class Reader:
    def __init__(self, data):
        self.data = iter(data)
        self.bits = 0
        self.width = 0

    def read(self, count):
        while self.width < count:
            byte = next(self.data, None)
            if byte is None:
                fail('truncated', 'WCG palette stream ended before its declared pixel count')
            self.bits = self.bits << 8 | byte
            self.width += 8
        self.width -= count
        result = self.bits >> self.width
        self.bits &= (1 << self.width) - 1
        return result


class Writer:
    def __init__(self):
        self.data = bytearray()
        self.bits = 0
        self.width = 0

    def write(self, value, count):
        self.bits = self.bits << count | value
        self.width += count
        while self.width >= 8:
            self.width -= 8
            self.data.append(self.bits >> self.width)
            self.bits &= (1 << self.width) - 1

    def finish(self):
        if self.width:
            self.data.append(self.bits << (8 - self.width))
        return self.data


def index_layout(count):
    return (3, 7) if count < 0x1002 else (4, 15)


def decode_plane(raw, start, pixels, *, palette_layout=index_layout):
    if start + PLANE.size > len(raw):
        fail('truncated', 'WCG plane header is truncated')
    decoded_size, stream_size, count, hint = PLANE.unpack_from(raw, start)
    begin = start + PLANE.size
    palette_end = begin + 2 * count
    end = palette_end + stream_size
    if decoded_size != 2 * pixels or not count or not stream_size or end > len(raw):
        fail('layout', 'WCG palette or bitstream exceeds the plane bounds')
    palette = from_le(raw[begin:palette_end])
    read = Reader(memoryview(raw)[palette_end:end]).read
    prefix, escape = palette_layout(count)
    result = array('H')
    produced = 0
    while produced < pixels:
        run = 1
        width = read(prefix)
        if width == 0:
            run = read(4) + 2
            width = read(prefix)
        if not width:
            fail('layout', 'WCG run is missing its palette index width')
        if width == escape:
            while read(1):
                width += 1
                if width > 16:
                    fail('layout', 'WCG palette index exceeds 16 bits')
        index = read(1) if width == 1 else (1 << (width - 1)) | read(width - 1)
        if index >= count or produced + run > pixels:
            fail('layout', 'WCG palette index or run exceeds its bounds')
        value = palette[index]
        if run == 1:
            result.append(value)
        else:
            result.extend((value,) * run)
        produced += run
    return to_le(result), hint, end


def unpack(raw, *, embedded=False, palette_layout=index_layout):
    if type(raw) is not bytes or not HEADER.size <= len(raw) <= LIMIT:
        fail('limit', 'WCG input exceeds the native byte bound')
    magic, width, height = HEADER.unpack_from(raw)
    prefix_ok = magic[:6] == MAGIC[:6] if embedded else magic in (MAGIC, ALTERNATE_MAGIC)
    if not prefix_ok or not width or not height or width * height > MAX_PIXELS:
        fail('layout', 'WCG requires the qualified two-plane header and bounded dimensions')
    ra, h1, offset = decode_plane(raw, HEADER.size, width * height, palette_layout=palette_layout)
    bg, h2, end = decode_plane(raw, offset, width * height, palette_layout=palette_layout)
    if end != len(raw):
        fail('layout', 'WCG plane data does not fill the native file')
    rgba = bytearray(4 * width * height)
    rgba[::4] = ra[::2]
    rgba[1::4] = bg[1::2]
    rgba[2::4] = bg[::2]
    rgba[3::4] = ra[1::2].translate(INVERT)
    return width, height, bytes(rgba), (h1, h2)


INVERT = bytes(reversed(range(256)))


def encode_plane(data, hint, *, palette_layout=index_layout):
    pixels = from_le(data)
    freq = Counter(pixels)
    if len(freq) > 65535:
        fail('palette', 'WCG plane cannot represent all 65,536 color pairs')
    palette = [word for word, count in freq.most_common()]
    indices = {word: i for i, word in enumerate(palette)}
    prefix, escape = palette_layout(len(palette))
    writer = Writer()
    pos = 0
    while pos < len(pixels):
        word = pixels[pos]
        index = indices[word]
        width = max(1, index.bit_length())
        run = 1
        while run < 17 and pos + run < len(pixels) and pixels[pos + run] == word:
            run += 1
        if run > 1:
            writer.write(0, prefix)
            writer.write(run - 2, 4)
        writer.write(min(width, escape), prefix)
        if width >= escape:
            extension = width - escape
            writer.write(((1 << extension) - 1) << 1, extension + 1)
        tail = max(1, width - 1)
        writer.write(index & ((1 << tail) - 1), tail)
        pos += run
    data = writer.finish()
    return PLANE.pack(2 * len(pixels), len(data), len(palette), hint) + to_le(palette) + data


def pack(width, height, rgba, hints, *, magic=MAGIC, palette_layout=index_layout):
    ra, bg = bytearray(2 * width * height), bytearray(2 * width * height)
    ra[::2], ra[1::2] = rgba[::4], rgba[3::4].translate(INVERT)
    bg[::2], bg[1::2] = rgba[2::4], rgba[1::4]
    raw = (HEADER.pack(magic, width, height)
           + encode_plane(ra, hints[0], palette_layout=palette_layout)
           + encode_plane(bg, hints[1], palette_layout=palette_layout))
    if len(raw) > LIMIT:
        fail('limit', 'WCG rebuilt native image exceeds its byte bound')
    if unpack(raw, embedded=magic not in (MAGIC, ALTERNATE_MAGIC), palette_layout=palette_layout) != (width, height, rgba, hints):
        fail('verify', 'WCG reconstructed pixels or plane hints differ')
    return raw


class LiarWcg:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True
    _unpack = staticmethod(unpack)
    _pack = staticmethod(pack)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the explicit plain WCG variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, rgba, hints = self._unpack(raw)
        frame = ImageFrame('image', encode_rgba_png(width, height, rgba), width, height)
        return ImageDocument(self.codec_id, raw, (frame,), (width, height, hints))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('snapshot', 'WCG rebuild requires a native image snapshot and replacement mapping')
        baseline = self.decode(document.raw, config)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'WCG source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {'image'}:
            fail('key', 'WCG replacement references an unknown image')
        if not changes:
            return baseline.raw
        width, height, rgba = decode_png_rgba(changes['image'])
        if (width, height) != baseline.state[:2]:
            fail('geometry', 'WCG edits must retain native dimensions')
        if rgba == self._unpack(baseline.raw)[2]:
            return baseline.raw
        return self._pack(width, height, rgba, baseline.state[2], magic=baseline.raw[:8])


