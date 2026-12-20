# SPDX-License-Identifier: GPL-3.0-only
"""Bounded independent codec for explicitly qualified zlib HZC image frames."""
from collections.abc import Mapping
from dataclasses import dataclass
import struct
import zlib

from PIL import Image, ImageChops
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

VARIANT = 'hzc1-nvsg-raw-zlib-v1'
MAX_NATIVE = 128 * 1024 * 1024
MAX_PIXELS = 128 * 1024 * 1024
MAX_FRAMES = 128
MAX_VIEWS = 256 * 1024 * 1024
MAX_REPLACEMENT = 32 * 1024 * 1024
MAX_PREPARED = 128 * 1024 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


def config(value):
    if not isinstance(value, Mapping):
        fail('config', 'Select the explicit raw zlib HZC variant')
    entries = []
    for pair in value.items():
        if len(entries) >= 1:
            fail('config', 'HZC requires one explicit configuration entry')
        entries.append(pair)
    if (len(entries) != 1 or type(entries[0]) is not tuple or len(entries[0]) != 2
            or any(type(part) is not str for part in entries[0])
            or entries[0] != ('variant', VARIANT)):
        fail('config', 'Select the explicit raw zlib HZC variant')


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    kind: int
    count: int
    native: bytes


@dataclass(frozen=True)
class Snapshot:
    raw: bytes
    layout: Layout
    frames: tuple


def captured(document):
    if (type(document) is not ImageDocument or type(document.codec_id) is not str
            or type(document.api_version) is not int or type(document.raw) is not bytes
            or type(document.frames) is not tuple or type(document.state) is not Snapshot
            or type(document.state.raw) is not bytes or type(document.state.layout) is not Layout
            or type(document.state.frames) is not tuple):
        fail('snapshot', 'HZC requires the original codec snapshot')
    state = document.state
    info = state.layout
    if (any(type(value) is not int for value in (info.width, info.height, info.kind, info.count))
            or type(info.native) is not bytes):
        fail('snapshot', 'HZC layout was modified')
    def frame_values(frames):
        values = []
        if len(frames) > MAX_FRAMES:
            fail('snapshot', 'HZC frame snapshot exceeds bounds')
        for frame in frames:
            if (type(frame) is not ImageFrame or type(frame.frame_id) is not str
                    or type(frame.png) is not bytes or type(frame.width) is not int
                    or type(frame.height) is not int or frame.state is not None):
                fail('snapshot', 'HZC frame snapshot was modified')
            values.append((frame.frame_id, frame.png, frame.width, frame.height))
        return tuple(values)
    return (document.codec_id, document.api_version, document.raw, frame_values(document.frames),
            state.raw, (info.width, info.height, info.kind, info.count, info.native), frame_values(state.frames))


def layout(raw):
    if type(raw) is not bytes or not 46 <= len(raw) <= MAX_NATIVE:
        fail('limit', 'HZC input exceeds native bounds')
    if raw[:4] != b'hzc1' or raw[12:16] != b'NVSG':
        fail('format', 'HZC requires the qualified NVSG header')
    if raw[16:18] != b'\0\1' or raw[28:32] != b'\0' * 4 or raw[36:44] != b'\0' * 8:
        fail('variant', 'HZC version or reserved header fields are unqualified')
    size, header_size = struct.unpack_from('<II', raw, 4)
    kind, width, height = struct.unpack_from('<HHH', raw, 18)
    count = struct.unpack_from('<I', raw, 32)[0] or 1
    if header_size != 32 or kind not in (0, 1, 2, 3, 4) or not width or not height or not 1 <= count <= MAX_FRAMES:
        fail('variant', 'Unsupported HZC layout or frame count')
    channels = 3 if kind == 0 else 4 if kind in (1, 2) else 1
    expected = width * height * channels * count
    if expected != size or expected > MAX_PIXELS:
        fail('limit', 'HZC decoded dimensions exceed their declared bounds')
    if raw[44:45] == b'd' or raw[44:47] == b'TLG':
        fail('variant', 'HZC linked or TLG image needs another codec')
    try:
        stream = zlib.decompressobj()
        pixels = stream.decompress(raw[44:], expected + 1)
    except zlib.error as error:
        raise GameAssetError('format', 'HZC requires a bounded zlib stream') from error
    if len(pixels) != expected or not stream.eof or stream.unused_data or stream.unconsumed_tail:
        fail('format', 'HZC decoded data, stream boundary or trailing bytes are invalid')
    if kind == 4 and not set(pixels).issubset({0, 1}):
        fail('variant', 'HZC indexed image uses an unsupported palette entry')
    return Layout(width, height, kind, count, pixels)


class HzcCodec:
    api_version = 1
    codec_id = 'vn_fvp_plain:hzc'
    version = '1.0.0'
    can_write = True
    parallel_decode = False
    validate_config = staticmethod(config)

    def decode(self, raw, selected):
        config(selected)
        native = layout(raw)
        channels = 3 if native.kind == 0 else 4 if native.kind in (1, 2) else 1
        frame_size = native.width * native.height * channels
        frames, total = [], 0
        for ordinal in range(native.count):
            block = native.native[ordinal * frame_size:(ordinal + 1) * frame_size]
            mode = 'RGB' if channels == 3 else 'RGBA' if channels == 4 else 'L'
            if native.kind == 4:
                block = block.translate(bytes([0, 255] + [0] * 254))
            raw_mode = 'BGR' if channels == 3 else 'BGRA' if channels == 4 else 'L'
            with Image.frombytes(mode, (native.width, native.height), block, 'raw', raw_mode) as source:
                rgba = source.convert('RGBA')
                try:
                    png = encode_rgba_png(native.width, native.height, rgba.tobytes())
                finally:
                    rgba.close()
            total += len(png)
            if total > MAX_VIEWS:
                fail('limit', 'HZC editable views exceed their byte budget')
            frames.append(ImageFrame(f'frame-{ordinal:04d}', png, native.width, native.height))
        frames = tuple(frames)
        return ImageDocument(self.codec_id, raw, frames, Snapshot(raw, native, frames))

    def encode(self, document, replacements, selected):
        before = captured(document)
        if (document.codec_id != self.codec_id or document.api_version != 1
                or not isinstance(replacements, Mapping)):
            fail('snapshot', 'HZC requires the original codec snapshot and a replacement mapping')
        config(selected)
        pairs, total = [], 0
        for item in replacements.items():
            if (len(pairs) >= MAX_FRAMES or type(item) is not tuple or len(item) != 2
                    or type(item[0]) is not str or type(item[1]) is not bytes
                    or len(item[0]) > 128 or len(item[1]) > MAX_REPLACEMENT):
                fail('contract', 'HZC replacements require bounded immutable PNGs')
            total += len(item[1])
            if total > MAX_PREPARED:
                fail('limit', 'HZC prepared replacements exceed their byte budget')
            pairs.append(item)
        if captured(document) != before:
            fail('snapshot', 'HZC source snapshot changed during replacement capture')
        selected_frames = dict(pairs)
        if len(selected_frames) != len(pairs):
            fail('contract', 'HZC replacement frame keys must be unique')
        frozen_config = {'variant': VARIANT}
        baseline = self.decode(before[2], frozen_config)
        if (document.raw != document.state.raw or document.frames != baseline.frames
                or document.state.layout != baseline.state.layout or document.state.frames != baseline.frames):
            fail('snapshot', 'HZC source snapshot changed')
        frames = {frame.frame_id: frame for frame in baseline.frames}
        if set(selected_frames) - set(frames):
            fail('unknown_frame', 'HZC replacement references an absent frame')
        native = baseline.state.layout
        channels = 3 if native.kind == 0 else 4 if native.kind in (1, 2) else 1
        frame_size = native.width * native.height * channels
        pixels = bytearray(native.native)
        changed = False
        for key, png in selected_frames.items():
            frame = frames[key]
            width, height, rgba = decode_png_rgba(png)
            if (width, height) != (native.width, native.height):
                fail('geometry', 'HZC edits must retain frame dimensions')
            if rgba == decode_png_rgba(frame.png)[2]:
                continue
            with Image.frombytes('RGBA', (width, height), rgba) as target:
                if channels in (1, 3):
                    alpha = target.getchannel('A')
                    try:
                        if alpha.getextrema() != (255, 255):
                            fail('nonrepresentable', 'HZC image cannot represent transparency')
                    finally:
                        alpha.close()
                    if channels == 3:
                        with target.convert('RGB') as rgb:
                            block = rgb.tobytes('raw', 'BGR')
                    else:
                        red, green, blue = (target.getchannel(channel) for channel in ('R', 'G', 'B'))
                        try:
                            with ImageChops.difference(red, green) as rg, ImageChops.difference(red, blue) as rb:
                                if rg.getbbox() is not None or rb.getbbox() is not None:
                                    fail('nonrepresentable', 'HZC grayscale images require equal color channels')
                            if native.kind == 4 and sum(red.histogram()[1:255]):
                                fail('nonrepresentable', 'HZC indexed images permit only black or white')
                            block = red.tobytes()
                            if native.kind == 4:
                                block = block.translate(bytes([0] * 255 + [1]))
                        finally:
                            red.close(); green.close(); blue.close()
                else:
                    block = target.tobytes('raw', 'BGRA')
            ordinal = int(key[6:])
            pixels[ordinal * frame_size:(ordinal + 1) * frame_size] = block
            changed = True
        if not changed:
            return baseline.raw
        output = baseline.raw[:44] + zlib.compress(bytes(pixels))
        if len(output) > MAX_NATIVE:
            fail('limit', 'HZC rebuilt data exceed the native byte budget')
        verified = self.decode(output, frozen_config)
        for frame in verified.frames:
            wanted = selected_frames.get(frame.frame_id, frames[frame.frame_id].png)
            if decode_png_rgba(frame.png)[2] != decode_png_rgba(wanted)[2]:
                fail('verify', 'HZC reconstructed pixels differ')
        return output
