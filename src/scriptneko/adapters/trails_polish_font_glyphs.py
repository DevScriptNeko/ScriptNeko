# SPDX-License-Identifier: GPL-3.0-only
"""Generate and reopen the paired stock Trails FCV and BC7 glyph edits."""

from dataclasses import replace
from io import BytesIO

from PIL import Image, ImageDraw
from plugins.vn_falcom_trails import dds_surfaces as dds, plain_fpac_rebuild, wire_fpac
from plugins.vn_falcom_trails.dds_codec import view_image
from plugins.vn_falcom_trails.texture_blocks import encode_bc7
from . import trails_polish_font_fcv as fcv_font


POLISH = 'ąćęłńóśźżĄĆĘŁŃÓŚŹŻ'
BASE_LETTERS = dict(zip(POLISH, 'acelnoszzACELNOSZZ', strict=True))
CHANNELS = {0x100: 1, 0x200: 0}
EMPTY = (0, 0, 0, 255)


def read_member(path, name):
    stat = path.stat()
    with path.open('rb') as handle:
        members, _, _ = wire_fpac.directory(handle, stat.st_size)
        member, = (row for row in members if row.name == name)
        if not 0 < member.length <= 32 * 1024**2:
            raise ValueError('The verified font member exceeds its byte limit')
        raw = exact_read(handle, member.offset, member.length)
    current = path.stat()
    if current.st_size != stat.st_size or current.st_mtime_ns != stat.st_mtime_ns:
        raise ValueError('The stock font carrier changed during its read')
    return raw


def exact_read(file, offset, count):
    file.seek(offset)
    value = file.read(count)
    if len(value) != count:
        raise ValueError('Unexpected short read from FPAC member')
    return value

def make_glyphs(font):
    def build(base, letter, target):
        left,top,right,bottom = font.getbbox(target,anchor='ls')
        x0,y0,x1,y1 = font.getbbox(letter,anchor='ls')
        assert right>left and bottom>top and x1>x0 and y1>y0
        sx = (base.width-2)/(x1-x0)
        sy = (base.height-2)/(y1-y0)
        width = round(sx*(right-left))+2
        height = round(sy*(bottom-top))+2
        vertical = base.vertical+round(sy*(top-y0))
        assert 4<=width<=96 and 4<=height<=96 and 0<=vertical<96
        glyph = replace(base,width=width,height=height,vertical=vertical)
        pattern = Image.new('L',(right-left,bottom-top))
        ImageDraw.Draw(pattern).text((-left,-top),target,font=font,fill=255,anchor='ls')
        scaled = pattern.resize((width-2,height-2),Image.Resampling.LANCZOS)
        colored = sum(value>=128 for value in scaled.get_flattened_data())
        assert 5<colored<(width-2)*(height-2)-5
        monochrome = Image.new('1',(width,height))
        monochrome.paste(scaled.point(lambda value:255 if value>=128 else 0,'1'),(1,1))
        return glyph,monochrome

    return build

def patch_atlas(raw, surface, glyphs, masks):
    stride = surface.width // 4
    candidate = bytearray(raw)
    with view_image(raw, dds.BC7, surface) as original:
        expected_tiles = {}
        changed_blocks = []
        for glyph, mask in zip(glyphs, masks, strict=True):
            x, y = glyph.x, glyph.y
            padded_width = (glyph.width + 3) & ~3
            padded_height = (glyph.height + 3) & ~3
            tile = original.crop((x, y, x + padded_width, y + padded_height))
            if any(color != EMPTY for color in tile.get_flattened_data()):
                raise ValueError('The reserved glyph block contains existing texture pixels')
            color = (0, 255, 0, 255) if CHANNELS[glyph.plane] else (255, 0, 0, 255)
            tile.paste(color, (0, 0, glyph.width, glyph.height), mask)
            expected_tiles[(x, y, x + padded_width, y + padded_height)] = tile.tobytes()
            for dy in range(0, padded_height, 4):
                for dx in range(0, padded_width, 4):
                    block = tile.crop((dx, dy, dx + 4, dy + 4))
                    if all(pixel == EMPTY for pixel in block.get_flattened_data()):
                        continue
                    offset = surface.offset + (stride * ((y + dy) // 4) + (x + dx) // 4) * 16
                    candidate[offset:offset + 16] = encode_bc7(block.tobytes())
                    changed_blocks.append(offset)
    candidate = bytes(candidate)
    with view_image(candidate, dds.BC7, surface) as reopened:
        for bounds, expected in expected_tiles.items():
            assert reopened.crop(bounds).tobytes() == expected
    cursor = 0
    for offset in sorted(changed_blocks):
        assert offset >= cursor and raw[cursor:offset] == candidate[cursor:offset]
        assert raw[offset:offset + 16] != candidate[offset:offset + 16]
        cursor = offset + 16
    assert raw[cursor:] == candidate[cursor:]
    return candidate, len(changed_blocks)

def candidate_pair(font, font_path, atlas_path):
    atlas = read_member(atlas_path, 'asset/dx11/image/font_0.dds')
    glyph_factory = make_glyphs(font)
    family, (surface,) = dds.layout(atlas[:148], len(atlas))
    assert family == dds.BC7 and (surface.width, surface.height) == (4096, 4096)
    before = font_path.stat()
    with font_path.open('rb') as stream:
        (member,), _, _ = wire_fpac.directory(stream, before.st_size)
        assert member.name == 'asset/common/font/font_0.fnt'
        native = exact_read(stream, member.offset, member.length)
        existing = fcv_font.inspect(native, surface.width, surface.height)
        by_codepoint = {glyph.codepoint: glyph for glyph in existing}
        targets = [letter for letter in POLISH if ord(letter) not in by_codepoint]
        assert len(existing) == 7555 and len(targets) == 16
        y = (max(glyph.y + glyph.height for glyph in existing) + 3) & ~3
        x = 0
        updated = native
        glyphs, masks = [], []
        for letter in targets:
            donor = by_codepoint[ord(BASE_LETTERS[letter])]
            glyph = replace(donor, codepoint=ord(letter), x=x, y=y)
            glyph, mask = glyph_factory(glyph, BASE_LETTERS[letter], letter)
            if mask.mode != '1' or mask.size != (glyph.width, glyph.height):
                raise ValueError('The new glyph mask has the wrong layout')
            updated = fcv_font.insert(updated, surface.width, surface.height, glyph)
            glyphs.append(glyph)
            masks.append(mask)
            x += ((glyph.width + 3) & ~3) + 4
        output = BytesIO()
        plain_fpac_rebuild.rebuild(stream, output, before.st_size, {member.name: updated})
        extent = output.tell()
    assert font_path.stat().st_mtime_ns == before.st_mtime_ns
    assert font_path.stat().st_size == before.st_size
    output.seek(0)
    (reopened,), _, _ = wire_fpac.directory(output, extent)
    records = fcv_font.inspect(exact_read(output, reopened.offset, reopened.length), surface.width, surface.height)
    inserted = {glyph.codepoint for glyph in glyphs}
    assert len(records) == len(existing) + 16
    assert tuple(row for row in records if row.codepoint not in inserted) == existing
    assert set(row for row in records if row.codepoint in inserted) == set(glyphs)
    candidate, blocks = patch_atlas(atlas, surface, glyphs, masks)
    return updated, candidate
