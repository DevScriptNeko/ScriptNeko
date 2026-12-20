# SPDX-License-Identifier: GPL-3.0-only
"""Editable Polish glyph masks in the witnessed Study Steady BMF fonts."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import Struct
from unicodedata import normalize

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .eri_gamma import SECTION, fail
from .eri_two_frames import fields

CONFIG = {'variant': 'study-steady-bmf-polish-slots'}
LETTERS = 'ĄĆĘŁŃÓŚŹŻąćęłńóśźż'
MAGIC = b'Entis\x1a\0\0\x00 \x00\x04\0\0\0\0' + b'EntisGLS4 bitmap font file'.ljust(40, b'\0') + bytes(8)
ENTRY = Struct('<II')
METRICS = Struct('<5i')
U32 = Struct('<I')


@dataclass(frozen=True)
class Glyph:
    offset: int
    end: int
    metrics: tuple[int, ...]
    pixels: bytes


def read_glyph(raw, offset, limit):
    if offset < 0 or offset + METRICS.size > limit:
        fail('layout', 'The BMF glyph offset is out of bounds')
    metrics = METRICS.unpack_from(raw, offset)
    width, height = metrics[-2:]
    stop = offset + METRICS.size + width * height
    end = (stop + 3) & ~3
    if not 1 <= width <= 512 or not 1 <= height <= 512 or end > limit:
        fail('layout', 'The BMF glyph has invalid bitmap dimensions')
    return Glyph(offset, end, metrics, raw[offset + METRICS.size:stop])


def layout(raw):
    if type(raw) is not bytes or not len(MAGIC) < len(raw) <= 48 * 1024**2 or not raw.startswith(MAGIC):
        fail('layout', 'Expected a bounded Study Steady BMF font')
    records = tuple(fields(raw, len(MAGIC), len(raw)))
    if len(records) not in (2, 7):
        fail('layout', 'Expected one or six BMF glyph catalogs')
    *catalogs, graphic = records
    tag, start, size = graphic
    if tag != b'fontgrph':
        fail('layout', 'Expected the BMF glyph bitmap section')
    glyphs, directory = [], []
    for tag, offset, length in catalogs:
        if tag != b'fontentr' or length != 60 + 13315 * ENTRY.size or U32.unpack_from(raw, offset+56)[0] != 13315:
            fail('layout', 'Expected the original BMF glyph catalog geometry')
        first = offset + 60
        catalog = {}
        previous = -1
        for i, (codepoint, position) in enumerate(ENTRY.iter_unpack(memoryview(raw)[first:offset+length])):
            if not previous < codepoint <= 0x10ffff or position % 4:
                fail('layout', 'The BMF catalog is out of order or unaligned')
            previous = codepoint
            glyph = read_glyph(raw, start + position, start + size)
            catalog[codepoint] = glyph
            directory.append((glyph.offset, glyph.end, first + i * ENTRY.size + 4))
        glyphs.append(catalog)
    directory.sort()
    if (directory[0][0] != start or directory[-1][1] != start + size
            or any(a[1] > b[0] for a, b in zip(directory, directory[1:]))):
        fail('layout', 'BMF glyph ranges overlap or do not cover the expected extent')
    return start, directory, glyphs


def selected(catalogs):
    for i, catalog in enumerate(catalogs):
        for letter in LETTERS:
            codepoint = ord(letter)
            glyph = catalog.get(codepoint)
            if glyph is None:
                fail('layout', 'The BMF catalog lacks a Polish glyph slot')
            metrics, pixels = glyph.metrics, glyph.pixels
            if metrics[-2:] == (1, 1) and not any(pixels):
                base = catalog.get(ord(normalize('NFD', letter)[0]))
                if base is None or not any(base.pixels):
                    fail('layout', 'A blank BMF slot lacks its base glyph')
                metrics = base.metrics
                pixels = bytes(metrics[-2] * metrics[-1])
            yield f'catalog-{i+1}-u{codepoint:04x}', glyph, metrics, pixels


def expand(pixels):
    rgba = bytearray(len(pixels) * 4)
    rgba[0::4] = rgba[1::4] = rgba[2::4] = pixels
    rgba[3::4] = bytes((255,)) * len(pixels)
    return bytes(rgba)


class BmfPolishGlyphs:
    api_version = 1
    codec_id = 'vn_entis_plain:bmf-polish-glyphs'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the Study Steady Polish BMF font slots')

    def decode(self, raw, config):
        self.validate_config(config)
        _, _, catalogs = layout(raw)
        frames = []
        for name, _, metrics, pixels in selected(catalogs):
            width, height = metrics[-2:]
            frames.append(ImageFrame(name, encode_rgba_png(width, height, expand(pixels)), width, height))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('snapshot', 'Expected the original BMF glyph snapshot')
        baseline = self.decode(document.raw, config)
        if document != baseline or document.state is not None:
            fail('snapshot', 'The BMF glyph snapshot changed')
        if replacements.keys() - {frame.frame_id for frame in baseline.frames}:
            fail('unknown_frame', 'The replacement includes an unknown BMF glyph')
        if not replacements:
            return baseline.raw
        start, directory, catalogs = layout(baseline.raw)
        changes = {}
        for name, glyph, metrics, before in selected(catalogs):
            if name not in replacements:
                continue
            width, height, rgba = decode_png_rgba(replacements[name])
            if (width, height) != metrics[-2:]:
                fail('dimensions', 'BMF replacements must retain the projected glyph dimensions')
            pixels = rgba[0::4]
            if pixels != rgba[1::4] or pixels != rgba[2::4] or rgba[3::4].count(255) != width * height:
                fail('representation', 'BMF glyphs require opaque grayscale masks')
            if pixels != before:
                record = METRICS.pack(*metrics) + pixels
                changes[glyph.offset] = record + bytes(-len(record) % 4)
        if not changes:
            return baseline.raw
        prefix, output = bytearray(baseline.raw[:start]), bytearray()
        cursor = start
        for offset, end, field in directory:
            output.extend(baseline.raw[cursor:offset])
            U32.pack_into(prefix, field, len(output))
            if offset in changes:
                output.extend(changes[offset])
                cursor = end
            else:
                cursor = offset
        output.extend(baseline.raw[cursor:])
        SECTION.pack_into(prefix, start-SECTION.size, b'fontgrph', len(output))
        return bytes(prefix+output)
