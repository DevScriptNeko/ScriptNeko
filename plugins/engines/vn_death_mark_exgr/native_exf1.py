# SPDX-License-Identifier: GPL-3.0-only
"""Bounded native EXF1 glyph-alpha witness for the exact original Death Mark PC fonts."""

from collections import Counter
from dataclasses import dataclass
from struct import Struct, unpack_from

from scriptneko.sdk import decode_png_rgba, encode_rgba_png


HEADER_BYTES = 16
GLYPH = Struct('<HBBbb')
MAX_FONT = 16*1024**2


@dataclass(frozen=True)
class Glyph:
    offset: int
    begin: int
    end: int
    width: int
    height: int
    x: int
    y: int


@dataclass(frozen=True)
class Font:
    offsets: tuple
    entries: dict
    opaque_gaps: tuple


def read(raw):
    if type(raw) is not bytes or not HEADER_BYTES<=len(raw)<=MAX_FONT:
        raise ValueError('Invalid EXF1 carrier extent')
    width,height = raw[4:6]
    if raw[:4]!=b'EXF1' or (width,height) not in {(24,24),(36,36),(48,48)}:
        raise ValueError('Unexpected EXF1 magic or atlas cell')
    # 0xfc4b identifies the four stock production tables. The debug table
    # terminates at 0xfbfc. The 32-bit offset table starts at byte 16.
    maximum, = unpack_from('<H',raw,10)
    if maximum not in (0xfc4b,0xfbfc) or raw[12:16]!=b'\0'*4:
        raise ValueError('Unexpected stock EXF1 pointer range')
    base = HEADER_BYTES+4*(maximum+1)
    if base>=len(raw):
        raise ValueError('Truncated EXF1 pointer table')
    offsets = unpack_from(f'<{maximum+1}I',raw,HEADER_BYTES)
    unique = sorted(set(offsets))
    if not unique or unique[0]!=0 or unique[-1]>len(raw)-base-GLYPH.size:
        raise ValueError('EXF1 offset is outside the carrier')
    entries,gaps = {},[]
    for offset,next_offset in zip(unique,(*unique[1:],len(raw)-base),strict=True):
        at = base+offset
        if at+GLYPH.size>base+next_offset:
            raise ValueError('EXF1 glyph overlaps another offset')
        length,w,h,x,y = GLYPH.unpack_from(raw,at)
        start = at+GLYPH.size
        end = start+length
        if not 1<=w<=width or not 1<=h<=height or length!=w*h or end>base+next_offset:
            raise ValueError('EXF1 glyph shape or alpha extent differs')
        entries[offset] = Glyph(offset,start,end,w,h,x,y)
        if end<base+next_offset:
            gaps.append((end,base+next_offset))
    return Font(offsets,entries,tuple(gaps))


def exact_glyph(font,index):
    if type(index) is not int or not 0<index<len(font.offsets):
        raise ValueError('Unsupported EXF1 code')
    offset = font.offsets[index]
    if not offset or Counter(font.offsets)[offset]!=1:
        raise ValueError('Missing or shared EXF1 glyph')
    return font.entries[offset]


def preview(raw,index):
    glyph = exact_glyph(read(raw),index)
    rgba = bytearray(b'\xff'*4*(glyph.width*glyph.height))
    rgba[3::4] = raw[glyph.begin:glyph.end]
    return glyph,encode_rgba_png(glyph.width,glyph.height,bytes(rgba))


def replace(raw,index,png):
    glyph = exact_glyph(read(raw),index)
    width,height,pixels = decode_png_rgba(png)
    if (width,height)!=(glyph.width,glyph.height):
        raise ValueError('EXF1 glyph canvas must stay fixed')
    if any(component!=255 for channel in range(3) for component in pixels[channel::4]):
        raise ValueError('EXF1 glyph is a white alpha mask')
    return raw[:glyph.begin]+pixels[3::4]+raw[glyph.end:]
