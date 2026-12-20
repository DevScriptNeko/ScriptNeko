# SPDX-License-Identifier: GPL-3.0-only
"""TAISHO x ALICE. Only indexed mode-1 EPA and the plain GAME.ini caption."""
import struct
from collections.abc import Mapping
from scriptneko.sdk import (Document, Unit, FormatError, ImageDocument, ImageFrame,
                            GameAssetError, decode_png_rgba, encode_rgba_png)

PAL = {'variant': 'epa-mode1-indexed8-fixed-bgr-v1'}
INI = {'variant': 'gametitle-cp932-crlf-v1'}
PREFIX = b'gametitle="'
END = b'"\r\nicon="icon.ico"\r\n'


class Title:
    api_version = 1
    format_id = 'vn_alice_assets:caption'
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != INI:
            raise FormatError('config', 'Choose the declared GAME.ini variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if (type(raw) is not bytes or not 1 <= len(raw)-len(PREFIX)-len(END) <= 63
                or not raw.startswith(PREFIX) or not raw.endswith(END)):
            raise FormatError('variant', 'Expected the original two-record GAME.ini layout')
        middle = raw[len(PREFIX):-len(END)]
        try:
            title = middle.decode('cp932')
            if title.encode('cp932') != middle:
                raise FormatError('encoding', 'Ambiguous CP932 spelling')
        except UnicodeError as exc:
            raise FormatError('encoding', 'Invalid CP932 caption') from exc
        if not title.strip() or any((not c.isprintable() and c != '\u3000') or c in '"\\/%#;' for c in title):
            raise FormatError('caption', 'Only plain single-line caption text is supported')
        return Document(self.format_id, raw, (Unit('gametitle', title),), None)

    def render(self, document, translations, config):
        if (type(document) is not Document or self.parse(document.raw, config) != document
                or not isinstance(translations, Mapping) or set(translations) - {'gametitle'}):
            raise FormatError('snapshot', 'Expected the original caption and known field')
        value = translations.get('gametitle', document.units[0].source)
        if type(value) is not str or len(value) > 63:
            raise FormatError('caption', 'The caption must fit in 63 CP932 bytes')
        try:
            out = PREFIX + value.encode('cp932') + END
        except UnicodeError as exc:
            raise FormatError('encoding', 'Caption must round-trip in CP932') from exc
        if self.parse(out, config).units[0].source != value:
            raise FormatError('encoding', 'Caption cannot round-trip in CP932')
        return out


def reject(reason):
    raise GameAssetError('indexed_epa', reason)


def unpack(raw):
    if (type(raw) is not bytes or not 786 <= len(raw) <= 16*1024**2
            or raw[:8] != b'EP\x01\x01\0\0\0\0'):
        reject('Expected a bounded indexed mode-1 EPA file')
    w, h = struct.unpack_from('<II', raw, 8)
    count = w * h
    if not (1 <= w <= 8192 and 1 <= h <= 8192 and count <= 4_194_304):
        reject('Invalid indexed image dimensions')
    distances = (0,1,w,w+1,2,w-1,2*w,3,2*w+2,w+2,2*w+1,2*w-1,2*w-2,w-2,3*w,4)
    lut = tuple(raw[i:i+3][::-1] for i in range(16, 784, 3))
    pos, data = 784, bytearray()
    while len(data) < count:
        if pos >= len(raw):
            reject('Missing compressed data')
        code = raw[pos]
        pos += 1
        if code < 16:
            if not 0 < code <= min(count-len(data), len(raw)-pos):
                reject('Invalid literal length')
            data.extend(raw[pos:pos+code])
            pos += code
        else:
            delta, size = distances[code >> 4], code & 7
            if code & 8:
                if pos >= len(raw):
                    reject('Missing run length')
                size = (size << 8) | raw[pos]
                pos += 1
            if not 1 <= delta <= len(data) or not 1 <= size <= count-len(data):
                reject('Invalid back-reference')
            begin = len(data)-delta
            block = data[begin:begin+size]
            data.extend((block * ((size + len(block)-1)//len(block)))[:size])
    if pos != len(raw):
        reject('Unexpected bytes after the indexed raster')
    indices = bytes(data)
    rgba = bytearray(count*4)
    for channel in range(3):
        rgba[channel::4] = indices.translate(bytes(rgb[channel] for rgb in lut))
    rgba[3::4] = b'\xff' * count
    return w, h, lut, indices, bytes(rgba)


class Palette:
    api_version = 1
    version = '1.0.0'
    codec_id = 'vn_alice_assets:epa8'
    parallel_decode = True
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != PAL:
            reject('Select the explicit indexed EPA variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, _, _, rgba = unpack(raw)
        png = encode_rgba_png(width, height, rgba)
        return ImageDocument(self.codec_id, raw, (ImageFrame('image', png, width, height),), state=None)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or document.api_version != 1 or document.state is not None
                or type(document.frames) is not tuple or len(document.frames) != 1
                or not isinstance(replacements, Mapping) or set(replacements)-{'image'}):
            reject('Invalid indexed image snapshot or key')
        w,h,lut,indices,rgba = unpack(document.raw)
        frame = document.frames[0]
        if (type(frame) is not ImageFrame or frame.frame_id != 'image' or frame.state is not None
                or (frame.width,frame.height) != (w,h) or type(frame.png) is not bytes
                or decode_png_rgba(frame.png) != (w,h,rgba)):
            reject('The source image changed')
        if not replacements:
            return document.raw
        png = replacements['image']
        if type(png) is not bytes:
            reject('Expected a PNG byte string')
        rw,rh,pixels = decode_png_rgba(png)
        if (rw,rh) != (w,h) or pixels[3::4] != b'\xff' * (w*h):
            reject('Retain original dimensions and opaque pixels')
        if pixels == rgba:
            return document.raw
        palette = {}
        for idx,rgb in enumerate(lut):
            palette.setdefault(rgb, idx)
        target = bytearray(indices)
        for i in range(0,len(pixels),4):
            rgb = pixels[i:i+3]
            if rgb != rgba[i:i+3]:
                if rgb not in palette:
                    reject('Use only colors already in the original palette')
                target[i//4] = palette[rgb]
        out = bytearray(document.raw[:784])
        for i in range(0,len(target),15):
            run = target[i:i+15]
            out.append(len(run))
            out.extend(run)
        out = bytes(out)
        if unpack(out)[4] != pixels:
            reject('Pixel verification failed')
        return out


def setup(context):
    context.register_image_codec(Palette())
    context.register_format(Title())
