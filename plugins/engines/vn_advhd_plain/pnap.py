# SPDX-License-Identifier: GPL-3.0-only
"""Explicit PNAP/PNG premultiplied-layer subset. No game data or execution.

Registration is limited to the explicitly qualified archive integration and
exact-profile variants; it does not assert complete game or runtime support.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from PIL import Image, ImageChops, ImageMath

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                             RasterImageCodec, decode_png_rgba, encode_rgba_png)

VARIANT = 'pnap-rgba8-premultiplied-layers-v1'
MAX_NATIVE = 128 * 1024 * 1024
MAX_LAYER = 32 * 1024 * 1024
MAX_LAYERS = 4096
MAX_PIXELS = 128_000_000
MAX_VIEWS = 256 * 1024 * 1024
PNG = b'\x89PNG\r\n\x1a\n'


def fail(code, text):
    raise GameAssetError(code, text)


@dataclass(frozen=True)
class _Layer:
    ordinal: int
    offset: int
    size: int
    width: int
    height: int


@dataclass(frozen=True)
class _Snapshot:
    raw: bytes
    layers: tuple
    frames: tuple


def _config(config):
    if not isinstance(config, Mapping):
        fail('config', 'Select the explicit PNAP premultiplied RGBA8 variant')
    pairs = []
    for pair in config.items():
        if len(pairs) >= 1 or type(pair) is not tuple or len(pair) != 2:
            fail('config', 'Select the explicit PNAP premultiplied RGBA8 variant')
        pairs.append(pair)
    if len(pairs) != 1 or any(type(value) is not str for value in pairs[0]) or pairs[0] != ('variant', VARIANT):
        fail('config', 'Select the explicit PNAP premultiplied RGBA8 variant')


def _layout(raw):
    if type(raw) is not bytes or not 20 <= len(raw) <= MAX_NATIVE:
        fail('limit', 'PNAP requires bounded immutable native bytes')
    marker, declared, width, height, count = struct.unpack_from('<4sIIII', raw)
    if (marker != b'PNAP' or not 1 <= count <= MAX_LAYERS or declared != 12 + 44 * count
            or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or 20 + 40 * count > len(raw)):
        fail('variant', 'PNAP header is outside the qualified native variant')
    cursor, result, pixels = 20 + 40 * count, [], 0
    for ordinal in range(count):
        descriptor = struct.unpack_from('<10I', raw, 20 + 40 * ordinal)
        length = descriptor[9]
        if not length:
            continue
        if descriptor[0] != 0:
            fail('variant', 'PNAP nonempty layers require the qualified descriptor type')
        if length > MAX_LAYER or length > len(raw) - cursor or length < 33:
            fail('bounds', 'PNAP layer is outside its bounded native container')
        layer = raw[cursor:cursor + length]
        if layer[:8] != PNG or layer[12:16] != b'IHDR' or layer[24:26] != b'\x08\x06':
            fail('variant', 'PNAP layer requires native RGBA8 PNG bytes')
        layer_width, layer_height = struct.unpack_from('>II', layer, 16)
        if (not 1 <= layer_width <= 8192 or not 1 <= layer_height <= 8192
                or layer_width * layer_height > 8_300_000
                or (layer_width, layer_height) != descriptor[4:6]):
            fail('geometry', 'PNAP layer geometry differs from its native descriptor')
        pixels += layer_width * layer_height
        if pixels > MAX_PIXELS:
            fail('limit', 'PNAP document exceeds the aggregate pixel budget')
        result.append(_Layer(ordinal, cursor, length, layer_width, layer_height))
        cursor += length
    if cursor != len(raw) or not result:
        fail('variant', 'PNAP requires exact payload bounds and a visible layer')
    return tuple(result)


def _png_parts(raw):
    """Capture bounded complete chunks after SDK validation."""
    position, chunks, seen = 8, [], 0
    while True:
        if position + 12 > len(raw) or seen >= 16_384:
            fail('variant', 'PNAP PNG chunk extent exceeds native bounds')
        seen += 1
        length = struct.unpack_from('>I', raw, position)[0]
        end = position + 12 + length
        if end > len(raw):
            fail('variant', 'PNAP PNG chunk exceeds its native layer')
        kind = raw[position + 4:position + 8]
        chunks.append((kind, raw[position:end]))
        position = end
        if kind == b'IEND':
            return tuple(chunks), raw[position:]


def _preserve_png_metadata(original, rebuilt):
    """Copy qualified native metadata around freshly encoded contiguous IDAT."""
    before, trailing = _png_parts(original)
    after, _ = _png_parts(rebuilt)
    if not before or not after or before[0] != after[0] or before[0][0] != b'IHDR':
        fail('nonrepresentable', 'PNAP edit would change the native PNG header')
    # Only metadata whose preservation is qualified for this explicit RGBA8
    # variant is admitted. Unknown pixel-dependent chunks remain fail closed.
    allowed = {b'IHDR', b'IDAT', b'IEND', b'sRGB', b'gAMA', b'pHYs', b'cHRM', b'bKGD', b'tEXt'}
    if any(kind not in allowed for kind, _ in before):
        fail('nonrepresentable', 'PNAP PNG metadata requires an unqualified preservation rule')
    encoded_data = tuple(chunk for kind, chunk in after if kind == b'IDAT')
    if not encoded_data:
        fail('variant', 'PNAP encoded PNG has no image data')
    result, inserted = [PNG], False
    for kind, chunk in before:
        if kind == b'IDAT':
            if not inserted:
                result.extend(encoded_data)
                inserted = True
        else:
            result.append(chunk)
    if not inserted:
        fail('variant', 'PNAP native PNG has no image data')
    result.append(trailing)
    if sum(len(part) for part in result) > MAX_LAYER:
        fail('limit', 'PNAP PNG reconstruction exceeds the layer budget')
    return b''.join(result)


def _to_straight(raw, width, height):
    with Image.frombytes('RGBA', (width, height), raw) as source:
        channels = source.split()
        try:
            alpha = channels[3]
            for channel in channels[:3]:
                with ImageChops.subtract(channel, alpha) as difference:
                    if difference.getbbox() is not None:
                        fail('variant', 'PNAP RGB bytes violate the qualified premultiplied-alpha rule')
            alpha_i = alpha.convert('I')
            with Image.new('L', source.size, 1) as one:
                with ImageChops.lighter(alpha, one) as safe_alpha:
                    divisor = safe_alpha.convert('I')
            converted = []
            try:
                for channel in channels[:3]:
                    component = channel.convert('I')
                    try:
                        value = ImageMath.lambda_eval(lambda v: (v['c'] * 255 + v['a'] / 2) / v['d'],
                                                      c=component, a=alpha_i, d=divisor)
                        converted.append(value.convert('L'))
                        value.close()
                    finally:
                        component.close()
                with Image.merge('RGBA', (*converted, alpha)) as straight:
                    return straight.tobytes()
            finally:
                for component in converted:
                    component.close()
                divisor.close()
                alpha_i.close()
        finally:
            for channel in channels:
                channel.close()


def _to_native(raw, width, height):
    with Image.frombytes('RGBA', (width, height), raw) as source:
        channels = source.split()
        alpha_i = channels[3].convert('I')
        converted = []
        try:
            for channel in channels[:3]:
                component = channel.convert('I')
                try:
                    value = ImageMath.lambda_eval(lambda v: (v['c'] * v['a'] + 127) / 255, c=component, a=alpha_i)
                    converted.append(value.convert('L'))
                    value.close()
                finally:
                    component.close()
            with Image.merge('RGBA', (*converted, channels[3])) as native:
                result = native.tobytes()
            if _to_straight(result, width, height) != raw:
                fail('nonrepresentable', 'PNAP premultiplied alpha cannot represent this edit exactly')
            return result
        finally:
            for component in converted:
                component.close()
            alpha_i.close()
            for channel in channels:
                channel.close()


class PnapImageCodec:
    api_version = 1
    codec_id = 'vn_advhd_plain:pnap'
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    validate_config = staticmethod(_config)

    def decode(self, raw, config):
        _config(config)
        layers = _layout(raw)
        frames, byte_count = [], 0
        for layer in layers:
            width, height, pixels = decode_png_rgba(raw[layer.offset:layer.offset + layer.size])
            if (width, height) != (layer.width, layer.height):
                fail('geometry', 'PNAP validated PNG dimensions changed')
            png = encode_rgba_png(width, height, _to_straight(pixels, width, height))
            byte_count += len(png)
            if byte_count > MAX_VIEWS:
                fail('limit', 'PNAP editable PNG views exceed the aggregate byte budget')
            frames.append(ImageFrame(f'layer-{layer.ordinal:04d}', png, width, height, state=layer))
        frames = tuple(frames)
        return ImageDocument(self.codec_id, raw, frames, _Snapshot(raw, layers, frames))

    def encode(self, document, replacements, config):
        _config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.api_version) is not int or document.api_version != 1
                or type(document.state) is not _Snapshot):
            fail('snapshot', 'PNAP export requires its original codec snapshot')
        if not isinstance(replacements, Mapping):
            fail('contract', 'PNAP replacements must be a frame mapping')
        pairs = []
        for pair in replacements.items():
            if (len(pairs) >= MAX_LAYERS or type(pair) is not tuple or len(pair) != 2
                    or type(pair[0]) is not str or type(pair[1]) is not bytes):
                fail('contract', 'PNAP replacement frames must be bounded immutable PNGs')
            pairs.append(pair)
        frozen = dict(pairs)
        if len(frozen) != len(pairs):
            fail('contract', 'PNAP replacement keys must be unique')
        baseline = self.decode(document.raw, config)
        if (document.raw != document.state.raw or document.frames != baseline.frames
                or document.state.layers != baseline.state.layers
                or document.state.frames != baseline.frames
                or any(a.state != b.state for a, b in zip(document.frames, baseline.frames))
                or any(a.state != b.state for a, b in zip(document.state.frames, baseline.frames))):
            fail('snapshot', 'PNAP public or native snapshot has changed')
        known = {frame.frame_id: frame for frame in baseline.frames}
        if set(frozen) - set(known):
            fail('unknown_frame', 'PNAP replacement references an absent layer')
        if not frozen:
            return baseline.raw
        native_png = RasterImageCodec('vn_advhd_plain:pnap-png')
        changes = {}
        for key, value in frozen.items():
            frame = known[key]
            width, height, pixels = decode_png_rgba(value)
            if (width, height) != (frame.width, frame.height):
                fail('geometry', 'PNAP edits must retain layer dimensions')
            if pixels == decode_png_rgba(frame.png)[2]:
                continue
            native_pixels = _to_native(pixels, width, height)
            layer = frame.state
            raw_png = baseline.raw[layer.offset:layer.offset + layer.size]
            original = native_png.decode(raw_png, {'format': 'png'})
            if len(original.frames) != 1:
                fail('limit', 'PNAP layer exceeds the single native view budget')
            replacement = encode_rgba_png(width, height, native_pixels)
            encoded = native_png.encode(original, {original.frames[0].frame_id: replacement}, {'format': 'png'})
            changes[layer.ordinal] = _preserve_png_metadata(raw_png, encoded)
        if not changes:
            return baseline.raw
        head_end = 20 + 40 * struct.unpack_from('<I', baseline.raw, 16)[0]
        head = bytearray(baseline.raw[:head_end])
        parts = []
        for layer in baseline.state.layers:
            native = changes.get(layer.ordinal, baseline.raw[layer.offset:layer.offset + layer.size])
            struct.pack_into('<I', head, 20 + layer.ordinal * 40 + 36, len(native))
            parts.append(native)
        if len(head) + sum(len(part) for part in parts) > MAX_NATIVE:
            fail('limit', 'PNAP reconstruction exceeds its native byte budget')
        result = bytes(head) + b''.join(parts)
        fresh = self.decode(result, config)
        for frame in fresh.frames:
            expected = frozen.get(frame.frame_id, known[frame.frame_id].png)
            if decode_png_rgba(frame.png)[2] != decode_png_rgba(expected)[2]:
                fail('verify', 'PNAP reconstructed layer differs from requested pixels')
        return result
