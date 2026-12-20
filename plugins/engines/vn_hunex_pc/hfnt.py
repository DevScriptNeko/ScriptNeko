# SPDX-License-Identifier: GPL-3.0-only
"""Native HFNT atlas pages with four-bit luminance/alpha palettes.

Independent implementation from inert inspection of the installed PC loader.
Low nibble is the left pixel. The renderer uses palette R as luminance and A
as alpha; palette B/G and all glyph/cell metadata remain opaque and preserved.
"""
from collections.abc import Mapping
from struct import unpack_from
from hashlib import sha256
from PIL import Image, ImageChops
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

ID = 'vn_hunex_pc:hfnt-pal4-la'
VARIANT = 'hfnt-pc-reviewed-low-nibble-luminance-alpha-v1'
MAX_NATIVE = 64 * 1024**2
MAX_PIXELS = 8_300_000
LOW = bytes(i & 15 for i in range(256))
HIGH = bytes(i >> 4 for i in range(256))


def fail(code, message):
    raise GameAssetError(code, message)


def layout(raw):
    if type(raw) is not bytes or not 128 <= len(raw) <= MAX_NATIVE or raw[:8] != b'HFNT\0\0\1\0':
        fail('variant', 'Expected a bounded native PC HFNT atlas')
    glyphs, cell, display_cell, start = unpack_from('<4I', raw, 8)
    if (not 1 <= glyphs <= 65535 or start != 64 or raw[24:64] != bytes(40)
            or cell != display_cell or not 1 <= (cell & 65535) <= 8192
            or not 1 <= (cell >> 16) <= 8192
            or raw[start:start+8] != b'HGTC\0\0\1\0'):
        fail('variant', 'Unknown native HFNT glyph header')
    count, = unpack_from('<I', raw, start+8)
    if not 1 <= count <= 16 or raw[start+12:start+32] != bytes(20) or start+32+count*32 > len(raw):
        fail('variant', 'Unknown native HFNT texture table')
    frames, spans = [], []
    pixels_total = 0
    for index in range(count):
        _, dimensions, display, flags, auxiliary, offset, r1, r2 = unpack_from('<8I', raw, start+32+index*32)
        w, h = dimensions & 65535, dimensions >> 16
        minimum = 32 + count*32
        pixels_total += w*h
        if (not 1 <= w <= 8192 or w % 2 or not 1 <= h <= 8192 or w*h > MAX_PIXELS
                or dimensions != display or flags not in (0x40000000,0xc0000000) or r1 or r2
                or not minimum <= auxiliary <= len(raw)-start-64
                or not minimum <= offset <= len(raw)-start-w*h//2):
            fail('variant', 'Unknown native HFNT four-bit page layout')
        if pixels_total > 32*1024**2:
            fail('limit', 'Native HFNT atlas exceeds its decoded pixel budget')
        frames.append((start+auxiliary,start+offset,w,h))
        spans.extend(((start+auxiliary,start+auxiliary+64),(start+offset,start+offset+w*h//2)))
    spans.sort()
    if any(a[1]>b[0] for a,b in zip(spans,spans[1:])):
        fail('bounds', 'Native HFNT palette/page ranges overlap')
    return tuple(frames)


def indexes(payload):
    result = bytearray(2*len(payload))
    result[0::2] = payload.translate(LOW)
    result[1::2] = payload.translate(HIGH)
    return bytes(result)


def pixels(raw, record):
    auxiliary, offset, w, h = record
    palette = b''.join(bytes((raw[auxiliary+4*i+2],))*3 + raw[auxiliary+4*i+3:auxiliary+4*i+4] for i in range(16))
    with Image.frombytes('P',(w,h),indexes(raw[offset:offset+w*h//2])) as image:
        image.putpalette(palette,'RGBA')
        return image.convert('RGBA').tobytes()


def rewrite(raw, record, rgba):
    auxiliary, offset, w, h = record
    with Image.frombytes('RGBA',(w,h),rgba) as image:
        red,green,blue,alpha = image.split()
        if ImageChops.difference(red,green).getbbox() or ImageChops.difference(red,blue).getbbox():
            fail('palette','Native HFNT atlas supports luminance and alpha, not independent RGB colors')
        la = image.convert('LA')
        colors = la.getcolors(16)
        if colors is None:
            fail('palette','Native HFNT atlas supports at most 16 luminance/alpha pairs per page')
        selected = {value for _,value in colors}
        palette = bytearray(raw[auxiliary:auxiliary+64])
        original = tuple((palette[4*i+2],palette[4*i+3]) for i in range(16))
        positions = {}
        for i,value in enumerate(original): positions.setdefault(value,i)
        retained = {positions[color] for color in selected if color in positions}
        free = iter(i for i in range(16) if i not in retained)
        for color in sorted(selected-positions.keys()):
            i = next(free);positions[color] = i
            palette[4*i+2:4*i+4] = bytes(color)
        native = Image.new('L',(w,h))
        for luminance, opacity in selected:
            lm = red.point([255 if i==luminance else 0 for i in range(256)])
            am = alpha.point([255 if i==opacity else 0 for i in range(256)])
            mask = ImageChops.multiply(lm,am)
            native.paste(positions[(luminance,opacity)],(0,0,w,h),mask)
            lm.close();am.close();mask.close()
        values = native.tobytes();native.close();la.close()
        for channel in (red,green,blue,alpha):channel.close()
    packed = bytes(a | (b << 4) for a,b in zip(values[0::2],values[1::2],strict=True))
    return bytes(palette),packed


class HfntPal4:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config) != {'variant':VARIANT}:
            fail('config','Select the explicit native HFNT four-bit luminance/alpha variant')

    def decode(self, raw, config):
        self.validate_config(config)
        frames=[]
        for index,record in enumerate(layout(raw)):
            _,_,w,h=record
            frames.append(ImageFrame(f'font-page-{index:02d}',encode_rgba_png(w,h,pixels(raw,record)),w,h))
        return ImageDocument(ID,raw,tuple(frames),state=sha256(raw).digest())

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping):
            fail('contract','Expected an inspected HFNT atlas and replacement mapping')
        before=self.decode(document.raw,config)
        if before != document or type(document.state) is not bytes or document.state != before.state:
            fail('snapshot','Native HFNT document differs from its inspected pages')
        original={f.frame_id:f.png for f in before.frames}
        edits=dict(replacements)
        if set(edits)-set(original):
            fail('unknown_frame','Unknown native HFNT atlas page')
        edits={k:v for k,v in edits.items() if v != original[k]}
        if not edits:return before.raw
        result=bytearray(before.raw)
        for frame,record in zip(before.frames,layout(before.raw),strict=True):
            if frame.frame_id not in edits:continue
            auxiliary,offset,w,h=record
            width,height,rgba=decode_png_rgba(edits[frame.frame_id])
            if (w,h)!=(width,height):
                fail('bounds','Native HFNT replacement must retain page dimensions')
            entries,packed=rewrite(before.raw,record,rgba)
            result[auxiliary:auxiliary+64]=entries
            result[offset:offset+len(packed)]=packed
        return bytes(result)
