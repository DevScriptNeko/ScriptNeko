# SPDX-License-Identifier: GPL-3.0-only
"""Exact Ciconia macOS ICNS with synchronized equivalent pixel frames."""

from collections.abc import Mapping
from struct import Struct

from .ciconia_icns_png import png_pixels, png_replace
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


HEADER = Struct('>4sI')
ORDER = (b'ic12', b'ic07', b'ic13', b'ic08', b'ic04', b'ic14', b'ic09', b'ic05', b'ic10', b'ic11', b'info')
LEGACY = {b'ic04': 16, b'ic05': 32}
PNG = {b'ic12': 64, b'ic07': 128, b'ic13': 256, b'ic14': 512, b'ic10': 1024, b'ic11': 32}
PAIRS = {b'ic13': b'ic08', b'ic14': b'ic09'}
CONFIG = {'variant': 'ciconia-icns-rgba-with-two-mirrored-representations-v1'}
MAX_BYTES = 8 * 1024**2


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


def family(raw):
    require(type(raw) is bytes and HEADER.size <= len(raw) <= MAX_BYTES and
            HEADER.unpack_from(raw) == (b'icns', len(raw)), 'image', 'Invalid bounded ICNS header')
    cursor = HEADER.size
    entries = {}
    for expected in ORDER:
        require(cursor + HEADER.size <= len(raw), 'image', 'Truncated ICNS entry')
        kind, size = HEADER.unpack_from(raw, cursor)
        require(kind == expected and HEADER.size < size <= len(raw) - cursor,
                'variant', 'Unexpected ICNS resource ordering or extent')
        entries[kind] = raw[cursor + HEADER.size:cursor + size]
        cursor += size
    require(cursor == len(raw) and all(entries[left] == entries[right] for left, right in PAIRS.items()),
            'variant', 'ICNS duplicate representations or trailing bytes differ')
    return entries


def argb_channels(raw, width):
    require(raw.startswith(b'ARGB'), 'variant', 'Expected legacy ARGB planes')
    offset = 4
    channels, commands = [], []
    count = width**2
    for _ in range(4):
        plane, start = bytearray(), offset
        while len(plane) < count:
            require(offset < len(raw), 'image', 'Truncated ICNS ARGB run')
            tag = raw[offset]
            offset += 1
            repeat = tag >= 128
            size = tag - 125 if repeat else tag + 1
            encoded_size = 1 if repeat else size
            require(size <= count - len(plane) and encoded_size <= len(raw) - offset,
                    'image', 'ICNS ARGB run exceeds source or plane')
            encoded = raw[offset:offset + encoded_size]
            plane.extend(encoded * size if repeat else encoded)
            offset += encoded_size
        channels.append(bytes(plane))
        commands.append(raw[start:offset])
    require(offset == len(raw), 'image', 'Unexpected bytes after ICNS ARGB planes')
    return channels, commands


def argb_pixels(raw, width):
    (alpha, red, green, blue), _ = argb_channels(raw, width)
    return b''.join(bytes(pixel) for pixel in zip(red, green, blue, alpha, strict=True))


def replace_argb(raw, width, rgba):
    previous, blocks = argb_channels(raw, width)
    for index, channel in enumerate((3, 0, 1, 2)):
        plane = rgba[channel::4]
        if plane == previous[index]:
            continue
        blocks[index] = b''.join(bytes([len(plane[start:start + 128]) - 1]) + plane[start:start + 128]
                                 for start in range(0, len(plane), 128))
    return b'ARGB' + b''.join(blocks)


def shape(size):
    return size, size, 4, (b'sRGB',)


class CiconiaMacIcon:
    api_version = 1
    codec_id = 'vn_nknoevl_extra:ciconia-macos-icns'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and config == CONFIG, 'config', 'Select the exact Ciconia ICNS variant')

    def decode(self, raw, config):
        self.validate_config(config)
        entries = family(raw)
        frames = []
        for kind, payload in entries.items():
            if kind in PNG:
                size = PNG[kind]
                pixels = png_pixels(payload, shape(size))
            elif kind in LEGACY:
                size = LEGACY[kind]
                pixels = argb_pixels(payload, size)
            else:
                continue
            frames.append(ImageFrame(kind.decode('ascii'), encode_rgba_png(size, size, pixels), size, size))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id == self.codec_id and
                isinstance(replacements, Mapping), 'contract', 'Select an original ICNS image document')
        original = self.decode(document.raw, config)
        require(document.frames == original.frames, 'contract', 'The ICNS image snapshot differs from the source')
        require(replacements.keys() <= {frame.frame_id for frame in original.frames}, 'unknown_frame', 'Unknown ICNS frame')
        raw = document.raw
        entries = family(raw)
        for frame in original.frames:
            if frame.frame_id not in replacements:
                continue
            width, height, pixels = decode_png_rgba(replacements[frame.frame_id])
            require((width, height) == (frame.width, frame.height), 'dimensions', 'Keep original ICNS frame dimensions')
            before = decode_png_rgba(frame.png)[2]
            require(pixels[3::4] == before[3::4], 'alpha', 'Keep the original ICNS alpha plane')
            if before == pixels:
                continue
            kind = frame.frame_id.encode('ascii')
            if kind in LEGACY:
                entries[kind] = replace_argb(entries[kind], width, pixels)
                reopened = argb_pixels(entries[kind], width)
            else:
                entries[kind] = png_replace(entries[kind], shape(width), before, pixels)
                reopened = png_pixels(entries[kind], shape(width))
                if kind in PAIRS:
                    entries[PAIRS[kind]] = entries[kind]
            require(reopened == pixels, 'nonrepresentable', 'Fresh ICNS pixels differ from the replacement')
        blob = b''.join(HEADER.pack(kind, HEADER.size + len(payload)) + payload for kind, payload in entries.items())
        require(HEADER.size + len(blob) <= MAX_BYTES, 'limit', 'The rebuilt ICNS exceeds its variant size bound')
        return HEADER.pack(b'icns', HEADER.size + len(blob)) + blob
