"""Independent FFU format3 mask-index atlas. No font/range/palette expansion.

SPDX-License-Identifier: GPL-3.0-only
The editor shows unique gray index IDs (0,17,...255), not font palette colors.
Only native bitmap nibbles change. Headers, metrics, palettes and footer survive.
"""
from collections.abc import Mapping
from io import BytesIO
from struct import unpack_from

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame

ID = 'vn_hakuoki_ffu:mask-index-atlas'
VARIANT = 'hakuoki-ffu-format3-utf8-mask-indices-v1'
SIDE = 2048
LIMIT = 128000000


def fail(code, message):
    raise GameAssetError(code, message)


def layout(raw):
    if type(raw) is not bytes or not 32 <= len(raw) <= 64*1024**2:
        fail('variant', 'Expected a bounded native FFU font')
    order = {b'UF': '<', b'FU': '>'}.get(raw[:2])
    if order is None or raw[8] != 3 or raw[12] != 1 or raw[11] != (1 if order == '<' else 2):
        fail('variant', 'Only qualified format3 UTF8 font byte orders are supported')
    ranges, = unpack_from(order+'H', raw, 2)
    count, = unpack_from(order+'I', raw, 4)
    end, table, metrics, payload = unpack_from(order+'IIII', raw, 16)
    expected_table = 1064 if raw[15]&1 else 32
    if (not 0 < ranges <= 65535 or not 0 < count <= 65536 or table != expected_table
            or metrics != table+12*ranges or payload != metrics+8*count
            or not payload <= end <= len(raw)):
        fail('bounds', 'Native FFU sections do not match the qualified layout')
    base = 0
    previous = -1
    for i in range(ranges):
        start, stop, offset = unpack_from(order+'III', raw, table+12*i)
        if not previous <= start < stop or offset != base:
            fail('bounds', 'Font lookup ranges overlap or use unknown glyph indices')
        base += stop-start
        previous = stop
    if base != count:
        fail('bounds', 'Font lookup range count differs from metrics')
    unique = {}
    for i in range(count):
        at = metrics+8*i
        advance, height = raw[at:at+2]
        length, offset = unpack_from(order+'HI', raw, at+2)
        if payload+offset+length > end or (not height and length):
            fail('bounds', 'Font glyph lies outside its native payload')
        if not length:
            continue
        stride, tail = divmod(length, height)
        width = 2*stride
        if not 0 < width <= SIDE or not 0 < height <= SIDE:
            fail('bounds', 'Glyph physical rows exceed the bounded atlas')
        key = (offset, length)
        geometry = (width, height, stride, tail)
        if key in unique and unique[key] != geometry:
            fail('alias', 'Shared glyph bytes have conflicting bitmap geometry')
        unique[key] = geometry
    edge = 0
    for offset, length in sorted(unique):
        if offset < edge:
            fail('alias', 'Partially overlapping glyph bitmaps are not editable')
        edge = offset+length
    if not unique or payload+edge != end:
        fail('bounds', 'Unrecognized font payload termination')
    pages = []
    placements = []
    x = y = row = 0
    page = 0
    for (offset, length), (width, height, stride, tail) in unique.items():
        if x+width > SIDE:
            x = 0
            y += row
            row = 0
        if y+height > SIDE:
            pages.append(y+row)
            x = y = row = 0
            page += 1
        placements.append((page, x, y, width, height, payload+offset, stride*height))
        x += width
        row = max(row, height)
    pages.append(y+row)
    if SIDE*sum(pages) > LIMIT or len(pages) > 4096:
        fail('limit', 'Font atlas exceeds existing SDK image limits')
    return tuple(pages), tuple(placements)


def png(image):
    output = BytesIO()
    image.save(output, format='PNG', optimize=False, compress_level=6)
    return output.getvalue()


def open_png(value, size):
    if type(value) is not bytes or not 1 <= len(value) <= 32*1024**2:
        fail('image', 'Replacement must be a bounded PNG')
    try:
        with Image.open(BytesIO(value)) as image:
            if image.format != 'PNG' or image.size != size or getattr(image, 'n_frames', 1) != 1:
                fail('bounds', 'Replacement must preserve its single atlas page dimensions')
            image.load()
            return image.convert('RGBA')
    except (OSError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        fail('image', 'Invalid atlas replacement PNG')


class FontMaskAtlas:
    api_version = 1
    version = '1.0.0'
    codec_id = ID
    can_write = True
    parallel_decode = False

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit native mask-index font atlas variant')

    def decode(self, raw, config):
        self.validate_config(config)
        heights, placements = layout(raw)
        frames = []
        for page, height in enumerate(heights):
            with Image.new('RGBA', (SIDE, height), (0, 0, 0, 0)) as atlas:
                for number, x, y, width, h, start, length in placements:
                    if number != page:
                        continue
                    # Pillow's raw L;4 expands high nibble first to unique 17*n.
                    with Image.frombytes('L', (width, h), raw[start:start+length], 'raw', 'L;4') as mask:
                        with mask.convert('RGBA') as indices:
                            atlas.paste(indices, (x, y))
                frames.append(ImageFrame(f'mask-{page+1:03}', png(atlas), SIDE, height))
        return ImageDocument(ID, raw, tuple(frames))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('contract', 'Expected a font atlas snapshot and frame mapping')
        before = self.decode(document.raw, config)
        if document != before:
            fail('snapshot', 'Font mask snapshot differs from its native source')
        targets = dict(replacements)
        if set(targets)-{f.frame_id for f in before.frames}:
            fail('frame', 'Unknown font atlas page')
        _, placements = layout(before.raw)
        output = None
        for page, frame in enumerate(before.frames):
            replacement = targets.get(frame.frame_id, frame.png)
            if replacement == frame.png:
                continue
            with open_png(replacement, (frame.width, frame.height)) as atlas:
                with atlas.copy() as unused:
                    for number, x, y, width, height, start, length in placements:
                        if number != page:
                            continue
                        box = (x, y, x+width, y+height)
                        with atlas.crop(box) as glyph:
                            rgba = glyph.tobytes()
                        gray, green, blue, alpha = (rgba[channel::4] for channel in range(4))
                        if (gray != green or gray != blue or any(v != 255 for v in alpha)
                                or any(v % 17 for v in gray)):
                            fail('palette', 'Glyph pixels must retain opaque gray index IDs 0,17,...255')
                        packed = bytes((gray[i]//17 << 4) | gray[i+1]//17 for i in range(0, len(gray), 2))
                        assert len(packed) == length
                        if output is None:
                            output = bytearray(before.raw)
                        output[start:start+length] = packed
                        # The native length remainder after full rows stays opaque.
                        unused.paste((0, 0, 0, 0), box)
                    if unused.getbbox(alpha_only=False) is not None:
                        fail('padding', 'Unused atlas space cannot change')
        return before.raw if output is None else bytes(output)
