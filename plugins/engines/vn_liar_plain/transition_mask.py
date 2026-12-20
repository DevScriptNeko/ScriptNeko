# SPDX-License-Identifier: GPL-3.0-only
"""Grayscale authoring for the exact RScript transition-alpha BMP layout."""

from collections.abc import Mapping
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

ID = 'vn_liar_plain:gahkthun-transition-mask'
VARIANT = 'gahkthun-msk-blue-alpha-v1'
FRAME = 'image'
WIDTH, HEIGHT = 1024, 768
PIXELS = WIDTH * HEIGHT
FILE = Struct('<2sIHHI')
DIB = Struct('<IiiHHIIiiII')


def fail(code, message):
    raise GameAssetError(code, message)


def layout(raw):
    if type(raw) is not bytes or len(raw) < FILE.size + DIB.size:
        fail('variant', 'Transition mask is missing its BMP header')
    magic, total, reserved1, reserved2, offset = FILE.unpack_from(raw)
    size, width, height, planes, bits, compression, declared, _, _, colors, important = DIB.unpack_from(raw, FILE.size)
    if bits not in (8, 24, 32):
        fail('variant', 'Transition mask requires native indexed8, BGR24 or BGRA32 rows')
    step = bits // 8
    expected_offset = FILE.size + DIB.size + (1024 if step == 1 else 0)
    if (magic != b'BM' or size != DIB.size or len(raw) != total or reserved1 or reserved2
            or (width, height, planes, compression) != (WIDTH, HEIGHT, 1, 0)
            or offset != expected_offset or declared != PIXELS * step + 2 or len(raw) != offset + declared
            or raw[-2:] != b'\x00\x00' or colors not in ((0, 256) if step == 1 else (0,))
            or important != 0):
        fail('variant', 'Transition mask requires the exact bottom-up counted-trailer BMP layout')
    return offset, step


def reverse_rows(samples):
    return b''.join(samples[start:start + WIDTH] for start in range(PIXELS - WIDTH, -1, -WIDTH))


def source_projection(raw, offset, step):
    blue = raw[offset:-2:step]
    return reverse_rows(blue.translate(raw[54:offset:4]) if step == 1 else blue)


def render_mask_png(mask):
    expanded = bytearray(b'\xff') * (PIXELS * 4)
    for channel in range(3):
        expanded[channel::4] = mask
    return encode_rgba_png(WIDTH, HEIGHT, bytes(expanded))


def indexed_palettes(native_indices, grayscale):
    # One blue entry controls every pixel with the same native index.
    edits = dict(zip(native_indices, grayscale, strict=True))
    if any(edits[index] != value for index, value in zip(native_indices, grayscale, strict=True)):
        fail('palette', 'Pixels sharing a native palette index must receive the same mask value')
    return edits


class GahkthunTransitionMask:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact Gahkthun transition mask variant')

    def decode(self, raw, config):
        self.validate_config(config)
        offset, step = layout(raw)
        view = render_mask_png(source_projection(raw, offset, step))
        return ImageDocument(ID, raw, (ImageFrame(FRAME, view, WIDTH, HEIGHT),), (offset, step))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('snapshot', 'Transition mask rebuild requires its native snapshot and a replacement mapping')
        baseline = self.decode(document.raw, config)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'Transition mask snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {FRAME}:
            fail('key', 'Transition mask replacement references an unknown frame')
        if not changes:
            return baseline.raw
        width, height, rgba = decode_png_rgba(changes[FRAME])
        if (width, height) != (WIDTH, HEIGHT):
            fail('geometry', 'Transition mask previews must retain the native 1024 by 768 dimensions')
        gray = rgba[0::4]
        if gray != rgba[1::4] or gray != rgba[2::4] or rgba[3::4].count(255) != PIXELS:
            fail('channel', 'Transition mask replacement must be an opaque grayscale PNG')

        original = baseline.raw
        offset, step = baseline.state
        if gray == source_projection(original, offset, step):
            return original
        raw = bytearray(original)
        target = reverse_rows(gray)
        if step == 1:
            for index, value in indexed_palettes(original[offset:-2], target).items():
                raw[54 + index * 4] = value
        else:
            raw[offset:-2:step] = target
        result = bytes(raw)
        if source_projection(result, offset, step) != gray:
            fail('verify', 'Rebuilt native transition alpha differs from the approved grayscale preview')
        return result
