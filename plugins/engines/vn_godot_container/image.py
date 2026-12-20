# SPDX-License-Identifier: GPL-3.0-only
"""Conservative loader-first/per-level GST2 channels; old codecs unchanged."""
from hashlib import sha256
from io import BytesIO
import struct

from PIL import Image

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, RasterImageCodec

from . import ctex as base

VARIANT = 'gst2-rgb8-rgba8-loader-first-per-level-mips-v1'
CONFIG = {'variant': VARIANT}
CODEC_ID = 'vn_godot_container:gst2-loader-first-mip-views'
MODE_BOX = 'loader-first-verified-color-box'
MODE_MANUAL = 'loader-first-independent-mip-views'
MAX_FRAMES = 4096


def fail(message, code='image'):
    raise GameAssetError(code, message)


def capture_config(config):
    selected = base.capture_map(config, {'variant'}, 1)
    if set(selected) != {'variant'} or type(selected['variant']) is not str or selected['variant'] != VARIANT:
        fail('Select the explicit combined color and independent-mip policy', 'config')
    return VARIANT


def channel_format(raw, selected):
    """Actual native channel authority, after complete public raster validation."""
    if selected == 'png':
        parts, _trailer = base.png_parts(raw)
        color = parts[0][1][9]
        if color == 2:
            return 'RGBA' if any(kind == b'tRNS' for kind, _, _ in parts) else 'RGB'
        if color == 6:
            return 'RGBA'
        fail('Combined GST2 PNG needs native RGB or RGBA channels', 'variant')
    try:
        with Image.open(BytesIO(raw)) as image:
            if image.format != 'WEBP' or image.mode not in ('RGB', 'RGBA'):
                fail('Combined GST2 WebP needs native RGB or RGBA channels', 'variant')
            return image.mode
    except GameAssetError:
        raise
    except (OSError, ValueError, TypeError, OverflowError) as error:
        raise GameAssetError('image', 'Combined GST2 native channel metadata cannot be checked') from error


def frame_shape(document):
    return tuple((frame.frame_id, frame.width, frame.height) for frame in document.frames)


def capture_document(document):
    # Dataclass defaults live on the class too: deleting an instance's API or
    # state slot must not silently recover the class default during capture.
    try:
        if type(document) is not ImageDocument:
            fail('Combined GST2 requires an exact ImageDocument', 'contract')
        fields = object.__getattribute__(document, '__dict__')
        if type(fields) is not dict or set(fields) != {'codec_id', 'raw', 'frames', 'state', 'api_version'}:
            fail('Combined GST2 document fields are missing or unknown', 'contract')
        frames = fields['frames']
        if type(frames) is not tuple or not 1 <= len(frames) <= MAX_FRAMES:
            fail('Combined GST2 frame tuple changed', 'contract')
        for frame in frames:
            if type(frame) is not ImageFrame:
                fail('Combined GST2 requires exact ImageFrames', 'contract')
            values = object.__getattribute__(frame, '__dict__')
            if type(values) is not dict or set(values) != {'frame_id', 'png', 'width', 'height', 'state'}:
                fail('Combined GST2 frame fields are missing or unknown', 'contract')
        return base.capture_document(document)
    except GameAssetError:
        raise
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OverflowError) as error:
        raise GameAssetError('contract', 'Combined GST2 document cannot be captured safely') from error


class LoaderFirstGST2ImageCodec:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    def __init__(self, checkpoint=None):
        self._checkpoint = checkpoint

    def check(self):
        if self._checkpoint is not None:
            self._checkpoint()

    @staticmethod
    def validate_config(config):
        capture_config(config)

    def delegate(self):
        return RasterImageCodec('vn_godot_container:gst2-raster', self.version)

    def prepare(self, raw):
        self.check()
        if type(raw) is not bytes or not 56 <= len(raw) <= base.MAX_NATIVE or raw[:4] != b'GST2':
            fail('A bounded explicit GST2 source is required')
        version, width, height, options, mip_limit, zero1, zero2, zero3 = struct.unpack_from('<8I', raw, 4)
        storage, inner_width, inner_height, mips, descriptor = struct.unpack_from('<IHHII', raw, 36)
        if (version != 1 or storage not in (1, 2) or descriptor not in (4, 5)
                or zero1 or zero2 or zero3 or options & ~base.OPTION_MASK or mip_limit != 0xffffffff):
            fail('GST2 metadata requires another explicit variant', 'variant')
        if options & (1 << 22):
            fail('Loader-first variant requires STREAM disabled and a full-resolution first mip', 'variant')
        if (not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > base.MAX_PIXELS
                or (inner_width, inner_height) != (width, height)):
            fail('GST2 color dimensions exceed or differ from the explicit variant', 'geometry')
        full_mips = max(width, height).bit_length() - 1
        if mips not in (0, full_mips) or bool(options & base.HAS_MIPS) != bool(mips):
            fail('GST2 requires either no mips or a complete declared chain', 'variant')
        selected = 'png' if storage == 1 else 'webp'
        delegate, levels = self.delegate(), []
        position, current_width, current_height = 52, width, height
        previous, first_channels, compatible, total_pixels = None, None, True, 0
        native_channels = []
        # There is no exception fallback from the old parser. Every declared
        # level is decoded and checked even after a mathematical mismatch.
        for ordinal in range(mips + 1):
            self.check()
            if position + 4 > len(raw):
                fail('GST2 mip length is truncated')
            length = struct.unpack_from('<I', raw, position)[0]
            position += 4
            if not 1 <= length <= len(raw) - position:
                fail('GST2 mip exceeds its complete native boundary')
            native = raw[position:position + length]
            position += length
            total_pixels += current_width * current_height
            if total_pixels > base.MAX_CHAIN_PIXELS:
                fail('GST2 mip chain exceeds its aggregate pixel budget', 'limit')
            base.preflight_canvas(native, selected, current_width, current_height)
            decoded = delegate.decode(native, {'format': selected})
            pixels = base.canvas(decoded, current_width, current_height)
            channels = channel_format(native, selected)
            if first_channels is None:
                first_channels = channels
            native_channels.append(channels)
            if descriptor == 4:
                base.require_opaque(pixels)
                base.require_rgb_native(native, selected)
            elif first_channels == 'RGB':
                # Godot converts later RGBA to first RGB. Limit this initial
                # contract to cases where the conversion drops no real alpha;
                # raw/effective RGBA then agree exactly and need no rewriting.
                base.require_opaque(pixels)
            if previous is not None:
                expected_width, expected_height, expected_pixels = base.next_color_mip(*previous)
                if (expected_width, expected_height) != (current_width, current_height) or pixels != expected_pixels:
                    compatible = False
            levels.append((native, decoded, current_width, current_height, sha256(pixels).digest()))
            previous = current_width, current_height, pixels
            current_width, current_height = max(1, current_width // 2), max(1, current_height // 2)
            self.check()
        if position != len(raw):
            fail('Unknown bytes follow the GST2 color mip chain', 'variant')
        mode = MODE_BOX if compatible else MODE_MANUAL
        frames, total_view_bytes = [], 0
        visible = enumerate(levels[:1]) if compatible else enumerate(levels)
        for ordinal, (_native, decoded, _width, _height, _pixels_sha) in visible:
            for frame in decoded.frames:
                self.check()
                key = frame.frame_id if compatible else f'mip-{ordinal}-{frame.frame_id}'
                total_view_bytes += len(frame.png)
                if len(frames) >= MAX_FRAMES or total_view_bytes > base.MAX_VIEW:
                    fail('Combined GST2 display frames exceed their aggregate budget', 'limit')
                frames.append(ImageFrame(key, frame.png, frame.width, frame.height,
                    state=('base-view', frame.state['x'], frame.state['y']) if compatible else
                          ('mip-view', ordinal, frame.state['x'], frame.state['y'])))
        state = ('gst2-loader-first-mip-snapshot-v1', self.version, len(raw), sha256(raw).digest(), raw[:52],
            mode, first_channels, descriptor,
            tuple((w, h, len(native), sha256(native).digest(), pixels_sha)
                  for native, _decoded, w, h, pixels_sha in levels), tuple(native_channels))
        return ImageDocument(self.codec_id, raw, tuple(frames), state=state), levels, selected, mode, first_channels

    def decode(self, raw, config):
        capture_config(config)
        return self.prepare(raw)[0]

    def box_output(self, raw, levels, selected, channels, targets):
        """Same box arithmetic; preserve each original native channel policy."""
        delegate = self.delegate()
        self.check()
        changed_base = delegate.encode(levels[0][1], targets, {'format': selected})
        if changed_base == levels[0][0]:
            return raw
        width, height = levels[0][2:4]
        base_document = delegate.decode(changed_base, {'format': selected})
        previous = width, height, base.canvas(base_document, width, height)
        # Native RGB remains RGB, including descriptor5 and individual RGB
        # children below an RGBA first level. No implicit channel promotion.
        rgb8 = channel_format(levels[0][0], selected) == 'RGB'
        if rgb8:
            base.require_opaque(previous[2])
            if selected == 'png':
                changed_base = base.rgb_png(changed_base, *previous)
            base.require_rgb_native(changed_base, selected)
        encoded = [changed_base]
        for native, old, expected_width, expected_height, _pixels_sha in levels[1:]:
            self.check()
            current_width, current_height, pixels = base.next_color_mip(*previous)
            if (current_width, current_height) != (expected_width, expected_height) or len(old.frames) != 1:
                fail('GST2 dependent mip geometry changed', 'contract')
            png = base.encode_rgba_png(current_width, current_height, pixels)
            changed = delegate.encode(old, {old.frames[0].frame_id: png}, {'format': selected})
            if channel_format(native, selected) == 'RGB':
                try: base.require_opaque(pixels)
                except GameAssetError as error:
                    raise GameAssetError('nonrepresentable', 'A dependent native RGB mip cannot represent the requested box alpha') from error
                if selected == 'png':
                    changed = base.rgb_png(changed, current_width, current_height, pixels)
                base.require_rgb_native(changed, selected)
            encoded.append(changed)
            previous = current_width, current_height, pixels
        return self.pack(raw[:52], encoded)

    def manual_output(self, raw, levels, selected, channels, targets):
        delegate, encoded = self.delegate(), []
        for ordinal, (native, old, width, height, _pixels_sha) in enumerate(levels):
            self.check()
            local = {frame.frame_id: targets[f'mip-{ordinal}-{frame.frame_id}']
                     for frame in old.frames if f'mip-{ordinal}-{frame.frame_id}' in targets}
            if not local:
                encoded.append(native)
                continue
            changed = delegate.encode(old, local, {'format': selected})
            if changed != native and channel_format(native, selected) == 'RGB':
                decoded = delegate.decode(changed, {'format': selected})
                pixels = base.canvas(decoded, width, height)
                base.require_opaque(pixels)
                if selected == 'png':
                    changed = base.rgb_png(changed, width, height, pixels)
                base.require_rgb_native(changed, selected)
            encoded.append(changed)
        if all(native == original[0] for native, original in zip(encoded, levels)):
            return raw
        return self.pack(raw[:52], encoded)

    def pack(self, header, levels):
        self.check()
        if 52 + sum(4 + len(native) for native in levels) > base.MAX_NATIVE:
            fail('Combined GST2 native output exceeds its byte budget', 'limit')
        return header + b''.join(struct.pack('<I', len(native)) + native for native in levels)

    def native_channel_vector(self, raw, selected):
        count = struct.unpack_from('<I', raw, 44)[0] + 1
        position, channels = 52, []
        for _ in range(count):
            self.check()
            if position + 4 > len(raw): fail('Encoded GST2 mip length changed', 'verify')
            length = struct.unpack_from('<I', raw, position)[0]
            position += 4
            if not 0 < length <= len(raw) - position: fail('Encoded GST2 mip exceeds native bounds', 'verify')
            channels.append(channel_format(raw[position:position + length], selected))
            position += length
        if position != len(raw): fail('Encoded GST2 tail changed', 'verify')
        return tuple(channels)

    def encode(self, document, replacements, config):
        supplied = capture_document(document)
        if supplied[0] != self.codec_id:
            fail('Combined GST2 document has another codec identity', 'contract')
        capture_config(config)
        keys = {frame[0] for frame in supplied[2]}
        targets = base.capture_map(replacements, keys, len(keys))
        total = 0
        for target in targets.values():
            if type(target) is not bytes or not 33 <= len(target) <= base.MAX_PNG:
                fail('Combined GST2 replacements need immutable bounded PNG bytes', 'contract')
            total += len(target)
            if total > base.MAX_TARGET:
                fail('Combined GST2 target PNGs exceed their aggregate budget', 'limit')
        if not base.same(capture_document(document), supplied):
            fail('Combined GST2 document changed while capturing inputs', 'contract')
        fresh, levels, selected, mode, channels = self.prepare(supplied[1])
        if not base.same(capture_document(fresh), supplied):
            fail('Combined GST2 snapshot or display views changed', 'contract')
        geometry = {frame[0]: (frame[2], frame[3]) for frame in supplied[2]}
        level_by_key = {frame.frame_id: 0 if mode == MODE_BOX else frame.state[1] for frame in fresh.frames}
        for key, target in targets.items():
            self.check()
            width, height = geometry[key]
            base.preflight_canvas(target, 'png', width, height)
            actual_width, actual_height, pixels = base.decode_png_rgba(target)
            if (actual_width, actual_height) != (width, height):
                fail('Combined GST2 target geometry changed', 'geometry')
            if channels == 'RGB' or fresh.state[9][level_by_key[key]] == 'RGB':
                try: base.require_opaque(pixels)
                except GameAssetError as error:
                    raise GameAssetError('nonrepresentable', 'A selected native RGB mip must remain opaque') from error
        if mode == MODE_BOX:
            result = self.box_output(supplied[1], levels, selected, channels, targets)
        else:
            result = self.manual_output(supplied[1], levels, selected, channels, targets)
        if result != supplied[1]:
            if self.native_channel_vector(result, selected) != fresh.state[9]:
                fail('The edit changes the first or per-level native channel format', 'nonrepresentable')
            rebuilt, actual_levels, _selected, actual_mode, actual_channels = self.prepare(result)
            if actual_mode != mode or frame_shape(rebuilt) != frame_shape(fresh):
                fail('The edit changes the native mip-view mode or frame identities', 'nonrepresentable')
            if actual_channels != channels:
                fail('The edit changes the actual native RGB/RGBA channel format', 'nonrepresentable')
            if result[:52] != supplied[1][:52] or len(actual_levels) != len(levels):
                fail('Combined GST2 output changed outer metadata or mip count', 'verify')
            if mode == MODE_MANUAL:
                for ordinal, (old_level, new_level) in enumerate(zip(levels, actual_levels)):
                    selected_here = any(f'mip-{ordinal}-{frame.frame_id}' in targets for frame in old_level[1].frames)
                    if not selected_here and old_level[0] != new_level[0]:
                        fail('An unselected native mip changed', 'verify')
            actual_frames = {frame.frame_id: frame for frame in rebuilt.frames}
            for identity, png, width, height, _frame_state in supplied[2]:
                self.check()
                expected = targets.get(identity, png)
                actual = actual_frames[identity]
                if base.decode_png_rgba(actual.png) != base.decode_png_rgba(expected):
                    fail('Combined GST2 output changed target or unselected view pixels', 'verify')
        if not base.same(capture_document(document), supplied):
            fail('Combined GST2 document changed during export', 'contract')
        self.check()
        if not base.same(capture_document(document), supplied):
            fail('Combined GST2 document changed during final checkpoint', 'contract')
        return result
