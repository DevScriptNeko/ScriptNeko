# SPDX-License-Identifier: GPL-3.0-only
"""Exact-label normalized image envelope; streamed native writes stay streamed."""
from dataclasses import dataclass

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame, decode_png_rgba,
    encode_rgba_png, decode_bc3_rgba, encode_bc3_palette_indices)
from .serialized import Reader
from .texture import Layout, FORMATS, rgba as raw_rgba, native as raw_native, string
from .texture_bc3 import mapping
from .bc1 import decode_bc1, encode_bc1

MODERN_VERSIONS = ('2019.4.36f1', '2019.4.40f1')
VERSIONS = ('5.5.0f3', *MODERN_VERSIONS)
RAW = 'texture2d-raw-two-labels-normalized-zero12-v1'
BC1 = 'texture2d-bc1-two-labels-normalized-zero12-palette-v1'
BC3 = 'texture2d-bc3-two-labels-normalized-zero12-palette-v1'
VARIANTS = {'raw': RAW, 'bc1': BC1, 'bc3': BC3}
MAX_BYTES, MAX_PIXELS, MAX_FRAMES, TILE = 128 * 1024**2, 32 * 1024**2, 128, 2048


def fail(code, message):
    raise GameAssetError(code, message)


def configuration(config, family):
    safe = mapping(config, 2, True)
    if (set(safe) != {'variant', 'unity_version'} or safe['variant'] != VARIANTS[family]
            or safe['unity_version'] not in VERSIONS):
        fail('config', 'Select an exact independently observed player label and texture family')
    return safe


def family_of(native_format):
    if native_format in FORMATS:
        return 'raw'
    if native_format in (10, 12):
        return 'bc1' if native_format == 10 else 'bc3'
    fail('variant', 'Native texture format is outside the explicit raw/BC1/BC3 subset')


def level_size(width, height, native_format):
    if native_format in FORMATS:
        return width * height * FORMATS[native_format]
    return ((width + 3) // 4) * ((height + 3) // 4) * (8 if native_format == 10 else 16)


def describe(prefix, version, object_size):
    if type(version) is not str or version not in VERSIONS:
        fail('variant', 'Texture layout requires an explicitly qualified player version')
    if (type(prefix) is not bytes or not 1 <= len(prefix) <= 73728
            or type(object_size) is not int or not len(prefix) <= object_size <= MAX_BYTES):
        fail('limit', 'Texture metadata requires a bounded immutable native prefix')
    reader, modern = Reader(prefix, 0), version in MODERN_VERSIONS
    name = string(reader)
    if modern:
        reader.take(4)  # Forced fallback is opaque and preserved.
        reader.boolean()
        reader.align()
    width, height, complete, native_format, mips = (reader.number('i') for _ in range(5))
    reader.boolean()
    if modern:
        reader.boolean()  # Ignore-master-limit, retained opaque.
        if reader.boolean():
            fail('variant', 'Streaming-mipmap policy remains opaque')
    reader.align()
    if modern:
        reader.take(4)  # Signed priority, retained opaque.
    image_count, dimension = reader.number('i'), reader.number('i')
    reader.take(12 + (12 if modern else 4) + 8)
    inline = reader.count(MAX_BYTES)
    pixel_offset = reader.pos
    family_of(native_format)
    if (not 1 <= width <= 8192 or not 1 <= height <= 8192 or image_count != 1 or dimension != 2
            or not 1 <= mips <= max(width, height).bit_length()):
        fail('variant', 'Only bounded positive single2D native mip chains are admitted')
    pixels = sum(max(1, width >> level) * max(1, height >> level) for level in range(mips))
    expected = sum(level_size(max(1, width >> level), max(1, height >> level), native_format) for level in range(mips))
    if pixels > MAX_PIXELS or expected > MAX_BYTES or complete != expected:
        fail('bounds', 'Texture native mip extent differs from geometry and format')
    stream_offset, stream_path = 0, ''
    if inline:
        if inline != expected or pixel_offset + inline + 12 != object_size:
            fail('bounds', 'Inline native mip bytes exceed the object extent')
    else:
        stream_offset, count = reader.number('I'), reader.number('I')
        stream_path = string(reader, 4096)
        if count != expected or not stream_path or reader.pos > object_size:
            fail('bounds', 'Streamed native mip bytes lack exact bounded metadata')
    return Layout(version, name, width, height, native_format, mips, expected,
        pixel_offset, stream_offset, stream_path, reader.pos, prefix[:pixel_offset])


@dataclass(frozen=True, slots=True)
class View:
    level: int
    offset: int
    native_width: int
    native_height: int
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Snapshot:
    layout: Layout
    views: tuple


def fields(value, expected, names):
    if type(value) is not expected:
        fail('snapshot', 'Texture snapshot has a foreign state type')
    return tuple(object.__getattribute__(value, name) for name in names)


def view_signature(view):
    values = fields(view, View, tuple(View.__dataclass_fields__))
    if any(type(item) is not int or not 0 <= item <= MAX_BYTES for item in values):
        fail('snapshot', 'Texture view contains invalid primitive facts')
    return values


def signature(document, cid):
    try:
        identity, raw, frames, state, api = fields(document, ImageDocument, ('codec_id', 'raw', 'frames', 'state', 'api_version'))
        if (type(identity) is not str or identity != cid or type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES
                or type(api) is not int or api != 1 or type(frames) is not tuple or not 1 <= len(frames) <= MAX_FRAMES):
            fail('snapshot', 'Texture native identity differs')
        layout, views = fields(state, Snapshot, ('layout', 'views'))
        if type(views) is not tuple or len(views) != len(frames):
            fail('snapshot', 'Texture view set differs')
        layout_values = fields(layout, Layout, tuple(Layout.__dataclass_fields__))
        for name, item in zip(Layout.__dataclass_fields__, layout_values, strict=True):
            if name in ('unity_version', 'name', 'stream_path'):
                if type(item) is not str or len(item) > 4096:
                    fail('snapshot', 'Texture literal metadata differs')
            elif name == 'prefix':
                if type(item) is not bytes or len(item) > 73728:
                    fail('snapshot', 'Texture opaque prefix differs')
            elif type(item) is not int or not 0 <= item <= MAX_BYTES:
                fail('snapshot', 'Texture numeric metadata differs')
        records, amount = [], 0
        for frame in frames:
            key, png, width, height, view = fields(frame, ImageFrame, ('frame_id', 'png', 'width', 'height', 'state'))
            if (type(key) is not str or not 1 <= len(key) <= 128 or type(png) is not bytes or not 33 <= len(png) <= 32 * 1024**2
                    or type(width) is not int or type(height) is not int or not 1 <= width <= TILE or not 1 <= height <= TILE):
                fail('snapshot', 'Texture public view differs')
            amount += len(png)
            if amount > MAX_BYTES:
                fail('limit', 'Texture public views exceed the aggregate byte bound')
            records.append((key, png, width, height, view_signature(view)))
        return identity, raw, api, layout_values, tuple(view_signature(view) for view in views), tuple(records)
    except AttributeError as error:
        raise GameAssetError('snapshot', 'Texture snapshot is missing a required field') from error


class ExactTextureCodec:
    api_version, version, can_write, parallel_decode = 1, '1.1.0', True, True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def validated_config(self, config):
        return configuration(config, self.family)

    def validate_config(self, config):
        self.validated_config(config)

    @staticmethod
    def describe_texture(prefix, version, size):
        return describe(prefix, version, size)

    @staticmethod
    def validate_tail(tail):
        if len(tail) != 12 or any(tail):
            fail('variant', 'Normalized inline texture envelope requires its exact twelve-zero suffix')

    def pixels(self, raw, width, height, native_format):
        self.check()
        if self.family == 'raw':
            return raw_rgba(raw, native_format)
        function = decode_bc1 if self.family == 'bc1' else decode_bc3_rgba
        return function(raw, width, height, cancellation=self.cancellation)

    def accepts_format(self, native_format):
        return family_of(native_format) == self.family

    def encode_pixels(self, original, width, height, pixels, native_format):
        if self.family == 'raw':
            return raw_native(pixels, native_format)
        function = encode_bc1 if self.family == 'bc1' else encode_bc3_palette_indices
        return function(original, width, height, pixels, cancellation=self.cancellation)

    mip_size = staticmethod(level_size)

    def decode(self, raw, config):
        config = self.validated_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            fail('limit', 'Texture object requires bounded immutable bytes')
        layout = self.describe_texture(raw[:73728], config['unity_version'], len(raw))
        if not self.accepts_format(layout.native_format):
            fail('variant', 'Native texture does not belong to the selected image family')
        if layout.stream_path:
            fail('package_required', 'Streamed native textures need the exact mixed package projection')
        tail = raw[layout.pixel_offset + layout.byte_count:]
        self.validate_tail(tail)
        frames, views, cursor, amount = [], [], layout.pixel_offset, 0
        for level in range(layout.mip_count):
            width, height = max(1, layout.width >> level), max(1, layout.height >> level)
            size = self.mip_size(width, height, layout.native_format)
            # Slice reversed tile rows without allocating a bytes object per row.
            rgba = memoryview(self.pixels(raw[cursor:cursor + size], width, height, layout.native_format))
            for y in range(0, height, TILE):
                for x in range(0, width, TILE):
                    self.check()
                    w, h = min(TILE, width - x), min(TILE, height - y)
                    if w == width:
                        tile = rgba.cast('B', (height, width * 4))[height-y-h:height-y][::-1].tobytes()
                    else:
                        tile = b''.join(rgba[((height - 1 - y - row) * width + x) * 4:
                            ((height - 1 - y - row) * width + x + w) * 4] for row in range(h))
                    png = encode_rgba_png(w, h, tile)
                    del tile
                    amount += len(png)
                    if amount > MAX_BYTES or len(frames) >= MAX_FRAMES:
                        fail('limit', 'Texture views exceed their aggregate budget')
                    view = View(level, cursor, width, height, x, y, w, h)
                    frames.append(ImageFrame(f'mip-{level:02d}-x{x:04d}-y{y:04d}', png, w, h, view))
                    views.append(view)
            del rgba
            cursor += size
        self.check()
        return ImageDocument(self.codec_id, raw, tuple(frames), Snapshot(layout, tuple(views)))

    def encode(self, document, replacements, config):
        original = signature(document, self.codec_id)
        config, targets = self.validated_config(config), mapping(replacements, MAX_FRAMES)
        if signature(document, self.codec_id) != original:
            fail('snapshot', 'Texture snapshot changed during caller input capture')
        baseline = self.decode(original[1], config)
        if signature(document, self.codec_id) != original or signature(baseline, self.codec_id) != original:
            fail('snapshot', 'Texture snapshot differs from fresh native facts')
        known = {frame.frame_id: frame for frame in baseline.frames}
        if any(key not in known for key in targets):
            fail('unknown_frame', 'Target names an absent native texture view')
        edits = {}
        for key, incoming in targets.items():
            frame = known[key]
            width, height, rgba = decode_png_rgba(incoming)
            if (width, height) != (frame.width, frame.height):
                fail('geometry', 'Texture targets retain native mip/tile dimensions')
            if rgba != decode_png_rgba(frame.png)[2]:
                edits[key] = rgba
        if not edits:
            self.check()
            if signature(document, self.codec_id) != original:
                fail('snapshot', 'Texture snapshot changed before the unchanged return')
            return baseline.raw
        output, levels = bytearray(baseline.raw), {}
        layout = baseline.state.layout
        for key, rgba in edits.items():
            view = known[key].state
            size = self.mip_size(view.native_width, view.native_height, layout.native_format)
            if view.level not in levels:
                levels[view.level] = (view, bytearray(self.pixels(baseline.raw[view.offset:view.offset + size],
                    view.native_width, view.native_height, layout.native_format)))
            pixels = levels[view.level][1]
            for row in range(view.height):
                start = ((view.native_height - 1 - view.y - row) * view.native_width + view.x) * 4
                pixels[start:start + view.width * 4] = rgba[row * view.width * 4:(row + 1) * view.width * 4]
        for view, pixels in levels.values():
            self.check()
            size = self.mip_size(view.native_width, view.native_height, layout.native_format)
            native = self.encode_pixels(baseline.raw[view.offset:view.offset + size], view.native_width,
                                        view.native_height, bytes(pixels), layout.native_format)
            output[view.offset:view.offset + size] = native
        result = bytes(output)
        checked = self.decode(result, config)
        for frame in checked.frames:
            expected = edits.get(frame.frame_id)
            if expected is None:
                expected = decode_png_rgba(known[frame.frame_id].png)[2]
            if decode_png_rgba(frame.png)[2] != expected:
                fail('image', 'Native texture write changed a selected or unselected view')
        self.check()
        if signature(document, self.codec_id) != original:
            fail('snapshot', 'Texture snapshot changed during native encoding')
        return result


class ExactRawTextureCodec(ExactTextureCodec):
    codec_id, family = 'vn_unity_container:texture2d-raw-explicit', 'raw'


class ExactBc1TextureCodec(ExactTextureCodec):
    codec_id, family = 'vn_unity_container:texture2d-bc1-explicit-palette', 'bc1'


class ExactBc3TextureCodec(ExactTextureCodec):
    codec_id, family = 'vn_unity_container:texture2d-bc3-explicit-palette', 'bc3'
