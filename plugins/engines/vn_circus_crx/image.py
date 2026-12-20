# SPDX-License-Identifier: GPL-3.0-only
"""Independent explicit CRXG rows/palettes and preserved-prefix native writers."""
from collections.abc import Mapping
from dataclasses import dataclass
import struct
import zlib

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                           decode_png_rgba, encode_rgba_png)
from .rowops import predicted, channel_runs, horizontal_delta

VARIANT = 'crxg-comp2-flags1-direct-mode0-v1'
CONFIG = {'variant': VARIANT}
INDEXED2 = 'crxg-comp2-flags1-index256-mode0-v1'
DIRECT3 = 'crxg-comp3-flags17-count1-opaque-compressed-direct-mode0-v1'
INDEXED3 = 'crxg-comp3-flags17-count1-opaque-compressed-index258-mode0-v1'
VARIANTS = (VARIANT, INDEXED2, DIRECT3, INDEXED3)
MAX_RAW = 32 * 1024**2
MAX_PIXELS = 64_000_000
MAX_FRAME_PNGS = 64 * 1024**2
MAX_FRAMES = 128
CHUNK = 65536
INVERT = bytes(255 - value for value in range(256))


def fail(code, message):
    raise GameAssetError(code, message)


def layout(width, height):
    if width <= 8192 and height <= 8192 and width * height <= 8_000_000:
        return (('image', 0, 0, width, height),)
    values = tuple((f'tile-{y // 2048}-{x // 2048}', x, y, min(2048, width - x), min(2048, height - y))
                   for y in range(0, height, 2048) for x in range(0, width, 2048))
    if len(values) > MAX_FRAMES:
        fail('limit', 'CRX canvas exceeds its stable tile budget')
    return values


@dataclass(frozen=True, slots=True)
class _State:
    raw: bytes
    header: bytes
    width: int
    height: int
    colours: int
    views: tuple
    prefix: bytes
    offset: int
    variant: str
    size_slot: int
    palette: bytes


def header(raw, variant=VARIANT):
    if type(raw) is not bytes or not 26 <= len(raw) <= MAX_RAW:
        fail('limit', 'CRX native source exceeds its byte budget')
    magic, left, top, width, height, compression, flags, colours, mode = struct.unpack('<4shhHHHHhH', raw[:20])
    expected = {VARIANT: (2, 1, (0, 1)), INDEXED2: (2, 1, (256,)),
                DIRECT3: (3, 17, (0, 1)), INDEXED3: (3, 17, (258,))}
    if variant not in expected:
        fail('variant', 'Select an explicit CRXG variant')
    want_comp, want_flags, want_colours = expected[variant]
    if magic != b'CRXG' or (compression, flags, mode) != (want_comp, want_flags, 0) or colours not in want_colours:
        fail('variant', 'CRX descriptor does not match the explicit selected variant')
    if not width or not height or width * height > MAX_PIXELS:
        fail('limit', 'CRX canvas exceeds its 64 million pixel budget')
    palette_size = 768 if colours == 256 else 1024 if colours == 258 else 0
    offset, size_slot = 20 + palette_size, -1
    if len(raw) < offset + (30 if compression == 3 else 6):
        fail('truncated', 'CRX palette or auxiliary prefix is incomplete')
    palette = raw[20:offset]
    if compression == 3:
        count = struct.unpack_from('<i', raw, offset)[0]
        if count != 1:
            fail('variant', 'CRX compression3 requires its exact one-opaque-record auxiliary variant')
        size_slot = offset + 20
        offset += 24
        if struct.unpack_from('<I', raw, size_slot)[0] != len(raw) - offset:
            fail('variant', 'CRX compression3 requires its exact compressed-stream-extent word')
    return _State(raw, raw[:20], width, height, colours, layout(width, height),
                  raw[:offset], offset, variant, size_slot, palette)


def inflate(raw, limit, check, start=20):
    if len(raw) < start + 6:
        fail('truncated', 'CRX requires a complete zlib stream')
    cmf, flags = raw[start:start + 2]
    if cmf & 15 != 8 or cmf >> 4 > 7 or ((cmf << 8) | flags) % 31 or flags & 32:
        fail('compression', 'CRX requires ordinary RFC1950 DEFLATE without a preset dictionary')
    decoder, position, count, pending = zlib.decompressobj(15), start, 0, b''
    try:
        while position < len(raw) or pending:
            check()
            if not pending:
                pending = raw[position:position + CHUNK]; position += len(pending)
            before = len(pending)
            value = decoder.decompress(pending, min(CHUNK, limit - count + 1))
            pending = decoder.unconsumed_tail; count += len(value)
            if count > limit:
                fail('limit', 'CRX inflated row stream exceeds its operation budget')
            if decoder.unused_data or decoder.eof and (pending or position != len(raw)):
                fail('trailing', 'CRX contains trailing bytes or another compressed stream')
            if value:
                yield value
            if not value and len(pending) == before:
                fail('compression', 'CRX zlib decoder made no progress')
        if not decoder.eof:
            fail('truncated', 'CRX zlib stream ends before checksum and EOF')
        check()
    except zlib.error as error:
        raise GameAssetError('compression', 'CRX DEFLATE data or Adler checksum is invalid') from error


class _RowsInput:
    def __init__(self, iterator):
        self.iterator, self.buffer, self.position, self.done = iterator, b'', 0, False
    def optional(self):
        if self.position == len(self.buffer):
            if self.done:
                return None
            try:
                self.buffer = next(self.iterator); self.position = 0
            except StopIteration:
                self.done = True
                return None
        value = self.buffer[self.position]; self.position += 1
        return value
    def byte(self):
        value = self.optional()
        if value is None:
            fail('truncated', 'CRX row stream ended inside a row')
        return value
    def take(self, count):
        output = bytearray()
        while len(output) < count:
            if self.position == len(self.buffer):
                value = self.optional()
                if value is None:
                    fail('truncated', 'CRX row stream ended before its literal extent')
                output.append(value)
            amount = min(count - len(output), len(self.buffer) - self.position)
            output.extend(self.buffer[self.position:self.position + amount]); self.position += amount
        return bytes(output)
    def finish(self):
        if self.optional() is not None:
            fail('trailing', 'CRX has row data after its complete canvas')
    def peek(self, count):
        if type(count) is not int or not 1 <= count <= CHUNK:
            fail('row', 'CRX literal lookahead exceeds its bounded buffer')
        if self.position == len(self.buffer):
            if self.done:
                return b''
            try:
                self.buffer = next(self.iterator); self.position = 0
            except StopIteration:
                self.done = True
                return b''
            if type(self.buffer) is not bytes or not 0 < len(self.buffer) <= CHUNK:
                fail('row', 'CRX inflated lookahead violates its bounded byte contract')
        return self.buffer[self.position:self.position + count]


def index_rows(state, check):
    stream = _RowsInput(iter(inflate(state.raw, state.width * state.height, check, state.offset)))
    for _ in range(state.height):
        check(); yield stream.take(state.width)
    stream.finish()


def palette_channels(state):
    width = 3 if state.colours == 256 else 4
    # Explicit author-reader display rule. Preserve original palette bytes and
    # any fourth byte; it is not interpreted as alpha.
    rgb = tuple((state.palette[start], 255 if state.palette[start:start + 3] == b'\xff\0\xff'
                 else state.palette[start + 1], state.palette[start + 2])
                for start in range(0, len(state.palette), width))
    return tuple(bytes(value[channel] for value in rgb) for channel in range(3))


def rows(state, check):
    width, height = state.width, state.height
    if state.colours in (256, 258):
        red, green, blue = palette_channels(state)
        for indices in index_rows(state, check):
            rgba = bytearray(width * 4)
            rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = indices.translate(red), indices.translate(green), indices.translate(blue), b'\xff' * width
            yield bytes(rgba)
        return
    channels = 3 if state.colours == 0 else 4
    amount = width * channels
    stream = _RowsInput(iter(inflate(state.raw, 3 * amount * height + height, check, state.offset)))
    previous = None
    for y in range(height):
        check(); control = stream.byte()
        if control in (0, 1, 2, 3):
            row = predicted(control, stream.take(amount), previous, channels, check, fail)
        elif control == 4:
            row = bytearray(amount)
            for channel in range(channels):
                row[channel::channels] = channel_runs(stream, width, check, fail)
        else:
            fail('row', 'CRX row control is outside the admitted grammar')
        previous = row
        rgba = bytearray(width * 4)
        if channels == 3:
            rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = row[2::3], row[1::3], row[0::3], b'\xff' * width
        else:
            rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = row[3::4], row[2::4], row[1::4], bytes(row[0::4]).translate(INVERT)
        yield bytes(rgba)
    stream.finish()


def pixels(state, check):
    output = bytearray(state.width * state.height * 4)
    step = state.width * 4
    for y, row in enumerate(rows(state, check)):
        output[y * step:(y + 1) * step] = row
    return output


def extract(canvas, canvas_width, x, y, width, height):
    step = canvas_width * 4
    return b''.join(canvas[(y + row) * step + x * 4:(y + row) * step + (x + width) * 4] for row in range(height))


def config_value(config):
    if not isinstance(config, Mapping):
        fail('config', 'CRX requires an explicit variant object')
    values = []
    try:
        for item in config.items():
            if len(values) >= 2 or type(item) not in (tuple, list) or len(item) != 2:
                fail('config', 'CRX configuration has unknown fields')
            key, value = item
            if type(key) is not str or type(value) is not str:
                fail('config', 'CRX configuration requires exact text fields')
            values.append((key, value))
    except (TypeError, AttributeError, OverflowError, UnicodeError) as error:
        raise GameAssetError('config', 'CRX configuration is malformed') from error
    if len(values) != 1 or values[0][0] != 'variant' or values[0][1] not in VARIANTS:
        fail('config', 'Select an exact CRXG variant')
    return values[0][1]


def _capture(document):
    if type(document) is not ImageDocument or type(document.codec_id) is not str or document.codec_id != 'vn_circus_crx:crxg':
        fail('snapshot', 'CRX requires its original image document')
    if type(document.api_version) is not int or document.api_version != 1 or type(document.raw) is not bytes or len(document.raw) > MAX_RAW:
        fail('snapshot', 'CRX document source or API was changed')
    if type(document.state) is not _State or type(document.frames) is not tuple or not 1 <= len(document.frames) <= MAX_FRAMES:
        fail('snapshot', 'CRX requires its complete native snapshot and views')
    state = document.state
    if (type(state.raw) is not bytes or len(state.raw) > MAX_RAW or type(state.header) is not bytes or len(state.header) != 20
            or any(type(value) is not int for value in (state.width, state.height, state.colours))
            or type(state.views) is not tuple or len(state.views) > MAX_FRAMES):
        fail('snapshot', 'CRX native snapshot fields were changed')
    if (type(state.prefix) is not bytes or not 20 <= len(state.prefix) <= 1068
            or type(state.offset) is not int or not 20 <= state.offset <= 1068
            or type(state.variant) is not str or state.variant not in VARIANTS
            or type(state.size_slot) is not int or state.size_slot not in (-1, 40, 1064)
            or type(state.palette) is not bytes or len(state.palette) not in (0, 768, 1024)):
        fail('snapshot', 'CRX prefix and palette snapshot fields were changed')
    for view in state.views:
        if type(view) is not tuple or len(view) != 5 or type(view[0]) is not str or len(view[0]) > 32 or any(type(v) is not int for v in view[1:]):
            fail('snapshot', 'CRX native view layout was changed')
    frames, total = [], 0
    for frame in document.frames:
        if (type(frame) is not ImageFrame or type(frame.frame_id) is not str or len(frame.frame_id) > 32
                or type(frame.png) is not bytes or not 33 <= len(frame.png) <= 32 * 1024**2
                or type(frame.width) is not int or type(frame.height) is not int or frame.state is not None):
            fail('snapshot', 'CRX frame fields were changed')
        total += len(frame.png)
        if total > MAX_FRAME_PNGS:
            fail('limit', 'CRX view PNGs exceed their aggregate budget')
        frames.append((frame.frame_id, frame.png, frame.width, frame.height))
    return (document.codec_id, document.raw, document.api_version,
            (state.raw, state.header, state.width, state.height, state.colours, state.views,
             state.prefix, state.offset, state.variant, state.size_slot, state.palette), tuple(frames))


def capture(document):
    try:
        return _capture(document)
    except AttributeError as error:
        raise GameAssetError('snapshot', 'CRX snapshot has missing required fields') from error


class CrxImageCodec:
    api_version = 1
    codec_id = 'vn_circus_crx:crxg'
    version = '1.1.0'
    can_write = True
    parallel_decode = False

    def __init__(self, checkpoint=None):
        self.checkpoint = checkpoint
    def check(self):
        if self.checkpoint is not None:
            self.checkpoint()
    @staticmethod
    def validate_config(config):
        config_value(config)
    def decode(self, raw, config):
        variant = config_value(config); self.check()
        state = header(raw, variant); canvas = pixels(state, self.check)
        frames, total = [], 0
        for key, x, y, width, height in state.views:
            self.check()
            png = encode_rgba_png(width, height, extract(canvas, state.width, x, y, width, height))
            total += len(png)
            if total > MAX_FRAME_PNGS:
                fail('limit', 'CRX PNG views exceed their aggregate byte budget')
            frames.append(ImageFrame(key, png, width, height))
        self.check()
        return ImageDocument(self.codec_id, raw, tuple(frames), state=state)

    def encode(self, document, replacements, config):
        original = capture(document)
        variant = config_value(config)
        if not isinstance(replacements, Mapping):
            fail('contract', 'CRX replacements must map view IDs to immutable PNG bytes')
        changes, total = {}, 0
        try:
            for item in replacements.items():
                if len(changes) >= MAX_FRAMES or type(item) not in (tuple, list) or len(item) != 2:
                    fail('contract', 'CRX replacement mapping exceeds its bound')
                key, value = item
                if type(key) is not str or not 1 <= len(key) <= 32 or key in changes or type(value) is not bytes or len(value) > 32 * 1024**2:
                    fail('contract', 'CRX replacement fields are invalid')
                total += len(value)
                if total > MAX_FRAME_PNGS:
                    fail('limit', 'CRX replacement PNGs exceed their aggregate budget')
                changes[key] = value
        except (TypeError, AttributeError, OverflowError, UnicodeError) as error:
            raise GameAssetError('contract', 'CRX replacement mapping is malformed') from error
        if capture(document) != original:
            fail('snapshot', 'CRX document changed during caller callbacks')
        state = header(original[1], variant)
        if original[3] != (state.raw, state.header, state.width, state.height, state.colours, state.views,
                           state.prefix, state.offset, state.variant, state.size_slot, state.palette):
            fail('snapshot', 'CRX native state differs from its fresh source')
        if len(original[4]) != len(state.views) or set(changes) - {view[0] for view in state.views}:
            fail('unknown_frame', 'CRX views are absent or reference an unknown native tile')
        canvas = pixels(state, self.check); changed = False
        for frame, view in zip(original[4], state.views):
            key, x, y, width, height = view
            if (frame[0], frame[2], frame[3]) != (key, width, height):
                fail('snapshot', 'CRX view identity or geometry was changed')
            baseline_pixels = extract(canvas, state.width, x, y, width, height)
            if decode_png_rgba(frame[1]) != (width, height, baseline_pixels):
                fail('snapshot', 'CRX PNG view does not match its original native pixels')
            if key in changes:
                new_width, new_height, target = decode_png_rgba(changes[key])
                if (new_width, new_height) != (width, height):
                    fail('dimensions', 'CRX replacements must retain their original view size')
                if target != baseline_pixels:
                    changed = True
                    for row in range(height):
                        self.check()
                        offset = ((y + row) * state.width + x) * 4
                        canvas[offset:offset + width * 4] = target[row * width * 4:(row + 1) * width * 4]
        if not changed:
            self.check()
            if capture(document) != original:
                fail('snapshot', 'CRX document changed during encoding')
            return state.raw
        output = self.write(state, canvas)
        revised = header(output, variant)
        old_prefix, new_prefix = state.prefix, revised.prefix
        if state.size_slot != -1:
            old_prefix = old_prefix[:state.size_slot] + old_prefix[state.size_slot + 4:]
            new_prefix = new_prefix[:state.size_slot] + new_prefix[state.size_slot + 4:]
        if new_prefix != old_prefix:
            fail('contract', 'CRX writer changed preserved native prefix bytes')
        step = state.width * 4
        for y, row in enumerate(rows(revised, self.check)):
            if row != canvas[y * step:(y + 1) * step]:
                fail('contract', 'CRX writer did not retain the exact requested RGBA pixels')
        if capture(document) != original:
            fail('snapshot', 'CRX document changed before native output')
        return output

    def write(self, state, canvas):
        compressor = zlib.compressobj(6, zlib.DEFLATED, 15)
        output = bytearray(state.prefix)
        def append(value):
            if len(value) > MAX_RAW - len(output):
                fail('limit', 'CRX native writer exceeds its output byte budget')
            output.extend(value)
        if state.colours in (256, 258):
            red, green, blue = palette_channels(state)
            colour_to_index = {}
            for index, rgb in enumerate(zip(red, green, blue)):
                colour_to_index.setdefault(bytes(rgb) + b'\xff', index)
            for y, old in enumerate(index_rows(state, self.check)):
                self.check(); rgba = canvas[y * state.width * 4:(y + 1) * state.width * 4]
                indices = bytearray(old)
                for x in range(state.width):
                    if x % 4096 == 0:
                        self.check()
                    index, at = old[x], x * 4
                    target = bytes(rgba[at:at + 4])
                    if target != bytes((red[index], green[index], blue[index], 255)):
                        if target not in colour_to_index:
                            fail('nonrepresentable', 'CRX indexed output requires opaque colours already in its preserved palette')
                        indices[x] = colour_to_index[target]
                append(compressor.compress(bytes(indices)))
            append(compressor.flush())
            if state.size_slot != -1:
                struct.pack_into('<I', output, state.size_slot, len(output) - state.offset)
            self.check(); return bytes(output)
        channels = 3 if state.colours == 0 else 4
        for y in range(state.height):
            self.check()
            rgba = canvas[y * state.width * 4:(y + 1) * state.width * 4]
            row = bytearray(state.width * channels)
            if channels == 3:
                if any(alpha != 255 for alpha in rgba[3::4]):
                    fail('nonrepresentable', 'A 24-bit CRX source cannot represent transparent target pixels')
                row[0::3], row[1::3], row[2::3] = rgba[2::4], rgba[1::4], rgba[0::4]
            else:
                row[0::4], row[1::4], row[2::4], row[3::4] = bytes(rgba[3::4]).translate(INVERT), rgba[2::4], rgba[1::4], rgba[0::4]
            delta = horizontal_delta(row, channels, self.check, fail)
            append(compressor.compress(b'\0' + delta))
        append(compressor.flush())
        if state.size_slot != -1:
            struct.pack_into('<I', output, state.size_slot, len(output) - state.offset)
        self.check()
        return bytes(output)
