# SPDX-License-Identifier: GPL-3.0-only
"""Explicit legacy DXT5 single-level 2D images; exact palette-index edits only."""
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from scriptneko.sdk import decode_bc3_rgba, encode_bc3_palette_indices

CID = 'vn_mages_container:dds-bc3-palette'
VARIANT = 'dds-legacy-dxt5-2d-single-mip-palette-indices-v1'
MAX_PIXELS = 32 * 1024**2
MAX_PNG = 32 * 1024**2
MAX_VIEW_BYTES = 128 * 1024**2
MAX_VIEWS = 64
TILE = 2048


def fail(code, message):
    raise GameAssetError(code, message)


def capture(mapping, maximum, *, config=False):
    code = 'config' if config else 'mapping'
    try:
        if not isinstance(mapping, Mapping):
            fail(code, 'DDS BC3 inputs require a bounded literal mapping')
        declared = len(mapping)
        if not 0 <= declared <= maximum:
            fail(code, 'DDS BC3 inputs require a bounded literal mapping')
        result, size = {}, 0
        for ordinal, item in enumerate(mapping.items()):
            if ordinal >= maximum or type(item) not in (tuple, list) or len(item) != 2:
                fail(code, 'DDS BC3 mapping items exceed their fixed contract')
            key, value = item
            if type(key) is not str or not 1 <= len(key) <= 128 or key in result:
                fail(code, 'DDS BC3 mapping keys must be unique literal strings')
            if config:
                if type(value) is not str or len(key) > 64 or len(value) > 128:
                    fail(code, 'DDS BC3 configuration requires bounded literal strings')
            else:
                if type(value) is not bytes or not 33 <= len(value) <= MAX_PNG:
                    fail('image', 'DDS BC3 targets require bounded immutable PNG bytes')
                size += len(value)
                if size > MAX_VIEW_BYTES:
                    fail('limit', 'DDS BC3 target PNG bytes exceed their aggregate budget')
            result[key] = value
        if len(result) != declared:
            fail(code, 'DDS BC3 mapping changed during capture')
        return result
    except GameAssetError:
        raise
    except (AttributeError, TypeError, ValueError, OverflowError, RuntimeError, OSError) as error:
        raise GameAssetError(code, 'DDS BC3 mapping could not be captured safely') from error


def configuration(config, variant=VARIANT):
    captured = capture(config, 1, config=True)
    if captured != {'variant': variant}:
        fail('config', 'Select the exact codec variant for this legacy single-level DXT5 image')
    return captured


def header(raw):
    if type(raw) is not bytes or not 144 <= len(raw) <= 128 + MAX_PIXELS + 65536:
        fail('limit', 'DDS BC3 requires a bounded complete immutable native image')
    if raw[:4] != b'DDS ':
        fail('variant', 'DDS BC3 requires the legacy DDS magic')
    words = struct.unpack('<31I', raw[4:128])
    if words[0] != 124 or words[18] != 32:
        fail('metadata', 'DDS BC3 header and pixel-format sizes differ')
    flags, height, width, linear, depth, mips = words[1:7]
    if not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > MAX_PIXELS:
        fail('geometry', 'DDS BC3 dimensions exceed the bounded 2D variant')
    if (flags not in (0x81007, 0xA1007) or depth != 0 or mips not in (0, 1)
            or (flags & 0x20000 and mips != 1) or words[26] != 0x1000 or any(words[27:31])):
        fail('variant', 'DDS BC3 requires the explicit single-level noncube nonvolume surface')
    if any(words[7:18]) or words[19:26] != (4, int.from_bytes(b'DXT5', 'little'), 0, 0, 0, 0, 0):
        fail('variant', 'DDS BC3 requires plain DXT5 flags and no unknown pixel/reserved fields')
    amount = ((width + 3) // 4) * ((height + 3) // 4) * 16
    if linear != amount or len(raw) != 128 + amount:
        fail('bounds', 'DDS BC3 declared linear storage and complete block size must match exactly')
    return width, height


@dataclass(frozen=True, slots=True)
class View:
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Snapshot:
    header: bytes
    width: int
    height: int
    views: tuple


def view_signature(view):
    if type(view) is not View:
        fail('snapshot', 'DDS BC3 frame requires its exact native view state')
    try:
        values = tuple(object.__getattribute__(view, name) for name in ('x', 'y', 'width', 'height'))
    except AttributeError as error:
        raise GameAssetError('snapshot', 'DDS BC3 native view is missing a field') from error
    if any(type(value) is not int or not 0 <= value <= 8192 for value in values) or not values[2] or not values[3]:
        fail('snapshot', 'DDS BC3 view geometry is not a typed bounded snapshot')
    return values


def signature(document, codec_id=CID):
    if type(document) is not ImageDocument:
        fail('snapshot', 'DDS BC3 encode requires its original image document')
    try:
        identity, raw, frames, state, api = (object.__getattribute__(document, name)
            for name in ('codec_id', 'raw', 'frames', 'state', 'api_version'))
        if (type(identity) is not str or identity != codec_id or type(api) is not int or api != 1
                or type(raw) is not bytes or len(raw) > 128 + MAX_PIXELS + 65536
                or type(frames) is not tuple or not 1 <= len(frames) <= MAX_VIEWS or type(state) is not Snapshot):
            fail('snapshot', 'DDS BC3 original identity or snapshot types differ')
        original_header, width, height, views = (object.__getattribute__(state, name) for name in ('header', 'width', 'height', 'views'))
        if (type(original_header) is not bytes or len(original_header) != 128
                or type(width) is not int or type(height) is not int
                or type(views) is not tuple or len(views) != len(frames)):
            fail('snapshot', 'DDS BC3 native metadata snapshot differs')
        frozen_frames, total = [], 0
        for frame in frames:
            if type(frame) is not ImageFrame:
                fail('snapshot', 'DDS BC3 requires exact public frame types')
            key, png, w, h, view = (object.__getattribute__(frame, name) for name in ('frame_id', 'png', 'width', 'height', 'state'))
            if (type(key) is not str or len(key) > 128 or type(png) is not bytes or not 33 <= len(png) <= MAX_PNG
                    or type(w) is not int or type(h) is not int or not 1 <= w <= TILE or not 1 <= h <= TILE):
                fail('snapshot', 'DDS BC3 original frame fields differ')
            total += len(png)
            if total > MAX_VIEW_BYTES:
                fail('limit', 'DDS BC3 original views exceed their aggregate byte budget')
            frozen_frames.append((key, png, w, h, view_signature(view)))
        return identity, raw, api, tuple(frozen_frames), (original_header, width, height, tuple(view_signature(view) for view in views))
    except AttributeError as error:
        raise GameAssetError('snapshot', 'DDS BC3 original snapshot is missing a field') from error


class DdsBC3PaletteCodec:
    api_version = 1
    codec_id = CID
    variant = VARIANT
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def validate_config(self, config):
        configuration(config, self.variant)

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def decode(self, raw, config):
        # Immutable native bytes are function-local before any mapping callback.
        self.validate_config(config)
        width, height = header(raw)
        pixels = decode_bc3_rgba(raw[128:], width, height, cancellation=self.cancellation)
        frames, views, view_bytes = [], [], 0
        for y in range(0, height, TILE):
            for x in range(0, width, TILE):
                self.check()
                w, h = min(TILE, width - x), min(TILE, height - y)
                rgba = b''.join(pixels[((y + row) * width + x) * 4:((y + row) * width + x + w) * 4] for row in range(h))
                png = encode_rgba_png(w, h, rgba)
                view_bytes += len(png)
                if view_bytes > MAX_VIEW_BYTES or len(frames) >= MAX_VIEWS:
                    fail('limit', 'DDS BC3 rendered views exceed their fixed budget')
                view = View(x, y, w, h)
                frames.append(ImageFrame(f'base-x{x:04d}-y{y:04d}', png, w, h, view))
                views.append(view)
        return ImageDocument(self.codec_id, raw, tuple(frames), Snapshot(raw[:128], width, height, tuple(views)))

    def encode(self, document, replacements, config):
        original = signature(document, self.codec_id)
        captured_config = configuration(config, self.variant)
        targets = capture(replacements, MAX_VIEWS)
        if signature(document, self.codec_id) != original:
            fail('snapshot', 'DDS BC3 original snapshot changed during input capture')
        baseline = self.decode(original[1], captured_config)
        if signature(document, self.codec_id) != original:
            fail('snapshot', 'DDS BC3 original snapshot changed during canonical decode')
        if signature(baseline, self.codec_id) != original:
            fail('snapshot', 'DDS BC3 public or opaque fields differ from fresh native metadata')
        known = {frame.frame_id: frame for frame in baseline.frames}
        if any(key not in known for key in targets):
            fail('unknown_frame', 'DDS BC3 target names an absent native view')
        edits = []
        for key, incoming in targets.items():
            frame = known[key]
            if incoming == frame.png:
                continue
            width, height, rgba = decode_png_rgba(incoming)
            if (width, height) != (frame.width, frame.height):
                fail('geometry', 'DDS BC3 edits retain exact native view dimensions')
            if rgba != decode_png_rgba(frame.png)[2]:
                edits.append((frame.state, rgba))
        if not edits:
            if signature(document, self.codec_id) != original:
                fail('snapshot', 'DDS BC3 original snapshot changed before unchanged return')
            return baseline.raw
        width, height = baseline.state.width, baseline.state.height
        target = bytearray(width * height * 4)
        for frame in baseline.frames:
            self.check()
            rgba = decode_png_rgba(frame.png)[2]
            view = frame.state
            for row in range(view.height):
                begin = ((view.y + row) * width + view.x) * 4
                target[begin:begin + view.width * 4] = rgba[row * view.width * 4:(row + 1) * view.width * 4]
        for view, rgba in edits:
            for row in range(view.height):
                begin = ((view.y + row) * width + view.x) * 4
                target[begin:begin + view.width * 4] = rgba[row * view.width * 4:(row + 1) * view.width * 4]
        requested = bytes(target)
        del target
        changed = self.encode_payload(baseline.raw[128:], width, height, requested)
        if signature(document, self.codec_id) != original:
            fail('snapshot', 'DDS BC3 original snapshot changed during native encoding')
        return baseline.raw[:128] + changed

    def encode_payload(self, raw, width, height, pixels):
        return encode_bc3_palette_indices(raw, width, height, pixels, cancellation=self.cancellation)
