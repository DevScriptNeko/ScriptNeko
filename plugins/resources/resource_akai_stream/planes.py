# SPDX-License-Identifier: GPL-3.0-only
"""Single-mip image planes in edition-pinned Success HD Unity resource streams."""
from collections.abc import Mapping
from functools import lru_cache
import struct
from PIL import Image, ImageChops
from scriptneko.sdk import GameAssetError, ImageFrame, ImageDocument, encode_rgba_png, decode_png_rgba

TILE = 1536


def require(ok):
    if not ok:
        raise GameAssetError('image', 'Invalid single-mip texture stream or replacement dimensions')


def planes(config):
    require(isinstance(config, Mapping) and set(config) == {'layout'})
    layout = config['layout']
    require(type(layout) is str and 0 < len(layout) <= 4096 and layout.isascii())
    items, end, pixels = [], 0, 0
    for part in layout.split('|'):
        words = part.split(',')
        require(len(words) == 4 and all(s.isdigit() and len(s) <= 9 for s in words))
        start, w, h, kind = map(int, words)
        require(0 <= start-end <= 15 and 0 < w <= 9216 and 0 < h <= 8192 and kind in (1, 3, 4, 10, 12))
        pixels += w*h
        require(pixels <= 64000000 and len(items) < 128)
        length = w*h*kind if kind < 10 else ((w+3)//4)*((h+3)//4)*(8 if kind == 10 else 16)
        end = start+length
        require(end <= 128*1024**2)
        items.append((start, end, w, h, kind))
    return items


def image(raw, w, h, kind):
    if kind == 1:
        alpha = Image.frombytes('L', (w, h), raw)
        white = Image.new('RGBA', (w, h), 'white')
        white.putalpha(alpha)
        return white
    if kind in (3, 4):
        return Image.frombytes('RGB' if kind == 3 else 'RGBA', (w, h), raw).convert('RGBA')
    args = (1, 'DXT1') if kind == 10 else (3, 'DXT5')
    return Image.frombytes('RGBA', (w, h), raw, 'bcn', args)


def word(pixel):
    r, g, b = pixel[:3]
    return (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)


def block(old, rgba, kind):
    """Reuse old endpoints first, then try exact RGB565 endpoints. Never quantize silently."""
    pixels = tuple(rgba[i:i+4] for i in range(0, 64, 4))
    colors = sorted({word(p) for p in pixels})
    if len(colors) > 4:
        raise GameAssetError('representability', 'A BC block allows at most four RGB colours')
    candidates = [old[-8:-4]]
    if kind == 10 and any(p[3] == 0 for p in pixels):
        colors = sorted({word(p) for p in pixels if p[3]}) or [0]
    candidates += [struct.pack('<HH', x, y) for x in reversed(colors) for y in colors]
    # Let the same native decoder evaluate palette rounding and BC1 transparency.
    for pair in candidates:
        sample = (old[:8] if kind == 12 else b'') + pair + b'\xe4'*4
        palette = image(sample, 4, 4, kind).tobytes()
        width = 4 if kind == 10 else 3
        table = [palette[i:i+width] for i in range(0, 16, 4)]
        if all(p[:width] in table for p in pixels):
            selectors = sum(table.index(p[:width]) << (2*i) for i, p in enumerate(pixels))
            rgb = pair + selectors.to_bytes(4, 'little')
            break
    else:
        raise GameAssetError('representability', 'Edit requires colours outside the exact BC palette')
    if kind == 10:
        return rgb
    alphas = sorted({p[3] for p in pixels})
    require(len(alphas) <= 8)
    for pair in [old[:2]] + [bytes((x, y)) for x in reversed(alphas) for y in alphas]:
        sample = pair + sum(i << (3*i) for i in range(8)).to_bytes(6, 'little') + rgb
        table = image(sample, 4, 4, kind).tobytes()[3:32:4]
        if all(p[3] in table for p in pixels):
            selectors = sum(table.index(p[3]) << (3*i) for i, p in enumerate(pixels))
            return pair + selectors.to_bytes(6, 'little') + rgb
    raise GameAssetError('representability', 'Edit requires alpha outside the exact BC3 palette')


def change(raw, before, after, kind):
    w, h = before.size
    box = ImageChops.difference(before, after).getbbox(alpha_only=False)
    if not box:
        return raw
    if kind == 1:
        require(all(v == (255, 255) for v in after.getextrema()[:3]))
        return after.getchannel('A').tobytes()
    if kind == 3:
        require(after.getchannel('A').getextrema() == (255, 255))
        return after.convert('RGB').tobytes()
    if kind == 4:
        return after.tobytes()
    size = 8 if kind == 10 else 16
    out = bytearray(raw)
    exact_block = lru_cache(maxsize=1024)(block)
    for y in range(box[1]//4*4, box[3], 4):
        for x in range(box[0]//4*4, box[2], 4):
            crop = (x, y, min(w, x+4), min(h, y+4))
            target = after.crop(crop)
            if before.crop(crop).tobytes() == target.tobytes():
                continue
            if target.size != (4, 4):
                extended = Image.new('RGBA', (4, 4), target.getpixel((0, 0)))
                extended.paste(target)
                target = extended
            pos = ((y//4)*((w+3)//4)+(x//4))*size
            out[pos:pos+size] = exact_block(raw[pos:pos+size], target.tobytes(), kind)
    result = bytes(out)
    require(image(result, w, h, kind).tobytes() == after.tobytes())
    return result


class TexturePlanes:
    api_version = 1
    codec_id = 'resource_akai_stream:texture-planes'
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        planes(config)

    def decode(self, raw, config):
        rows = planes(config)
        require(type(raw) is bytes and 0 <= len(raw)-rows[-1][1] <= 15)
        frames = []
        for i, (start, end, w, h, kind) in enumerate(rows):
            with image(raw[start:end], w, h, kind) as src:
                for y in range(0, h, TILE):
                    for x in range(0, w, TILE):
                        part = src.crop((x, y, min(x+TILE, w), min(y+TILE, h)))
                        part = part.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                        png = encode_rgba_png(*part.size, part.tobytes())
                        frames.append(ImageFrame(f'{i}-{x}-{h-y-part.height}', png, *part.size))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        require(type(document) is ImageDocument and isinstance(replacements, Mapping))
        require(document == self.decode(document.raw, config))
        frames = {f.frame_id: f for f in document.frames}
        require(set(replacements) <= frames.keys())
        if not replacements:
            return document.raw
        output = bytearray(document.raw)
        for i, (start, end, w, h, kind) in enumerate(planes(config)):
            keys = [key for key in replacements if key.startswith(f'{i}-')]
            if not keys:
                continue
            raw = document.raw[start:end]
            with image(raw, w, h, kind) as src:
                dst = src.copy()
                for key in keys:
                    _, x, y = map(int, key.split('-'))
                    width, height, rgba = decode_png_rgba(replacements[key])
                    require((width, height) == (frames[key].width, frames[key].height))
                    part = Image.frombytes('RGBA', (width, height), rgba)
                    dst.paste(part.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (x, h-y-height))
                output[start:end] = change(raw, src, dst, kind)
        return bytes(output)
