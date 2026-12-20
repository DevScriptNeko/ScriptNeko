"""Private explicit GST2 RGB8/RGBA8 color candidate. SPDX-License-Identifier: GPL-3.0-only.

Known wire facts and the explicit color-mip policy are documented in PLAN.md.
Only public ScriptNeko SDK raster helpers are used. No game/runtime is loaded.
"""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import struct
import zlib

from PIL import Image

from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, RasterImageCodec,
    decode_png_rgba, encode_rgba_png,
)

VARIANT = 'gst2-v1-png-webp-rgba8-color-v1'
RGB8_VARIANT = 'gst2-v1-png-webp-rgb8-color-v1'
POLICY = 'verified-color-box-rgba8-v1'
MAX_NATIVE = 128 * 1024**2
MAX_VIEW = 256 * 1024**2
MAX_TARGET = 64 * 1024**2
MAX_PNG = 32 * 1024**2
MAX_PIXELS = 16000000
MAX_CHAIN_PIXELS = 24000000
OPTION_MASK = sum(1 << bit for bit in (22, 23, 24, 26, 27))
HAS_MIPS = 1 << 23


def fail(message, code='image'):
    raise GameAssetError(code, message)


def capture_map(value, allowed, maximum):
    if not isinstance(value, Mapping):
        fail('GST2 inputs require a bounded mapping', 'contract')
    result = {}
    try:
        for key, item in value.items():
            if (type(key) is not str or key not in allowed or key in result
                    or len(result) >= maximum):
                fail('GST2 mapping has duplicate, unknown or excess keys', 'contract')
            result[key] = item
    except GameAssetError:
        raise
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OverflowError, OSError) as error:
        raise GameAssetError('contract', 'GST2 mapping cannot be captured safely') from error
    return result


def capture_config(value):
    result = capture_map(value, {'variant', 'mipmap_policy'}, 2)
    if (set(result) != {'variant', 'mipmap_policy'}
            or type(result['variant']) is not str or result['variant'] not in (VARIANT, RGB8_VARIANT)
            or type(result['mipmap_policy']) is not str or result['mipmap_policy'] != POLICY):
        label = 'RGB8' if type(result.get('variant')) is str and result['variant'] == RGB8_VARIANT else 'RGBA8'
        fail('Select the explicit GST2 ' + label + ' color/mip policy', 'config')
    return result


def primitive(value, remaining, depth=0):
    remaining[0] -= 1
    if depth > 24 or remaining[0] < 0:
        fail('GST2 snapshot state exceeds its typed bound', 'contract')
    kind = type(value)
    if kind is tuple and len(value) <= 4096:
        return tuple(primitive(item, remaining, depth + 1) for item in value)
    if kind is bytes and len(value) <= 65536:
        return value
    if kind is str and len(value) <= 256:
        return value
    if kind is int and value.bit_length() <= 64:
        return value
    if value is None or kind is bool:
        return value
    fail('GST2 snapshot state is not a bounded primitive tuple', 'contract')


def same(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is tuple:
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    return left == right


def capture_document(document):
    if type(document) is not ImageDocument:
        fail('GST2 export requires an original ImageDocument', 'contract')
    try:
        identity, raw, frames, state, api = (object.__getattribute__(document, name)
                                            for name in ('codec_id', 'raw', 'frames', 'state', 'api_version'))
        if (type(identity) is not str or len(identity) > 128 or type(api) is not int or api != 1
                or type(raw) is not bytes or not 56 <= len(raw) <= MAX_NATIVE
                or type(frames) is not tuple or not 1 <= len(frames) <= 4096):
            fail('GST2 document identity, source or frames changed', 'contract')
        captured, total, identifiers = [], 0, set()
        state_budget = [65536]
        for frame in frames:
            if type(frame) is not ImageFrame:
                fail('GST2 frames must retain their SDK type', 'contract')
            key, png, width, height, frame_state = (object.__getattribute__(frame, name)
                for name in ('frame_id', 'png', 'width', 'height', 'state'))
            if (type(key) is not str or not 1 <= len(key) <= 128 or key in identifiers
                    or type(png) is not bytes or not 33 <= len(png) <= MAX_PNG
                    or type(width) is not int or type(height) is not int
                    or not 1 <= width <= 8192 or not 1 <= height <= 8192
                    or width * height > MAX_PIXELS):
                fail('GST2 frame identity, geometry or display bytes changed', 'contract')
            total += len(png)
            if total > MAX_VIEW:
                fail('GST2 display frames exceed the byte budget', 'limit')
            identifiers.add(key)
            captured.append((key, png, width, height, primitive(frame_state, state_budget)))
        return identity, raw, tuple(captured), primitive(state, state_budget), api
    except GameAssetError:
        raise
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OverflowError) as error:
        raise GameAssetError('contract', 'GST2 document fields cannot be captured safely') from error


def next_color_mip(width, height, rgba):
    """Exact half-up color average on independent, unassociated L channels."""
    if (type(width) is not int or type(height) is not int or type(rgba) is not bytes
            or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or width * height > MAX_PIXELS or len(rgba) != width * height * 4):
        fail('GST2 mip input exceeds its RGBA bounds', 'limit')
    out_width, out_height = max(1, width // 2), max(1, height // 2)
    factor = (1 if width == 1 else 2, 1 if height == 1 else 2)
    box = (0, 0, out_width * factor[0], out_height * factor[1])
    # RGBA.reduce() premultiplies alpha. Reduce separate L channels instead,
    # retaining exact straight color values even beneath zero alpha.
    with Image.frombytes('RGBA', (width, height), rgba) as source:
        channels, reduced = source.split(), []
        try:
            for channel in channels:
                reduced.append(channel.reduce(factor, box=box))
            with Image.merge('RGBA', tuple(reduced)) as result:
                if result.size != (out_width, out_height):
                    fail('Color-mip backend returned an unexpected canvas', 'contract')
                pixels = result.tobytes()
        finally:
            for channel in reduced:
                channel.close()
            for channel in channels:
                channel.close()
    if len(pixels) != out_width * out_height * 4:
        fail('Color-mip backend returned an unexpected RGBA length', 'contract')
    return out_width, out_height, pixels


def require_opaque(pixels):
    if (type(pixels) is not bytes or not 4 <= len(pixels) <= MAX_PIXELS * 4 or len(pixels) % 4
            or pixels[3::4].count(255) != len(pixels) // 4):
        fail('The explicit GST2 RGB8 variant requires every pixel to be opaque', 'variant')


def png_parts(raw):
    """Bounded private framing over a fresh SDK-verified PNG, with exact CRCs."""
    if type(raw) is not bytes or not 33 <= len(raw) <= MAX_NATIVE or raw[:8] != b'\x89PNG\r\n\x1a\n':
        fail('RGB8 PNG requires bounded native bytes')
    view, position, parts = memoryview(raw), 8, []
    while position < len(raw):
        if len(parts) >= 16384 or position + 12 > len(raw):
            fail('RGB8 PNG chunk table exceeds its bound')
        size = struct.unpack_from('>I', raw, position)[0]
        end = position + 12 + size
        if end > len(raw):
            fail('RGB8 PNG chunk exceeds its native bytes')
        kind = raw[position + 4:position + 8]
        payload = view[position + 8:end - 4]
        if (any(not (65 <= value <= 90 or 97 <= value <= 122) for value in kind)
                or zlib.crc32(payload, zlib.crc32(kind)) & 0xffffffff != struct.unpack_from('>I', raw, end - 4)[0]):
            fail('RGB8 PNG chunk type or checksum changed')
        parts.append((kind, payload, view[position:end]))
        position = end
        if kind == b'IEND':
            if size or parts[0][0] != b'IHDR' or len(parts[0][1]) != 13 or sum(part[0] == b'IHDR' for part in parts) != 1:
                fail('RGB8 PNG framing changed')
            if not any(part[0] == b'IDAT' for part in parts):
                fail('RGB8 PNG lacks image data')
            return parts, view[position:]
    fail('RGB8 PNG image end is missing')


def require_rgb_native(raw, selected):
    if selected == 'png':
        parts, _trailer = png_parts(raw)
        if parts[0][1][9] != 2 or any(kind == b'tRNS' for kind, _payload, _encoded in parts):
            fail('The RGB8 variant requires native RGB PNG without a transparency key', 'variant')
        return
    try:
        with Image.open(BytesIO(raw)) as image:
            # Godot's WebP reader chooses RGB/RGBA from WebPGetFeatures, not
            # from whether alpha values happen to be opaque. Pillow exposes
            # that encoded alpha-plane distinction through its public mode.
            if image.format != 'WEBP' or image.mode != 'RGB':
                fail('The RGB8 variant requires native WebP without an alpha plane', 'variant')
    except GameAssetError:
        raise
    except (OSError, ValueError, TypeError, OverflowError) as error:
        raise GameAssetError('image', 'RGB8 native channel metadata cannot be checked') from error


def rgb_png(raw, width, height, pixels):
    """Retain RGB runtime format after the SDK's RGBA PNG reconstruction.

    Metadata comes only from that SDK-filtered result, never the original
    color-sensitive chunk set. New filter0 RGB rows are losslessly compressed;
    the complete output is decoded and compared through the public SDK.
    """
    require_opaque(pixels)
    if len(pixels) != width * height * 4:
        fail('RGB8 pixels differ from their native canvas', 'geometry')
    parts, trailer = png_parts(raw)
    header = bytes(parts[0][1])
    if header[:8] != struct.pack('>II', width, height) or header[8:] not in (b'\x08\x02\0\0\0', b'\x08\x06\0\0\0'):
        fail('RGB8 native PNG layout differs from its fresh canvas', 'variant')
    if header[9] == 2:
        result = raw
    else:
        compatible = {b'cHRM', b'gAMA', b'iCCP', b'sRGB', b'cICP', b'mDCV', b'cLLI',
                      b'pHYs', b'sPLT', b'tIME', b'iTXt', b'tEXt', b'zTXt', b'eXIf'}
        for kind, _payload, _encoded in parts[1:-1]:
            if kind == b'IDAT':
                continue
            if (kind in {b'PLTE', b'tRNS', b'hIST', b'sBIT', b'bKGD'} or not kind[0] & 32
                    or kind not in compatible and not kind[3] & 32):
                fail('RGB8 reconstruction requires SDK-filtered compatible PNG metadata', 'variant')
        compressor, compressed, total = zlib.compressobj(1), [], 0
        for y in range(height):
            row = pixels[y * width * 4:(y + 1) * width * 4]
            rgb = bytearray(width * 3)
            for channel in range(3):
                rgb[channel::3] = row[channel::4]
            block = compressor.compress(b'\0' + rgb)
            total += len(block)
            if total > MAX_NATIVE:
                fail('RGB8 compressed PNG exceeds its native budget', 'limit')
            compressed.append(block)
        block = compressor.flush()
        total += len(block)
        if total > MAX_NATIVE:
            fail('RGB8 compressed PNG exceeds its native budget', 'limit')
        compressed.append(block)

        def chunk(kind, payload):
            return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(payload, zlib.crc32(kind)) & 0xffffffff)

        output = [raw[:8], chunk(b'IHDR', header[:9] + b'\x02' + header[10:])]
        inserted = False
        for kind, _payload, encoded in parts[1:]:
            if kind == b'IDAT':
                if not inserted:
                    output.append(chunk(b'IDAT', b''.join(compressed)))
                    inserted = True
            else:
                output.append(encoded)
        output.append(trailer)
        if sum(map(len, output)) > MAX_NATIVE:
            fail('RGB8 native PNG exceeds its complete byte budget', 'limit')
        result = b''.join(output)
    if decode_png_rgba(result, atlas=True) != (width, height, pixels):
        fail('RGB8 native PNG did not preserve every target sample', 'verify')
    require_rgb_native(result, 'png')
    return result


def canvas(document, width, height):
    """Assemble only freshly created SDK views, including tile boundary pixels."""
    result = bytearray(width * height * 4)
    area = 0
    for frame in document.frames:
        x, y = frame.state['x'], frame.state['y']
        if (frame.state['native_width'], frame.state['native_height']) != (width, height):
            fail('GST2 decoded canvas differs from its descriptor')
        frame_width, frame_height, pixels = decode_png_rgba(frame.png)
        if (frame_width, frame_height) != (frame.width, frame.height):
            fail('GST2 SDK display view changed its dimensions', 'contract')
        if not (0 <= x <= width - frame_width and 0 <= y <= height - frame_height):
            fail('GST2 spatial view exceeds the canvas', 'contract')
        row_size = frame_width * 4
        for row in range(frame_height):
            start = ((y + row) * width + x) * 4
            result[start:start + row_size] = pixels[row * row_size:(row + 1) * row_size]
        area += frame_width * frame_height
    if area != width * height:
        fail('GST2 SDK spatial views do not cover the canvas', 'contract')
    return bytes(result)


def preflight_canvas(raw, selected, width, height):
    """Reject misleading dimensions before entering a raster decoder.

    This is a narrow geometry gate, not a substitute for the SDK's complete
    PNG/WebP validation. Fields follow the public PNG and WebP specifications.
    """
    if selected == 'png':
        if (len(raw) < 33 or raw[:8] != b'\x89PNG\r\n\x1a\n'
                or raw[8:16] != b'\0\0\0\rIHDR'
                or struct.unpack_from('>II', raw, 16) != (width, height)):
            fail('GST2 embedded PNG dimensions differ from its descriptor', 'geometry')
        if raw[24] != 8 or raw[25] not in (2, 6):
            fail('GST2 color PNG requires the explicit eight-bit RGB(A) variant', 'variant')
        return
    if len(raw) < 20 or raw[:4] != b'RIFF' or raw[8:12] != b'WEBP':
        fail('GST2 WebP image lacks its native container')
    end = 8 + struct.unpack_from('<I', raw, 4)[0]
    if not 20 <= end <= len(raw):
        fail('GST2 WebP native size is truncated')
    position, chunks, images = 12, 0, 0
    while position < end:
        chunks += 1
        if chunks > 16384 or position + 8 > end:
            fail('GST2 WebP chunk table exceeds its boundary')
        kind = raw[position:position + 4]
        length = struct.unpack_from('<I', raw, position + 4)[0]
        data = position + 8
        if length > end - data or length + (length % 2) > end - data:
            fail('GST2 WebP chunk exceeds its native boundary')
        geometry = None
        if kind == b'VP8X':
            if length != 10:
                fail('GST2 WebP extended header is truncated')
            geometry = (1 + int.from_bytes(raw[data + 4:data + 7], 'little'),
                        1 + int.from_bytes(raw[data + 7:data + 10], 'little'))
        elif kind == b'VP8L':
            if length < 5 or raw[data] != 0x2f:
                fail('GST2 WebP lossless header is truncated')
            packed = struct.unpack_from('<I', raw, data + 1)[0]
            geometry = 1 + (packed & 0x3fff), 1 + ((packed >> 14) & 0x3fff)
            images += 1
        elif kind == b'VP8 ':
            if length < 10 or raw[data + 3:data + 6] != b'\x9d\x01\x2a':
                fail('GST2 WebP keyframe header is truncated')
            geometry = (struct.unpack_from('<H', raw, data + 6)[0] & 0x3fff,
                        struct.unpack_from('<H', raw, data + 8)[0] & 0x3fff)
            images += 1
        elif kind in (b'ANIM', b'ANMF'):
            fail('GST2 color policy does not admit animated WebP', 'variant')
        if geometry is not None and geometry != (width, height):
            fail('GST2 embedded WebP dimensions differ from its descriptor', 'geometry')
        position = data + length + (length % 2)
    if position != end or images != 1:
        fail('GST2 WebP needs one complete native image')


class GodotGST2ImageCodec:
    api_version = 1
    codec_id = 'vn_godot_container:gst2'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        capture_config(config)

    def _delegate(self):
        return RasterImageCodec('vn_godot_container:gst2-raster', self.version)

    def _prepare(self, raw, variant=VARIANT):
        if type(variant) is not str or variant not in (VARIANT, RGB8_VARIANT):
            fail('Select an explicit GST2 color variant', 'config')
        rgb8 = variant == RGB8_VARIANT
        if type(raw) is not bytes or not 56 <= len(raw) <= MAX_NATIVE or raw[:4] != b'GST2':
            fail('A bounded explicit GST2 source is required')
        version, width, height, options, mip_limit, zero1, zero2, zero3 = struct.unpack_from('<8I', raw, 4)
        storage, inner_width, inner_height, mips, image_format = struct.unpack_from('<IHHII', raw, 36)
        if (version != 1 or storage not in (1, 2) or image_format != (4 if rgb8 else 5)
                or zero1 or zero2 or zero3 or options & ~OPTION_MASK or mip_limit != 0xffffffff):
            fail('GST2 metadata requires another explicit variant', 'variant')
        if (not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > MAX_PIXELS
                or (inner_width, inner_height) != (width, height)):
            fail('GST2 color dimensions exceed or differ from the explicit variant', 'geometry')
        full_mips = max(width, height).bit_length() - 1
        if mips not in (0, full_mips) or bool(options & HAS_MIPS) != bool(mips):
            fail('GST2 requires either no mips or a complete declared chain', 'variant')
        selected = 'png' if storage == 1 else 'webp'
        delegate = self._delegate()
        position, current_width, current_height = 52, width, height
        levels, previous, total_pixels = [], None, 0
        for ordinal in range(mips + 1):
            if position + 4 > len(raw):
                fail('GST2 mip length is truncated')
            length = struct.unpack_from('<I', raw, position)[0]
            position += 4
            if not 1 <= length <= len(raw) - position:
                fail('GST2 mip exceeds its complete native boundary')
            native = raw[position:position + length]
            position += length
            total_pixels += current_width * current_height
            if total_pixels > MAX_CHAIN_PIXELS:
                fail('GST2 mip chain exceeds its aggregate pixel budget', 'limit')
            preflight_canvas(native, selected, current_width, current_height)
            decoded = delegate.decode(native, {'format': selected})
            pixels = canvas(decoded, current_width, current_height)
            if rgb8:
                require_opaque(pixels)
                require_rgb_native(native, selected)
            if previous is not None:
                expected_width, expected_height, expected_pixels = next_color_mip(*previous)
                if (expected_width, expected_height) != (current_width, current_height) or pixels != expected_pixels:
                    fail('Original GST2 mip chain is incompatible with the selected color policy', 'variant')
            levels.append((native, decoded, current_width, current_height, sha256(pixels).digest()))
            previous = current_width, current_height, pixels
            current_width, current_height = max(1, current_width // 2), max(1, current_height // 2)
        if position != len(raw):
            fail('Unknown bytes follow the GST2 color mip chain', 'variant')
        base = levels[0][1]
        frames = tuple(ImageFrame(frame.frame_id, frame.png, frame.width, frame.height,
                       state=('base-view', frame.state['x'], frame.state['y'])) for frame in base.frames)
        if sum(len(frame.png) for frame in frames) > MAX_VIEW:
            fail('GST2 base display views exceed their byte budget', 'limit')
        state = ('gst2-rgb8-color-snapshot-v1' if rgb8 else 'gst2-color-snapshot-v1', self.version, len(raw), sha256(raw).digest(), raw[:52],
                 tuple((w, h, len(native), sha256(native).digest(), pixels_sha)
                       for native, _decoded, w, h, pixels_sha in levels))
        return ImageDocument(self.codec_id, raw, frames, state=state), levels, selected, width, height

    def decode(self, raw, config):
        selected = capture_config(config)
        return self._prepare(raw, selected['variant'])[0]

    def encode(self, document, replacements, config):
        supplied = capture_document(document)
        selected_config = capture_config(config)
        keys = {frame[0] for frame in supplied[2]}
        targets = capture_map(replacements, keys, len(keys))
        total = 0
        for value in targets.values():
            if type(value) is not bytes or not 33 <= len(value) <= MAX_PNG:
                fail('GST2 replacements must be immutable bounded PNG bytes', 'contract')
            total += len(value)
            if total > MAX_TARGET:
                fail('GST2 target PNGs exceed the aggregate budget', 'limit')
        if not same(capture_document(document), supplied):
            fail('GST2 document changed while capturing export inputs', 'contract')
        fresh, levels, selected, width, height = self._prepare(supplied[1], selected_config['variant'])
        if not same(capture_document(fresh), supplied):
            fail('GST2 public snapshot or display views changed', 'contract')
        delegate = self._delegate()
        if selected_config['variant'] == RGB8_VARIANT:
            geometry = {frame[0]: (frame[2], frame[3]) for frame in supplied[2]}
            for key, target in targets.items():
                expected_width, expected_height = geometry[key]
                preflight_canvas(target, 'png', expected_width, expected_height)
                target_width, target_height, pixels = decode_png_rgba(target)
                if (target_width, target_height) != (expected_width, expected_height):
                    fail('GST2 RGB8 target geometry changed', 'geometry')
                require_opaque(pixels)
        changed_base = delegate.encode(levels[0][1], targets, {'format': selected})
        if changed_base == levels[0][0]:
            result = supplied[1]
        else:
            base = delegate.decode(changed_base, {'format': selected})
            previous = width, height, canvas(base, width, height)
            if selected_config['variant'] == RGB8_VARIANT:
                require_opaque(previous[2])
                if selected == 'png':
                    changed_base = rgb_png(changed_base, *previous)
                require_rgb_native(changed_base, selected)
            encoded = [changed_base]
            for native, old, expected_width, expected_height, _sha in levels[1:]:
                current_width, current_height, pixels = next_color_mip(*previous)
                if (current_width, current_height) != (expected_width, expected_height) or len(old.frames) != 1:
                    fail('GST2 dependent mip geometry changed', 'contract')
                png = encode_rgba_png(current_width, current_height, pixels)
                changed_level = delegate.encode(old, {old.frames[0].frame_id: png}, {'format': selected})
                if selected_config['variant'] == RGB8_VARIANT:
                    require_opaque(pixels)
                    if selected == 'png':
                        changed_level = rgb_png(changed_level, current_width, current_height, pixels)
                    require_rgb_native(changed_level, selected)
                encoded.append(changed_level)
                previous = current_width, current_height, pixels
            size = 52 + sum(4 + len(native) for native in encoded)
            if size > MAX_NATIVE:
                fail('GST2 native output exceeds its byte budget', 'limit')
            result = supplied[1][:52] + b''.join(struct.pack('<I', len(native)) + native for native in encoded)
            self._prepare(result, selected_config['variant'])
        if not same(capture_document(document), supplied):
            fail('GST2 document changed during export', 'contract')
        return result
