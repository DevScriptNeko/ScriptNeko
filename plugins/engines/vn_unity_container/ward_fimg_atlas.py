# SPDX-License-Identifier: GPL-3.0-only
"""Isolated SDK image codec for deterministic Ward FIMG atlas views."""
from collections.abc import Mapping
from dataclasses import dataclass

from .ward_fimg import decode
from .freeze import configuration, mapping
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CODEC_ID = 'vn_unity_container:ward-fimg-atlas'
VARIANT = 'ward-unity-56-fixed-glyph-atlas-v1'
PAGE_LIMIT = 64
GLYPHS_PER_PAGE = 128
PAGE_WIDTH = 768
PADDING = 2
MAX_PNG = 8 * 1024**2


def fail(message):
    raise GameAssetError('fimg_atlas', message)


@dataclass(frozen=True, slots=True)
class Placement:
    code_unit: int
    offset: int
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Page:
    key: str
    width: int
    height: int
    placements: tuple[Placement, ...]


def place(font):
    glyphs = sorted((glyph for glyph in font.glyphs if glyph.size), key=lambda glyph: glyph.code_unit)
    pages = []
    for offset in range(0, len(glyphs), GLYPHS_PER_PAGE):
        x, y, row_height, used_width = PADDING, PADDING, 0, PADDING
        positions = []
        for glyph in glyphs[offset:offset + GLYPHS_PER_PAGE]:
            if x + glyph.width + PADDING > PAGE_WIDTH:
                x, y, row_height = PADDING, y + row_height + PADDING, 0
            positions.append(Placement(glyph.code_unit, glyph.offset, x, y, glyph.width, glyph.height))
            x += glyph.width + PADDING
            used_width = max(used_width, x)
            row_height = max(row_height, glyph.height)
        pages.append(Page(f'page-{len(pages) + 1:03d}', used_width, y + row_height + PADDING, tuple(positions)))
    if not 1 <= len(pages) <= PAGE_LIMIT:
        fail('Font requires a bounded nonempty collection of atlas pages')
    return tuple(pages)


def render(font, page):
    rgba = bytearray(page.width * page.height * 4)
    for glyph in page.placements:
        for row in range(glyph.height):
            source = font.image_start + glyph.offset + row * glyph.width
            gray = font.native[source:source + glyph.width]
            pixel = ((glyph.y + row) * page.width + glyph.x) * 4
            end = pixel + glyph.width * 4
            for channel in range(3):
                rgba[pixel + channel:end:4] = gray
            rgba[pixel + 3:end:4] = b'\xff' * glyph.width
    return bytes(rgba)


def apply_page(font, page, png, changed):
    width, height, raw = decode_png_rgba(png)
    if (width, height) != (page.width, page.height):
        fail('Atlas page dimensions must remain identical')
    rgba = bytearray(raw)
    for glyph in page.placements:
        for row in range(glyph.height):
            start = ((glyph.y + row) * page.width + glyph.x) * 4
            end = start + glyph.width * 4
            gray = rgba[start:end:4]
            if (gray != rgba[start + 1:end:4] or gray != rgba[start + 2:end:4]
                    or rgba[start + 3:end:4] != b'\xff' * glyph.width):
                fail('Glyph regions require opaque grayscale pixels')
            source = font.image_start + glyph.offset + row * glyph.width
            changed[source:source + glyph.width] = gray
            rgba[start:end] = bytes(end - start)
    if any(rgba):
        fail('Atlas padding must remain transparent black')


class WardFimgAtlas:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC_ID
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping):
            fail('Select the exact Ward fixed glyph atlas variant')
        try:
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Cannot capture Ward FIMG configuration') from error
        if dict(config) != {'variant': VARIANT}:
            fail('Select the exact Ward fixed glyph atlas variant')

    def decode(self, raw, config):
        self.validate_config(config)
        font = decode(raw)
        pages = place(font)
        frames = []
        for page in pages:
            self.check()
            png = encode_rgba_png(page.width, page.height, render(font, page))
            frames.append(ImageFrame(page.key, png, page.width, page.height, page))
        return ImageDocument(self.codec_id, raw, tuple(frames), pages)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id:
            fail('Expected a Ward FIMG atlas image document')
        try:
            replacements = mapping(replacements, PAGE_LIMIT)
        except ValueError as error:
            raise GameAssetError('mapping', 'Cannot capture Ward FIMG replacements') from error
        canonical = self.decode(document.raw, config)
        if (canonical != document or canonical.state != document.state
                or any(actual.state != expected.state
                       for actual, expected in zip(document.frames, canonical.frames, strict=True))):
            fail('Atlas snapshots must match canonical native views')
        if not replacements:
            return canonical.raw
        font = decode(canonical.raw)
        pages = {page.key: page for page in canonical.state}
        changed = bytearray(canonical.raw)
        for key, png in replacements.items():
            if type(key) is not str or key not in pages or type(png) is not bytes or len(png) > MAX_PNG:
                fail('Unknown atlas page or oversized replacement PNG')
            self.check()
            apply_page(font, pages[key], png, changed)
        self.check()
        return bytes(changed)
