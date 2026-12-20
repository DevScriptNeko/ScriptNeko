# SPDX-License-Identifier: GPL-3.0-only
"""Separate native Unity2017.4.36f1 DXT5 mip projection; exact palette edits only."""
from collections.abc import Mapping
from dataclasses import dataclass

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame, decode_png_rgba,
    encode_rgba_png, decode_bc3_rgba, encode_bc3_palette_indices)
from .serialized import Reader

CID = 'vn_unity_container:texture2d-bc3-palette'
VARIANT = 'texture2d-dxt5-player-inline-palette-v1'
UNITY = '2017.4.36f1'
MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 32 * 1024**2
MAX_FRAMES = 128
TILE = 2048


def fail(code, message):
    raise GameAssetError(code, message)


def mapping(value, maximum, config=False):
    code = 'config' if config else 'mapping'
    try:
        if not isinstance(value, Mapping) or not 0 <= len(value) <= maximum:
            fail(code, 'Unity BC3 requires bounded literal mapping inputs')
        declared, result, amount = len(value), {}, 0
        for ordinal, pair in enumerate(value.items()):
            if ordinal >= maximum or type(pair) not in (tuple, list) or len(pair) != 2:
                fail(code, 'Unity BC3 mapping item contract differs')
            key, item = pair
            if type(key) is not str or not 1 <= len(key) <= 128 or key in result:
                fail(code, 'Unity BC3 mapping keys must be bounded unique literal strings')
            if config:
                if type(item) is not str or len(item) > 128:
                    fail(code, 'Unity BC3 configuration uses bounded literal strings')
            elif type(item) is not bytes or not 33 <= len(item) <= 32 * 1024**2:
                fail('image', 'Unity BC3 target requires immutable bounded PNG bytes')
            amount += len(item)
            if amount > MAX_BYTES:
                fail('limit', 'Unity BC3 mapping exceeds its aggregate byte limit')
            result[key] = item
        if len(result) != declared:
            fail(code, 'Unity BC3 mapping changed while captured')
        return result
    except GameAssetError:
        raise
    except (AttributeError, TypeError, ValueError, OverflowError, RuntimeError, OSError) as error:
        raise GameAssetError(code, 'Unity BC3 mapping cannot be captured safely') from error


def configuration(config):
    result = mapping(config, 2, True)
    if result != {'variant': VARIANT, 'unity_version': UNITY}:
        fail('config', 'Select the explicit Unity2017.4.36f1 DXT5 exact-palette variant')
    return result


def string(reader, maximum=1024):
    count = reader.count(maximum)
    try:
        value = reader.take(count).decode('utf-8', 'strict')
    except UnicodeError as error:
        raise GameAssetError('metadata', 'Unity BC3 metadata requires strict UTF8') from error
    if any(ord(char) < 32 for char in value):
        fail('metadata', 'Unity BC3 metadata strings contain controls')
    reader.align()
    return value


def level_size(width, height):
    return ((width + 3) // 4) * ((height + 3) // 4) * 16


@dataclass(frozen=True, slots=True)
class Layout:
    unity_version: str
    name: str
    width: int
    height: int
    native_format: int
    mip_count: int
    byte_count: int
    pixel_offset: int
    stream_offset: int
    stream_path: str
    metadata_end: int
    prefix: bytes


def describe(prefix, unity_version, object_size):
    if type(unity_version) is not str or unity_version != UNITY:
        fail('config', 'Unity BC3 metadata requires exact2017.4.36f1 Windows player layout')
    if type(prefix) is not bytes or len(prefix) > 73728 or type(object_size) is not int or not 1 <= object_size <= MAX_BYTES:
        fail('limit', 'Unity BC3 metadata/object input exceeds bounded immutable layout')
    reader = Reader(prefix, 0)
    name = string(reader)
    reader.take(4)  # Forced fallback format is opaque, not the native texture format.
    reader.boolean()
    reader.align()
    width, height, complete, native_format, mips = (reader.number('i') for _ in range(5))
    reader.boolean()
    reader.align()
    images, dimension = reader.number('i'), reader.number('i')
    reader.take(12 + 12 + 8)  # Sampling/wrapping/lightmap/color-space metadata, preserved exactly.
    inline = reader.count(MAX_BYTES)
    pixel_offset = reader.pos
    if (native_format != 12 or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or images != 1 or dimension != 2 or not 1 <= mips <= max(width, height).bit_length()):
        fail('variant', 'Unity BC3 admits only bounded single2D DXT5 native mips')
    pixels = sum(max(1, width >> level) * max(1, height >> level) for level in range(mips))
    expected = sum(level_size(max(1, width >> level), max(1, height >> level)) for level in range(mips))
    if pixels > MAX_PIXELS or expected > MAX_BYTES or complete != expected:
        fail('bounds', 'Unity BC3 complete native mip extent differs from geometry')
    stream_offset, stream_path = 0, ''
    if inline:
        if inline != expected or pixel_offset + inline > object_size:
            fail('bounds', 'Unity BC3 inline mip extent exceeds its object')
    else:
        stream_offset = reader.number('I')
        size = reader.number('I')
        stream_path = string(reader, 4096)
        if size != expected or not stream_path or reader.pos > object_size:
            fail('bounds', 'Unity BC3 streamed mip extent lacks exact metadata')
    return Layout(unity_version, name, width, height, native_format, mips, expected, pixel_offset,
                  stream_offset, stream_path, reader.pos, prefix[:pixel_offset])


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


def values(value, expected, names):
    if type(value) is not expected:
        fail('snapshot', 'Unity BC3 snapshot has a foreign state type')
    return tuple(object.__getattribute__(value, name) for name in names)


def view_fields(view):
    result = values(view, View, ('level', 'offset', 'native_width', 'native_height', 'x', 'y', 'width', 'height'))
    if any(type(item) is not int or not 0 <= item <= MAX_BYTES for item in result):
        fail('snapshot', 'Unity BC3 view facts must be bounded primitive integers')
    return result


def signature(document):
    try:
        identity, raw, frames, state, api = values(document, ImageDocument, ('codec_id', 'raw', 'frames', 'state', 'api_version'))
        if (type(identity) is not str or identity != CID or type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES
                or type(api) is not int or api != 1 or type(frames) is not tuple or not 1 <= len(frames) <= MAX_FRAMES):
            fail('snapshot', 'Unity BC3 native identity differs')
        layout, views = values(state, Snapshot, ('layout', 'views'))
        if type(views) is not tuple or len(views) != len(frames):
            fail('snapshot', 'Unity BC3 native views differ')
        layout_values = values(layout, Layout, tuple(Layout.__dataclass_fields__))
        for name, item in zip(Layout.__dataclass_fields__, layout_values, strict=True):
            if name in ('unity_version', 'name', 'stream_path'):
                if type(item) is not str or len(item) > 4096:
                    fail('snapshot', 'Unity BC3 literal metadata differs')
            elif name == 'prefix':
                if type(item) is not bytes or len(item) > 73728:
                    fail('snapshot', 'Unity BC3 opaque native prefix differs')
            elif type(item) is not int or not 0 <= item <= MAX_BYTES:
                fail('snapshot', 'Unity BC3 numeric native facts differ')
        captured, amount = [], 0
        for frame in frames:
            key, png, width, height, view = values(frame, ImageFrame, ('frame_id', 'png', 'width', 'height', 'state'))
            if (type(key) is not str or not 1 <= len(key) <= 128 or type(png) is not bytes or not 33 <= len(png) <= 32 * 1024**2
                    or type(width) is not int or type(height) is not int or not 1 <= width <= TILE or not 1 <= height <= TILE):
                fail('snapshot', 'Unity BC3 public frame facts differ')
            amount += len(png)
            if amount > MAX_BYTES:
                fail('limit', 'Unity BC3 original views exceed aggregate bounds')
            captured.append((key, png, width, height, view_fields(view)))
        return identity, raw, api, layout_values, tuple(view_fields(view) for view in views), tuple(captured)
    except AttributeError as error:
        raise GameAssetError('snapshot', 'Unity BC3 snapshot is missing a required field') from error


class Bc3TextureCodec:
    api_version = 1
    codec_id = CID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        configuration(config)

    def decode(self, raw, config):
        configuration(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            fail('limit', 'Unity BC3 native object requires bounded immutable bytes')
        layout = describe(raw[:73728], UNITY, len(raw))
        if layout.stream_path:
            fail('package_required', 'Unity BC3 streamed data requires exact native package projection')
        tail = raw[layout.pixel_offset + layout.byte_count:]
        if len(tail) > 7 or any(tail):
            fail('variant', 'Unity BC3 trailing metadata is outside the explicit layout')
        frames, views, cursor, amount = [], [], layout.pixel_offset, 0
        for level in range(layout.mip_count):
            width, height = max(1, layout.width >> level), max(1, layout.height >> level)
            size = level_size(width, height)
            rgba = decode_bc3_rgba(raw[cursor:cursor + size], width, height, cancellation=self.cancellation)
            for y in range(0, height, TILE):
                for x in range(0, width, TILE):
                    self.check()
                    w, h = min(TILE, width - x), min(TILE, height - y)
                    pixels = b''.join(rgba[((height - 1 - y - row) * width + x) * 4:
                        ((height - 1 - y - row) * width + x + w) * 4] for row in range(h))
                    png = encode_rgba_png(w, h, pixels)
                    amount += len(png)
                    if amount > MAX_BYTES or len(frames) >= MAX_FRAMES:
                        fail('limit', 'Unity BC3 public views exceed bounded aggregate')
                    view = View(level, cursor, width, height, x, y, w, h)
                    frames.append(ImageFrame(f'mip-{level:02d}-x{x:04d}-y{y:04d}', png, w, h, view))
                    views.append(view)
            cursor += size
        return ImageDocument(CID, raw, tuple(frames), Snapshot(layout, tuple(views)))

    def encode(self, document, replacements, config):
        original = signature(document)  # Capture before config/target callbacks.
        config, targets = configuration(config), mapping(replacements, MAX_FRAMES)
        if signature(document) != original:
            fail('snapshot', 'Unity BC3 caller snapshot changed during input capture')
        baseline = self.decode(original[1], config)
        if signature(document) != original:
            fail('snapshot', 'Unity BC3 caller snapshot changed during canonical decode')
        if signature(baseline) != original:
            fail('snapshot', 'Unity BC3 public or opaque fields differ from fresh native facts')
        known = {frame.frame_id: frame for frame in baseline.frames}
        if any(key not in known for key in targets):
            fail('unknown_frame', 'Unity BC3 replacement names an absent native view')
        edits = {}
        for key, incoming in targets.items():
            frame = known[key]
            width, height, rgba = decode_png_rgba(incoming)
            if (width, height) != (frame.width, frame.height):
                fail('geometry', 'Unity BC3 edits retain native mip/tile dimensions')
            if rgba != decode_png_rgba(frame.png)[2]:
                edits[key] = rgba
        if not edits:
            if signature(document) != original:
                fail('snapshot', 'Unity BC3 caller snapshot changed before unchanged return')
            return baseline.raw
        output, levels = bytearray(baseline.raw), {}
        for key, rgba in edits.items():
            view = known[key].state
            size = level_size(view.native_width, view.native_height)
            if view.level not in levels:
                levels[view.level] = (view, bytearray(decode_bc3_rgba(baseline.raw[view.offset:view.offset + size],
                    view.native_width, view.native_height, cancellation=self.cancellation)))
            pixels = levels[view.level][1]
            for row in range(view.height):
                start = ((view.native_height - 1 - view.y - row) * view.native_width + view.x) * 4
                pixels[start:start + view.width * 4] = rgba[row * view.width * 4:(row + 1) * view.width * 4]
        for view, pixels in levels.values():
            size = level_size(view.native_width, view.native_height)
            output[view.offset:view.offset + size] = encode_bc3_palette_indices(baseline.raw[view.offset:view.offset + size],
                view.native_width, view.native_height, bytes(pixels), cancellation=self.cancellation)
        result = bytes(output)
        checked = self.decode(result, config)
        for frame in checked.frames:
            expected = edits.get(frame.frame_id)
            if expected is None:
                expected = decode_png_rgba(known[frame.frame_id].png)[2]
            if decode_png_rgba(frame.png)[2] != expected:
                fail('image', 'Unity BC3 native write changed selected or unselected view pixels')
        if signature(document) != original:
            fail('snapshot', 'Unity BC3 caller snapshot changed during native encoding')
        return result
