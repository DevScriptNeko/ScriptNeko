# SPDX-License-Identifier: GPL-3.0-only
"""Separate bounded tiled views for ordinary large 32-bit MGR/BMP frames."""
from collections.abc import Mapping

from PIL import Image

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .mgr import (BMP, PAIR, U16, U32, Shape, MAX_NATIVE, MAX_FRAME_PIXELS,
                  fail, records, expand, pack_literals, pixel_data)

CONFIG = {'variant': 'propeller-mgr-large-bgra32-tiled-v1'}
TILE = 2048


def geometry(raw):
    if type(raw) is not bytes or not 54 <= len(raw) <= MAX_NATIVE or raw[:2] != b'BM':
        fail('layout', 'Large MGR needs a bounded ordinary BMP frame')
    size, start, dib, width, height, planes, bits, compression = BMP.unpack_from(raw, 2)
    if (size != len(raw) or start != 54 or dib != 40 or planes != 1 or bits != 32 or compression
            or not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > 32_000_000
            or size - (start + width * height * 4) not in (0, 2)):
        fail('layout', 'Large MGR admits only bounded native BGRA32 BMP frames')
    return Shape(width, height, bits, start, width * 4)


def snapshot(document, identity):
    if (type(document) is not ImageDocument or type(document.codec_id) is not str or document.codec_id != identity
            or type(document.raw) is not bytes or not 11 <= len(document.raw) <= MAX_NATIVE
            or type(document.api_version) is not int or document.api_version != 1
            or type(document.frames) is not tuple or not 1 <= len(document.frames) <= 256
            or type(document.state) is not tuple):
        fail('snapshot', 'Large MGR requires an unchanged native snapshot')
    if any(type(row) is not tuple or len(row) != 3 or any(type(x) is not int for x in row)
           for row in document.state):
        fail('snapshot', 'Large MGR directory snapshot differs')
    total = 0
    for frame in document.frames:
        if (type(frame) is not ImageFrame or type(frame.frame_id) is not str or len(frame.frame_id) > 64
                or type(frame.png) is not bytes or type(frame.width) is not int or type(frame.height) is not int
                or not 1 <= frame.width <= TILE or not 1 <= frame.height <= TILE
                or type(frame.state) is not tuple or len(frame.state) != 3
                or any(type(x) is not int for x in frame.state)):
            fail('snapshot', 'Large MGR tile snapshot differs')
        total += len(frame.png)
    if total > MAX_NATIVE:
        fail('limit', 'Large MGR tile PNGs exceed their aggregate budget')


class PropellerLargeMgr:
    api_version = 1
    codec_id = 'vn_propeller_plain:mgr-large-bgra32'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the separate tiled BGRA32 MGR variant')

    def decode(self, raw, config):
        self.validate_config(config)
        index = records(raw)
        frames, total, png_bytes = [], 0, 0
        for number, (start, end, count) in enumerate(index):
            bmp = expand(raw[start + 8:end], count)
            shape = geometry(bmp)
            total += shape.width * shape.height
            if total > MAX_FRAME_PIXELS:
                fail('limit', 'Large MGR frames exceed their decoded pixel budget')
            picture = Image.frombytes('RGBA', (shape.width, shape.height), pixel_data(bmp, shape))
            for y in range(0, shape.height, TILE):
                for x in range(0, shape.width, TILE):
                    width, height = min(TILE, shape.width - x), min(TILE, shape.height - y)
                    tile = picture.crop((x, y, x + width, y + height))
                    png = encode_rgba_png(width, height, tile.tobytes())
                    png_bytes += len(png)
                    if png_bytes > MAX_NATIVE or len(frames) >= 256:
                        fail('limit', 'Large MGR tile views exceed their budget')
                    frames.append(ImageFrame(f'frame-{number:03d}-x{x:04d}-y{y:04d}', png, width, height,
                                             (number, x, y)))
        return ImageDocument(self.codec_id, raw, tuple(frames), index)

    @staticmethod
    def pack_frame(_stock, bitmap):
        return pack_literals(bitmap)

    def encode(self, document, replacements, config):
        snapshot(document, self.codec_id)
        if not isinstance(replacements, Mapping) or len(replacements) > 256:
            fail('mapping', 'Large MGR requires bounded tile replacements')
        targets = dict(replacements)
        baseline = self.decode(document.raw, config)
        snapshot(document, self.codec_id)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'Large MGR snapshot changed')
        known = {frame.frame_id: frame for frame in baseline.frames}
        if any(type(key) is not str or key not in known or type(value) is not bytes for key, value in targets.items()):
            fail('key', 'Large MGR replacement names an unknown tile')
        if sum(map(len, targets.values())) > MAX_NATIVE:
            fail('limit', 'Large MGR tile replacements exceed their byte budget')
        changed = {}
        for key, png in targets.items():
            frame = known[key]
            width, height, rgba = decode_png_rgba(png)
            if (width, height) != (frame.width, frame.height):
                fail('geometry', 'Large MGR tile geometry must remain unchanged')
            if rgba != decode_png_rgba(frame.png)[2]:
                changed[key] = rgba
        if not changed:
            return baseline.raw
        chunks = []
        for number, (start, end, count) in enumerate(baseline.state):
            edits = [(known[key], rgba) for key, rgba in changed.items() if known[key].state[0] == number]
            chunk = baseline.raw[start:end]
            if edits:
                bmp = expand(chunk[8:], count)
                shape = geometry(bmp)
                picture = Image.frombytes('RGBA', (shape.width, shape.height), pixel_data(bmp, shape))
                for frame, rgba in edits:
                    _, x, y = frame.state
                    picture.paste(Image.frombytes('RGBA', (frame.width, frame.height), rgba), (x, y))
                pixels = picture.tobytes('raw', 'BGRA')
                native = bytearray(bmp)
                for row in range(shape.height):
                    at = shape.pixels + (shape.height - 1 - row) * shape.stride
                    native[at:at + shape.stride] = pixels[row * shape.stride:(row + 1) * shape.stride]
                packed = self.pack_frame(chunk[8:], bytes(native))
                chunk = PAIR.pack(len(native), len(packed)) + packed
            chunks.append(chunk)
        count = len(chunks)
        at = 2 if count == 1 else 2 + count * 4
        header = bytearray(U16.pack(count))
        for chunk in chunks if count > 1 else ():
            header += U32.pack(at)
            at += len(chunk)
        if len(header) + sum(map(len, chunks)) > MAX_NATIVE:
            fail('limit', 'Large MGR rebuilt native bytes exceed their bound')
        result = bytes(header) + b''.join(chunks)
        fresh = self.decode(result, config)
        if [f.frame_id for f in fresh.frames] != list(known):
            fail('verify', 'Large MGR changed its native tile set')
        for frame in fresh.frames:
            expected = changed[frame.frame_id] if frame.frame_id in changed else decode_png_rgba(known[frame.frame_id].png)[2]
            if decode_png_rgba(frame.png)[2] != expected:
                fail('verify', 'Large MGR changed selected or unselected tile pixels')
        snapshot(document, self.codec_id)
        if document != baseline:
            fail('snapshot', 'Large MGR source changed during encoding')
        return result
