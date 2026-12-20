# SPDX-License-Identifier: GPL-3.0-only
"""Private local authoring candidate for the exact 18 EXF1 Polish aliases."""

from hashlib import sha256
from io import BytesIO
from struct import pack_into, unpack_from

from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version
from PIL.features import version as feature_version

from . import death_mark_font_stock as stock
from plugins.vn_death_mark_exgr import native_exf1 as exf1


UPSTREAM = 'https://raw.githubusercontent.com/google/fonts/5026800714d07231937d92eb4cceabf06e05d74e/ofl/notosans/'
DONOR_URL = UPSTREAM + 'NotoSans%5Bwdth%2Cwght%5D.ttf'
NOTICE_URL = UPSTREAM + 'OFL.txt'
DONOR_SHA = 'bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d'
NOTICE_SHA = 'cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a'
RASTER_VERSION = ('12.3.0', '2.14.3')
POLISH = dict(zip('ĄĆĘŁŃÓŚŹŻąćęłńóśźż', 'ACELNOSZZacelnoszz', strict=True))
NATIVE = dict(zip('ĄĆĘŁŃÓŚŹŻąćęłńóśźż', (
    0x859f, 0x85ba, 0x85bc, 0x85a1, 0x85bf, 0x8569, 0x85a3, 0x85a7, 0x85a9,
    0x85aa, 0x85c9, 0x85cb, 0x85ac, 0x85cf, 0x8589, 0x85ae, 0x85b3, 0x85b6,
), strict=True))


def digest(data):
    return sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def donor(font_bytes, notice_bytes):
    require(type(font_bytes) is bytes and 0 < len(font_bytes) <= 4 * 1024**2
            and digest(font_bytes) == DONOR_SHA, 'The local Noto Sans input differs from the approved donor')
    require(type(notice_bytes) is bytes and 0 < len(notice_bytes) <= 65536
            and digest(notice_bytes) == NOTICE_SHA, 'Supply the matching SIL OFL 1.1 notice')
    require((pillow_version, feature_version('freetype2')) == RASTER_VERSION,
            'The qualified Pillow/FreeType raster version is required')
    return ImageFont.truetype(BytesIO(font_bytes), 96, layout_engine=ImageFont.Layout.BASIC)


def tight_raster(font, character):
    left, top, right, bottom = font.getbbox(character, anchor='ls')
    drawn = Image.new('L', (right-left, bottom-top))
    ImageDraw.Draw(drawn).text((-left, -top), character, font=font, fill=255, anchor='ls')
    bounds = drawn.getbbox()
    require(bounds is not None, 'The licensed outline did not render')
    return drawn.crop(bounds), (left+bounds[0], top+bounds[1])


def native_raster(raw, cell, glyph, donor_base, donor_shape):
    base_image, (_, base_top) = donor_base
    letter_image, (_, target_top) = donor_shape
    source_pixels = raw[glyph.begin:glyph.end]
    require(max(value & 127 for value in source_pixels) == 100
            and any(value == 228 for value in source_pixels), 'Stock Latin reference mask differs')
    stock_foreground = Image.frombytes('L', (glyph.width, glyph.height),
                                      bytes(value & 127 if value & 128 else 0 for value in source_pixels))
    x0, y0, x1, y1 = stock_foreground.getbbox()
    sx, sy = (x1-x0)/base_image.width, (y1-y0)/base_image.height
    width = round(letter_image.width*sx)
    projected_height = round(letter_image.height*sy)
    x = glyph.x + x0
    projected_y = glyph.y + y0 + round((target_top-base_top)*sy)
    y = max(0, projected_y)
    height = min(cell[1], projected_y+projected_height) - y
    require(2 <= width and 2 <= height <= cell[1] and 0 <= x and x+width <= cell[0]
            and height*5 >= projected_height*4, 'Licensed glyph exceeds the qualified EXF1 cell')
    resized = letter_image.resize((width, height), Image.Resampling.LANCZOS)
    coverage = [round(value*100/255) for value in resized.tobytes()]
    require(any(value >= 85 for value in coverage) and any(value <= 15 for value in coverage),
            'Licensed mask is blank or solid')
    mask = bytes((128 | value) if value else 0 for value in coverage)
    return exf1.GLYPH.pack(len(mask), width, height, x, y) + mask, projected_y, projected_height


def prepare(name, raw, font):
    expected = stock.FONT_STOCK.get(name)
    require(expected is not None and type(raw) is bytes
            and (len(raw), digest(raw)) == expected[:2], 'The exact stock EXF1 carrier is required')
    original = exf1.read(raw)
    maximum, = unpack_from('<H', raw, 10)
    data_base = 16 + 4 * (maximum+1)
    out = bytearray(raw)
    rows = {}
    for character, code in sorted(NATIVE.items(), key=lambda item: item[1]):
        base = POLISH[character]
        require(code < maximum and original.offsets[code] == 0 and original.offsets[ord(base)] > 0,
                'An approved EXF1 pointer or Latin reference differs')
        glyph = original.entries[original.offsets[ord(base)]]
        record, projected_y, projected_height = native_raster(
            raw, raw[4:6], glyph, tight_raster(font, base), tight_raster(font, character),
        )
        pack_into('<I', out, 16 + 4 * code, len(out)-data_base)
        out.extend(record)
        rows[code] = (base, character, projected_y, projected_height, record)
    require(len(out) <= ((len(raw)+0xffff) & ~0xffff), 'The approved EXF1 allocation window would grow')
    return bytes(out), rows
