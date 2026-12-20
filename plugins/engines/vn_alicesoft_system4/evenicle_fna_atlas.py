# SPDX-License-Identifier: GPL-3.0-only
"""Project Evenicle glyphs into bounded atlas pages with a strict binary palette."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .evenicle_fna_carrier import bitmap, index, render


CONFIG = {'variant': 'evenicle-steam-fna-20-faces-fixed-metrics-v1'}
BLACK, WHITE = b'\0\0\0\xff', b'\xff'*4
PALETTE = (BLACK, WHITE)
EXPAND = tuple(b''.join(PALETTE[(value >> bit) & 1] for bit in range(7,-1,-1)) for value in range(256))
COLUMNS = 16
PAGE_SIZE = 128


@dataclass(frozen=True)
class Page:
    key: str
    glyphs: tuple
    step: int
    width: int
    height: int

    def placements(self):
        for index, glyph in enumerate(self.glyphs):
            row, column = divmod(index, COLUMNS)
            yield glyph, (row*(glyph.height+1)*self.width+column*self.step)*4


@dataclass(frozen=True)
class Snapshot:
    raw_sha256: str
    frames: tuple


def pages(raw):
    _, metrics, slots = index(raw)
    faces = {key:[] for key in metrics}
    for glyph in slots.values():
        if glyph.start:
            faces[glyph.key[:2]].append(glyph)
    for (family,face), glyphs in faces.items():
        height, _, _ = metrics[family,face]
        step = max(g.width for g in glyphs)+1
        for start in range(0, len(glyphs), PAGE_SIZE):
            group = tuple(glyphs[start:start+PAGE_SIZE])
            rows = (len(group)+COLUMNS-1)//COLUMNS
            yield Page(f'family-{family+1}-face-{face+1}-page-{start//PAGE_SIZE+1}',
                       group, step, step*COLUMNS, rows*(height+1))


def rgba_sheet(raw, page, overrides):
    sheet = bytearray(page.width*page.height*4)
    for glyph, start in page.placements():
        bits = overrides.get(glyph.key)
        if bits is None:
            bits, _ = bitmap(raw, glyph)
        row_bytes = (glyph.width+7)//8
        for row in range(glyph.height):
            position = start+(glyph.height-1-row)*page.width*4
            cells = bits[row*glyph.stride:row*glyph.stride+row_bytes]
            sheet[position:position+glyph.width*4] = b''.join(map(EXPAND.__getitem__, cells))[:glyph.width*4]
    return bytes(sheet)


def bits_in_sheet(raw, page, pixels):
    overrides = {}
    for glyph, start in page.placements():
        original, _ = bitmap(raw, glyph)
        bits = bytearray(original)
        for y in range(glyph.height):
            position = start+(glyph.height-1-y)*page.width*4
            channel = pixels[position:position+glyph.width*4:4]
            for x, value in enumerate(channel):
                byte = y*glyph.stride+x//8
                flag = 1 << (7-x%8)
                if value == 255:
                    bits[byte] |= flag
                else:
                    bits[byte] &= 255 ^ flag
        overrides[glyph.key] = bytes(bits)
    if rgba_sheet(raw, page, overrides) != pixels:
        raise GameAssetError('palette', 'FNA accepts opaque black and white inside glyphs and unchanged transparent spacing')
    return overrides


class EvenicleFontAtlas:
    api_version = 1
    codec_id = 'vn_alicesoft_system4:evenicle-fna-atlas'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the exact Evenicle font atlas layout')

    def decode(self, raw, config):
        self.validate_config(config)
        try:
            frames = tuple(ImageFrame(page.key, encode_rgba_png(page.width, page.height, rgba_sheet(raw,page,{})),
                                      page.width, page.height) for page in pages(raw))
        except ValueError as error:
            raise GameAssetError('layout', 'The Evenicle font bank has an unsupported native layout') from error
        return ImageDocument(self.codec_id, raw, frames, Snapshot(sha256(raw).hexdigest(),
            tuple(sha256(frame.png).hexdigest() for frame in frames)))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.state) is not Snapshot or not isinstance(replacements, Mapping)):
            raise GameAssetError('snapshot', 'Expected a native Evenicle font bank snapshot')
        raw = document.raw
        try:
            layout = {page.key:page for page in pages(raw)}
        except ValueError as error:
            raise GameAssetError('layout', 'The Evenicle font bank has an unsupported native layout') from error
        frame_sizes = [(frame.frame_id,frame.width,frame.height) for frame in document.frames]
        if (document.state.raw_sha256 != sha256(raw).hexdigest()
                or frame_sizes != [(page.key,page.width,page.height) for page in layout.values()]
                or document.state.frames != tuple(sha256(frame.png).hexdigest() for frame in document.frames)):
            raise GameAssetError('snapshot', 'Original Evenicle font atlas frames changed')
        if not replacements.keys() <= layout.keys():
            raise GameAssetError('unknown_frame', 'Unknown Evenicle font atlas frame')
        overrides = {}
        for key, png in replacements.items():
            page = layout[key]
            width, height, pixels = decode_png_rgba(png)
            if (width, height) != (page.width, page.height):
                raise GameAssetError('dimensions', 'FNA atlas dimensions must match the original page')
            overrides.update(bits_in_sheet(raw, page, pixels))
        try:
            return render(raw, overrides)
        except ValueError as error:
            raise GameAssetError('image', 'FNA edit changes native glyph placement or padding') from error
